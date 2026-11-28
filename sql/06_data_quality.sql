/* =============================================================================
   06_data_quality.sql
   Runs every data quality check and records the results in
   TRANSFORMED.DATA_QUALITY_REPORT (one row per check, history is kept).

   WHERE TO RUN : Snowsight SQL worksheet, after 05_transformations.sql
   HOW TO RUN   : Run All
   RE-RUNNABLE  : Yes. Each run appends a new set of rows with a new
                  run_timestamp, so you can see quality over time.

   Three layers of checks:
     RAW             "What was wrong with the data we received?"
                     Failures here are EXPECTED - they are the reason the
                     cleansing and rejection logic exists. action_taken says
                     how each problem was handled.
     TRANSFORMED     "Is the clean layer really clean?"  Every check MUST PASS.
     RECONCILIATION  "Did we lose any rows?"  raw = transformed + rejected.

   Validation vs cleansing vs rejection (see CONCEPTS_EXPLAINED.md):
     VALIDATION  checking a rule and counting failures (this script)
     CLEANSING   fixing a value that can be fixed safely, row is kept
                 (TRIM / INITCAP of status and city, NULL payment -> 'Unknown')
     REJECTION   moving a row that cannot be trusted to REJECTED_RECORDS
                 (duplicate, missing key, negative quantity, orphan, ...)

   Status rule:  failed_records = 0 -> PASS
                 failed_records > 0 and severity ERROR   -> FAIL
                 failed_records > 0 and severity WARNING -> WARN
   ============================================================================= */

USE ROLE SYSADMIN;
USE WAREHOUSE RETAIL_WH;
USE DATABASE RETAIL_DB;

INSERT INTO TRANSFORMED.DATA_QUALITY_REPORT
    (run_timestamp, layer, table_name, check_name, severity, records_checked,
     failed_records, failure_pct, status, action_taken, description)
SELECT
    CURRENT_TIMESTAMP()                                             AS run_timestamp, -- same value for every row of this run
    chk.layer,
    chk.table_name,
    chk.check_name,
    chk.severity,
    chk.records_checked,
    chk.failed_records,
    ROUND(100 * chk.failed_records / NULLIF(chk.records_checked, 0), 2) AS failure_pct, -- NULLIF avoids divide-by-zero
    CASE
        WHEN chk.failed_records = 0     THEN 'PASS'
        WHEN chk.severity = 'ERROR'     THEN 'FAIL'
        ELSE 'WARN'
    END                                                             AS status,
    chk.action_taken,
    chk.description
FROM (
    /* ------------------------- RAW LAYER: orders ------------------------- */
    SELECT 'RAW' AS layer, 'RAW.ORDERS' AS table_name, 'DUPLICATE_ORDER_ID' AS check_name,
           'ERROR' AS severity,
           COUNT(*) AS records_checked,
           COUNT(*) - COUNT(DISTINCT order_id) AS failed_records,      -- extra copies
           'First copy kept, extra copies rejected' AS action_taken,
           'order_id appears more than once' AS description
    FROM RAW.ORDERS

    UNION ALL
    SELECT 'RAW', 'RAW.ORDERS', 'MISSING_CUSTOMER_ID', 'ERROR',
           COUNT(*), COUNT_IF(NULLIF(TRIM(customer_id), '') IS NULL),
           'Rejected', 'Order has no customer_id'
    FROM RAW.ORDERS

    UNION ALL
    SELECT 'RAW', 'RAW.ORDERS', 'MISSING_PRODUCT_ID', 'ERROR',
           COUNT(*), COUNT_IF(NULLIF(TRIM(product_id), '') IS NULL),
           'Rejected', 'Order has no product_id'
    FROM RAW.ORDERS

    UNION ALL
    SELECT 'RAW', 'RAW.ORDERS', 'INVALID_QUANTITY', 'ERROR',
           COUNT(*), COUNT_IF(quantity IS NULL OR quantity <= 0),
           'Rejected', 'Quantity is missing, zero or negative'
    FROM RAW.ORDERS

    UNION ALL
    SELECT 'RAW', 'RAW.ORDERS', 'INVALID_ORDER_STATUS', 'ERROR',
           COUNT(*),
           COUNT_IF(order_status IS NULL OR INITCAP(TRIM(order_status))
                    NOT IN ('Delivered', 'Shipped', 'Processing', 'Cancelled', 'Returned')),
           'Rejected', 'Status is not one of the 5 allowed values, even after standardising'
    FROM RAW.ORDERS

    UNION ALL
    SELECT 'RAW', 'RAW.ORDERS', 'ORPHAN_CUSTOMER_REFERENCE', 'ERROR',
           COUNT(*),
           COUNT_IF(o.customer_id IS NOT NULL AND c.customer_id IS NULL),  -- LEFT JOIN found no match
           'Rejected', 'customer_id does not exist in RAW.CUSTOMERS'
    FROM RAW.ORDERS o
    LEFT JOIN (SELECT DISTINCT TRIM(customer_id) AS customer_id FROM RAW.CUSTOMERS) c
           ON TRIM(o.customer_id) = c.customer_id

    UNION ALL
    SELECT 'RAW', 'RAW.ORDERS', 'ORPHAN_PRODUCT_REFERENCE', 'ERROR',
           COUNT(*),
           COUNT_IF(o.product_id IS NOT NULL AND p.product_id IS NULL),
           'Rejected', 'product_id does not exist in RAW.PRODUCTS'
    FROM RAW.ORDERS o
    LEFT JOIN (SELECT DISTINCT TRIM(product_id) AS product_id FROM RAW.PRODUCTS) p
           ON TRIM(o.product_id) = p.product_id

    UNION ALL
    SELECT 'RAW', 'RAW.ORDERS', 'TOTAL_AMOUNT_MISMATCH', 'WARNING',
           COUNT(*),
           COUNT_IF(ABS(o.total_amount - o.quantity * p.price) > 0.01),
           'Revenue is always recalculated as quantity x price',
           'Source total_amount differs from quantity x catalogue price'
    FROM RAW.ORDERS o
    INNER JOIN RAW.PRODUCTS p ON o.product_id = p.product_id

    UNION ALL
    SELECT 'RAW', 'RAW.ORDERS', 'FUTURE_ORDER_DATE', 'ERROR',
           COUNT(*), COUNT_IF(order_date > CURRENT_DATE()),
           'Would be rejected', 'Order date is in the future'
    FROM RAW.ORDERS

    UNION ALL
    SELECT 'RAW', 'RAW.ORDERS', 'NON_STANDARD_STATUS_FORMAT', 'WARNING',
           COUNT(*),
           COUNT_IF(order_status <> INITCAP(TRIM(order_status))
                    AND INITCAP(TRIM(order_status))
                        IN ('Delivered', 'Shipped', 'Processing', 'Cancelled', 'Returned')),
           'Cleansed with INITCAP(TRIM())', 'Status has wrong case or extra spaces'
    FROM RAW.ORDERS

    UNION ALL
    SELECT 'RAW', 'RAW.ORDERS', 'MISSING_PAYMENT_METHOD', 'WARNING',
           COUNT(*), COUNT_IF(NULLIF(TRIM(payment_method), '') IS NULL),
           'Cleansed: replaced with Unknown', 'payment_method is blank'
    FROM RAW.ORDERS

    /* ------------------------ RAW LAYER: products ------------------------ */
    UNION ALL
    SELECT 'RAW', 'RAW.PRODUCTS', 'INVALID_PRICE', 'ERROR',
           COUNT(*), COUNT_IF(price IS NULL OR price <= 0),
           'Rejected', 'Price is missing, zero or negative'
    FROM RAW.PRODUCTS

    UNION ALL
    SELECT 'RAW', 'RAW.PRODUCTS', 'DUPLICATE_PRODUCT_ID', 'ERROR',
           COUNT(*), COUNT(*) - COUNT(DISTINCT product_id),
           'First copy kept, extra copies rejected', 'product_id appears more than once'
    FROM RAW.PRODUCTS

    /* ------------------------ RAW LAYER: customers ----------------------- */
    UNION ALL
    SELECT 'RAW', 'RAW.CUSTOMERS', 'DUPLICATE_CUSTOMER_ID', 'ERROR',
           COUNT(*), COUNT(*) - COUNT(DISTINCT customer_id),
           'First copy kept, extra copies rejected', 'customer_id appears more than once'
    FROM RAW.CUSTOMERS

    UNION ALL
    SELECT 'RAW', 'RAW.CUSTOMERS', 'MISSING_EMAIL', 'WARNING',
           COUNT(*), COUNT_IF(NULLIF(TRIM(email), '') IS NULL),
           'Kept; has_valid_email = FALSE', 'Customer has no email address'
    FROM RAW.CUSTOMERS

    UNION ALL
    SELECT 'RAW', 'RAW.CUSTOMERS', 'NON_STANDARD_CITY_FORMAT', 'WARNING',
           COUNT(*), COUNT_IF(city <> INITCAP(TRIM(city))),
           'Cleansed with INITCAP(TRIM())', 'City has wrong case or extra spaces'
    FROM RAW.CUSTOMERS

    /* ---------------- TRANSFORMED LAYER: must all be PASS ---------------- */
    UNION ALL
    SELECT 'TRANSFORMED', 'TRANSFORMED.ORDERS', 'DUPLICATE_ORDER_ID', 'ERROR',
           COUNT(*), COUNT(*) - COUNT(DISTINCT order_id),
           'None needed', 'Primary key must be unique in the clean layer'
    FROM TRANSFORMED.ORDERS

    UNION ALL
    SELECT 'TRANSFORMED', 'TRANSFORMED.ORDERS', 'ORPHAN_CUSTOMER_REFERENCE', 'ERROR',
           COUNT(*), COUNT_IF(c.customer_id IS NULL),
           'None needed', 'Every order must have a known customer'
    FROM TRANSFORMED.ORDERS o
    LEFT JOIN TRANSFORMED.CUSTOMERS c ON o.customer_id = c.customer_id

    UNION ALL
    SELECT 'TRANSFORMED', 'TRANSFORMED.ORDERS', 'ORPHAN_PRODUCT_REFERENCE', 'ERROR',
           COUNT(*), COUNT_IF(p.product_id IS NULL),
           'None needed', 'Every order must have a known product'
    FROM TRANSFORMED.ORDERS o
    LEFT JOIN TRANSFORMED.PRODUCTS p ON o.product_id = p.product_id

    UNION ALL
    SELECT 'TRANSFORMED', 'TRANSFORMED.ORDERS', 'INVALID_QUANTITY', 'ERROR',
           COUNT(*), COUNT_IF(quantity <= 0),
           'None needed', 'Quantity must be positive'
    FROM TRANSFORMED.ORDERS

    UNION ALL
    SELECT 'TRANSFORMED', 'TRANSFORMED.ORDERS', 'INVALID_ORDER_STATUS', 'ERROR',
           COUNT(*),
           COUNT_IF(order_status NOT IN ('Delivered', 'Shipped', 'Processing', 'Cancelled', 'Returned')),
           'None needed', 'Only standard statuses allowed'
    FROM TRANSFORMED.ORDERS

    UNION ALL
    SELECT 'TRANSFORMED', 'TRANSFORMED.ORDERS', 'REVENUE_ON_CANCELLED_OR_RETURNED', 'ERROR',
           COUNT(*), COUNT_IF(order_status IN ('Cancelled', 'Returned') AND net_revenue <> 0),
           'None needed', 'Cancelled/returned orders must have net_revenue = 0'
    FROM TRANSFORMED.ORDERS

    UNION ALL
    SELECT 'TRANSFORMED', 'TRANSFORMED.ORDERS', 'REVENUE_CALCULATION', 'ERROR',
           COUNT(*), COUNT_IF(calculated_amount <> ROUND(quantity * unit_price, 2)),
           'None needed', 'calculated_amount must equal quantity x unit_price'
    FROM TRANSFORMED.ORDERS

    UNION ALL
    SELECT 'TRANSFORMED', 'TRANSFORMED.PRODUCTS', 'INVALID_PRICE', 'ERROR',
           COUNT(*), COUNT_IF(price <= 0),
           'None needed', 'Clean products must have a positive price'
    FROM TRANSFORMED.PRODUCTS

    /* ---------------- RECONCILIATION: no row may be lost ----------------- */
    UNION ALL
    SELECT 'RECONCILIATION', 'RAW.ORDERS', 'ROW_COUNT_RECONCILIATION', 'ERROR',
           (SELECT COUNT(*) FROM RAW.ORDERS),
           ABS((SELECT COUNT(*) FROM RAW.ORDERS)
               - (SELECT COUNT(*) FROM TRANSFORMED.ORDERS WHERE _load_type = 'FULL')
               - (SELECT COUNT(*) FROM TRANSFORMED.REJECTED_RECORDS
                   WHERE source_table = 'RAW.ORDERS' AND load_type = 'FULL')),
           'None needed', 'raw rows = transformed rows + rejected rows'

    UNION ALL
    SELECT 'RECONCILIATION', 'RAW.PRODUCTS', 'ROW_COUNT_RECONCILIATION', 'ERROR',
           (SELECT COUNT(*) FROM RAW.PRODUCTS),
           ABS((SELECT COUNT(*) FROM RAW.PRODUCTS)
               - (SELECT COUNT(*) FROM TRANSFORMED.PRODUCTS)
               - (SELECT COUNT(*) FROM TRANSFORMED.REJECTED_RECORDS
                   WHERE source_table = 'RAW.PRODUCTS' AND load_type = 'FULL')),
           'None needed', 'raw rows = transformed rows + rejected rows'

    UNION ALL
    SELECT 'RECONCILIATION', 'RAW.CUSTOMERS', 'ROW_COUNT_RECONCILIATION', 'ERROR',
           (SELECT COUNT(*) FROM RAW.CUSTOMERS),
           ABS((SELECT COUNT(*) FROM RAW.CUSTOMERS)
               - (SELECT COUNT(*) FROM TRANSFORMED.CUSTOMERS)
               - (SELECT COUNT(*) FROM TRANSFORMED.REJECTED_RECORDS
                   WHERE source_table = 'RAW.CUSTOMERS' AND load_type = 'FULL')),
           'None needed', 'raw rows = transformed rows + rejected rows'
) chk;


/* =============================================================================
   VIEW THE LATEST REPORT
   Expected on the provided data:
     RAW FAIL : DUPLICATE_ORDER_ID 15, MISSING_CUSTOMER_ID 5, MISSING_PRODUCT_ID 5,
                INVALID_QUANTITY 5, INVALID_ORDER_STATUS 5,
                ORPHAN_CUSTOMER_REFERENCE 5, ORPHAN_PRODUCT_REFERENCE 5,
                INVALID_PRICE 2
     RAW WARN : NON_STANDARD_STATUS_FORMAT 30, MISSING_PAYMENT_METHOD 25,
                MISSING_EMAIL 8, NON_STANDARD_CITY_FORMAT 12
     everything else PASS (all TRANSFORMED and RECONCILIATION checks)
   ============================================================================= */
SELECT layer, table_name, check_name, severity, records_checked,
       failed_records, failure_pct, status, action_taken
FROM TRANSFORMED.DATA_QUALITY_REPORT
WHERE run_timestamp = (SELECT MAX(run_timestamp) FROM TRANSFORMED.DATA_QUALITY_REPORT)
ORDER BY CASE layer WHEN 'RAW' THEN 1 WHEN 'TRANSFORMED' THEN 2 ELSE 3 END,
         CASE status WHEN 'FAIL' THEN 1 WHEN 'WARN' THEN 2 ELSE 3 END,
         check_name;

-- The quality GATE: the clean layer is trustworthy only if this returns 0
SELECT COUNT(*) AS failing_clean_layer_checks
FROM TRANSFORMED.DATA_QUALITY_REPORT
WHERE run_timestamp = (SELECT MAX(run_timestamp) FROM TRANSFORMED.DATA_QUALITY_REPORT)
  AND layer IN ('TRANSFORMED', 'RECONCILIATION')
  AND status <> 'PASS';

-- Quality trend across runs (useful after you run the pipeline several times)
SELECT run_timestamp,
       COUNT_IF(status = 'PASS') AS passed,
       COUNT_IF(status = 'WARN') AS warnings,
       COUNT_IF(status = 'FAIL') AS failed
FROM TRANSFORMED.DATA_QUALITY_REPORT
GROUP BY run_timestamp
ORDER BY run_timestamp DESC;
