/* =============================================================================
   08_incremental_load.sql            *** OPTIONAL - NOT PART OF THE CORE ***
   Incremental load demo: MERGE a new batch of orders into TRANSFORMED.ORDERS
   without reloading everything, without creating duplicates, and with an
   audit log entry for each run.

   PREREQUISITES
     1. Core pipeline finished (scripts 01-07).
     2. Upload the batch file to the stage. VS Code terminal:
            python scripts/load_data.py --incremental
        (or Snowsight: RETAIL_STAGE > + Files > folder "incremental",
         file data/incremental/orders_incremental.csv)

   WHAT IS IN THE BATCH (data/incremental/orders_incremental.csv, 230 rows)
       200 new January-2026 orders     -> expected INSERTED  = 200
        20 existing orders whose status changed (Processing/Shipped -> Delivered)
                                       -> expected UPDATED   = 20
         5 existing orders, unchanged  -> ignored (no pointless update)
         5 exact duplicates inside the file -> rejected before MERGE

   RUN IT TWICE to see duplicate prevention: the second run loads 0 new rows,
   inserts 0 and updates 0.

   NOTE: re-running 05_transformations.sql afterwards rebuilds ORDERS from RAW
   (a full refresh) and removes the merged rows. Re-run 07 after this script so
   the analytics tables include January 2026.

   FULL vs INCREMENTAL
     Full load        : delete everything, reload everything (scripts 04/05).
                        Simple and always correct, but slow for big tables.
     Incremental load : process only new/changed rows. Fast, but needs a key
                        (order_id) and logic to insert-or-update = MERGE.
   ============================================================================= */

USE ROLE SYSADMIN;
USE WAREHOUSE RETAIL_WH;
USE DATABASE RETAIL_DB;

-- -----------------------------------------------------------------------------
-- 1. Objects used only by this demo (IF NOT EXISTS keeps them between runs;
--    keeping RAW.ORDERS_INCREMENTAL also keeps Snowflake's load history, which
--    is what lets COPY INTO skip files it has already loaded)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS RAW.ORDERS_INCREMENTAL LIKE RAW.ORDERS;

CREATE TABLE IF NOT EXISTS TRANSFORMED.ETL_AUDIT_LOG (
    audit_id            NUMBER        AUTOINCREMENT START 1 INCREMENT 1,
    process_name        VARCHAR(100)  NOT NULL,
    source_file         VARCHAR(500),
    rows_in_batch       NUMBER,
    rows_rejected       NUMBER,
    rows_inserted       NUMBER,
    rows_updated        NUMBER,
    target_row_count    NUMBER,
    status              VARCHAR(20)   NOT NULL,
    run_by              VARCHAR(100)  NOT NULL,
    logged_at           TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP()
)
COMMENT = 'One row per pipeline run: what was processed and what changed';

-- -----------------------------------------------------------------------------
-- 2. LOAD the batch into RAW (duplicate prevention layer 1)
--    No FORCE option here: Snowflake remembers every file it loaded into this
--    table (for 64 days) and skips it the second time ("0 files processed").
-- -----------------------------------------------------------------------------
COPY INTO RAW.ORDERS_INCREMENTAL (order_id, customer_id, product_id, quantity, order_date,
                                  order_status, payment_method, total_amount,
                                  _source_file, _loaded_at)
FROM (
    SELECT t.$1, t.$2, t.$3, t.$4, t.$5, t.$6, t.$7, t.$8,
           METADATA$FILENAME, CURRENT_TIMESTAMP()
    FROM @RETAIL_DB.RAW.RETAIL_STAGE/incremental/ t
)
FILE_FORMAT = (FORMAT_NAME = 'RETAIL_DB.RAW.CSV_FORMAT')
ON_ERROR = 'ABORT_STATEMENT';

-- -----------------------------------------------------------------------------
-- 3. CLEANSE + DE-DUPLICATE + VALIDATE the latest batch
--    (duplicate prevention layer 2: ROW_NUMBER removes copies inside the file)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE TRANSIENT TABLE TRANSFORMED.STG_ORDERS_INCREMENTAL AS
WITH latest_batch AS (
    SELECT *
    FROM RAW.ORDERS_INCREMENTAL
    WHERE _loaded_at = (SELECT MAX(_loaded_at) FROM RAW.ORDERS_INCREMENTAL)
),
cleaned AS (
    SELECT TRIM(order_id)                                          AS order_id,
           NULLIF(TRIM(customer_id), '')                           AS customer_id,
           NULLIF(TRIM(product_id), '')                            AS product_id,
           quantity,
           order_date,
           INITCAP(TRIM(order_status))                             AS order_status,
           COALESCE(NULLIF(TRIM(payment_method), ''), 'Unknown')   AS payment_method,
           total_amount,
           _source_file,
           _loaded_at
    FROM latest_batch
),
ranked AS (
    SELECT c.*,
           ROW_NUMBER() OVER (PARTITION BY c.order_id ORDER BY c._loaded_at DESC) AS row_num
    FROM cleaned c
)
SELECT r.*,
       p.price                                                     AS unit_price,
       DATE_TRUNC('MONTH', r.order_date)                           AS order_month,
       ROUND(r.quantity * p.price, 2)                              AS calculated_amount,
       r.order_status IN ('Delivered', 'Shipped', 'Processing')    AS is_revenue_order,
       CASE WHEN r.order_status IN ('Delivered', 'Shipped', 'Processing')
            THEN ROUND(r.quantity * p.price, 2) ELSE 0 END         AS net_revenue,
       CASE
           WHEN r.row_num > 1                         THEN 'DUPLICATE_IN_BATCH'
           WHEN r.customer_id IS NULL                 THEN 'MISSING_CUSTOMER_ID'
           WHEN r.product_id IS NULL                  THEN 'MISSING_PRODUCT_ID'
           WHEN r.quantity IS NULL OR r.quantity <= 0 THEN 'INVALID_QUANTITY'
           WHEN r.order_status IS NULL OR r.order_status NOT IN
                ('Delivered', 'Shipped', 'Processing', 'Cancelled', 'Returned')
                                                      THEN 'INVALID_ORDER_STATUS'
           WHEN c.customer_id IS NULL                 THEN 'ORPHAN_CUSTOMER_REFERENCE'
           WHEN p.product_id IS NULL                  THEN 'ORPHAN_PRODUCT_REFERENCE'
           ELSE NULL
       END                                                         AS rejection_reason
FROM ranked r
LEFT JOIN TRANSFORMED.CUSTOMERS c ON r.customer_id = c.customer_id
LEFT JOIN TRANSFORMED.PRODUCTS  p ON r.product_id  = p.product_id;

-- Quarantine invalid rows (delete first so re-running does not double-count)
DELETE FROM TRANSFORMED.REJECTED_RECORDS
WHERE load_type = 'INCREMENTAL'
  AND source_file IN (SELECT DISTINCT _source_file FROM TRANSFORMED.STG_ORDERS_INCREMENTAL);

INSERT INTO TRANSFORMED.REJECTED_RECORDS
    (source_table, record_key, rejection_reason, record_content, source_file, load_type)
SELECT 'RAW.ORDERS_INCREMENTAL', order_id, rejection_reason,
       OBJECT_CONSTRUCT_KEEP_NULL('order_id', order_id, 'customer_id', customer_id,
           'product_id', product_id, 'quantity', quantity, 'order_date', order_date,
           'order_status', order_status, 'payment_method', payment_method,
           'total_amount', total_amount),
       _source_file, 'INCREMENTAL'
FROM TRANSFORMED.STG_ORDERS_INCREMENTAL
WHERE rejection_reason IS NOT NULL;

-- -----------------------------------------------------------------------------
-- 4. MERGE = "upsert" (duplicate prevention layer 3)
--    Line by line:
--      MERGE INTO target t            the table we change
--      USING (...) s                  the valid rows of the new batch
--      ON t.order_id = s.order_id     how a source row finds its target row
--      WHEN MATCHED AND (changed)     order exists AND something changed -> UPDATE
--                                     (unchanged rows are skipped: no useless writes)
--      WHEN NOT MATCHED               order is new -> INSERT
--    Because matching is on the key, running it again can never insert the
--    same order twice.
-- -----------------------------------------------------------------------------
MERGE INTO TRANSFORMED.ORDERS t
USING (
    SELECT * FROM TRANSFORMED.STG_ORDERS_INCREMENTAL WHERE rejection_reason IS NULL
) s
ON t.order_id = s.order_id
WHEN MATCHED AND (   t.order_status   <> s.order_status
                  OR t.quantity       <> s.quantity
                  OR t.payment_method <> s.payment_method
                  OR t.product_id     <> s.product_id) THEN UPDATE SET
    t.product_id        = s.product_id,
    t.quantity          = s.quantity,
    t.unit_price        = s.unit_price,
    t.order_status      = s.order_status,
    t.payment_method    = s.payment_method,
    t.total_amount      = s.total_amount,
    t.calculated_amount = s.calculated_amount,
    t.is_revenue_order  = s.is_revenue_order,
    t.net_revenue       = s.net_revenue,
    t._source_file      = s._source_file,
    t._loaded_at        = s._loaded_at,
    t._transformed_at   = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN INSERT
    (order_id, customer_id, product_id, quantity, unit_price, order_date, order_month,
     order_status, payment_method, total_amount, calculated_amount, is_revenue_order,
     net_revenue, _load_type, _source_file, _loaded_at, _transformed_at)
VALUES
    (s.order_id, s.customer_id, s.product_id, s.quantity, s.unit_price, s.order_date,
     s.order_month, s.order_status, s.payment_method, s.total_amount, s.calculated_amount,
     s.is_revenue_order, s.net_revenue, 'INCREMENTAL', s._source_file, s._loaded_at,
     CURRENT_TIMESTAMP());

-- -----------------------------------------------------------------------------
-- 5. AUDIT LOG
--    MERGE returns a one-row result with the columns "number of rows inserted"
--    and "number of rows updated". RESULT_SCAN(LAST_QUERY_ID()) reads that
--    result as a table. This INSERT must run IMMEDIATELY after the MERGE
--    (Run All does that); otherwise LAST_QUERY_ID() points at another query.
-- -----------------------------------------------------------------------------
INSERT INTO TRANSFORMED.ETL_AUDIT_LOG
    (process_name, source_file, rows_in_batch, rows_rejected, rows_inserted,
     rows_updated, target_row_count, status, run_by)
SELECT
    'INCREMENTAL_ORDERS_MERGE',
    (SELECT MAX(_source_file) FROM TRANSFORMED.STG_ORDERS_INCREMENTAL),
    (SELECT COUNT(*) FROM TRANSFORMED.STG_ORDERS_INCREMENTAL),
    (SELECT COUNT(*) FROM TRANSFORMED.STG_ORDERS_INCREMENTAL WHERE rejection_reason IS NOT NULL),
    m."number of rows inserted",
    m."number of rows updated",
    (SELECT COUNT(*) FROM TRANSFORMED.ORDERS),
    'SUCCESS',
    CURRENT_USER()
FROM TABLE(RESULT_SCAN(LAST_QUERY_ID())) m;

-- -----------------------------------------------------------------------------
-- 6. VERIFY
-- -----------------------------------------------------------------------------
-- First run expected : rows_in_batch 230, rows_rejected 5, rows_inserted 200,
--                      rows_updated 20, target_row_count 10155
-- Second run expected: rows_inserted 0, rows_updated 0 (COPY loaded 0 rows,
--                      MERGE found nothing new)
SELECT * FROM TRANSFORMED.ETL_AUDIT_LOG ORDER BY audit_id DESC;

SELECT _load_type, COUNT(*) AS orders, MIN(order_date) AS first_date, MAX(order_date) AS last_date
FROM TRANSFORMED.ORDERS
GROUP BY _load_type;

-- No duplicates were created (expected 0)
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_ids FROM TRANSFORMED.ORDERS;

-- Refresh analytics so January 2026 appears: re-run sql/07_analytics.sql
