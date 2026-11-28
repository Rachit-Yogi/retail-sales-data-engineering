/* =============================================================================
   02_table_creation.sql
   Creates every table used by the core pipeline.

   WHERE TO RUN : Snowsight SQL worksheet (after 01_database_setup.sql)
   HOW TO RUN   : Run All
   RE-RUNNABLE  : Yes, but CREATE OR REPLACE empties the RAW and TRANSFORMED
                  tables. After re-running, reload with load_data.py and re-run
                  scripts 05-07. DATA_QUALITY_REPORT keeps its history
                  (CREATE ... IF NOT EXISTS).

   Snowflake constraint facts (common interview question):
     * NOT NULL is ENFORCED. An insert with a NULL in a NOT NULL column fails.
     * PRIMARY KEY, UNIQUE and FOREIGN KEY are DECLARED but NOT ENFORCED.
       They document the model (and help BI tools / the optimizer), but
       Snowflake will happily store duplicate keys. That is why this project
       detects duplicates itself with ROW_NUMBER() in 05_transformations.sql.
   ============================================================================= */

USE ROLE SYSADMIN;
USE WAREHOUSE RETAIL_WH;
USE DATABASE RETAIL_DB;

/* -----------------------------------------------------------------------------
   PART 1 - RAW LAYER
   Rule: store the data exactly as it arrived. Columns are typed so that bad
   formats fail loudly during COPY INTO, but business rules (no negative
   quantity, valid status, existing customer...) are NOT applied here.
   Only the record's own identifier is NOT NULL; everything else may be NULL
   because the source can send missing values and we must not lose those rows.
   No PRIMARY KEY is declared on RAW.ORDERS because the source really does send
   duplicate order_ids - declaring a key that is known to be false would be
   misleading.
   Two lineage columns are added to every RAW table:
     _source_file  which staged file the row came from (METADATA$FILENAME)
     _loaded_at    when the row was loaded
   ----------------------------------------------------------------------------- */

CREATE OR REPLACE TABLE RAW.CUSTOMERS (
    customer_id         VARCHAR(10)   NOT NULL COMMENT 'Business key, e.g. C0001',
    first_name          VARCHAR(100)           COMMENT 'Customer first name',
    last_name           VARCHAR(100)           COMMENT 'Customer last name',
    email               VARCHAR(255)           COMMENT 'Contact email (may be missing in source)',
    city                VARCHAR(100)           COMMENT 'City as sent by source (may be messy)',
    state               VARCHAR(100)           COMMENT 'Indian state / union territory',
    registration_date   DATE                   COMMENT 'Date the customer signed up',
    _source_file        VARCHAR(500)           COMMENT 'Lineage: staged file name',
    _loaded_at          TIMESTAMP_NTZ          COMMENT 'Lineage: load timestamp'
)
COMMENT = 'RAW copy of customers.csv';

CREATE OR REPLACE TABLE RAW.PRODUCTS (
    product_id          VARCHAR(10)   NOT NULL COMMENT 'Business key, e.g. P0001',
    product_name        VARCHAR(200)           COMMENT 'Display name',
    category            VARCHAR(50)            COMMENT 'Retail category',
    brand               VARCHAR(100)           COMMENT 'Brand name',
    price               NUMBER(10,2)           COMMENT 'Unit selling price in INR (may be invalid in source)',
    stock_quantity      NUMBER(10,0)           COMMENT 'Units currently in stock',
    _source_file        VARCHAR(500),
    _loaded_at          TIMESTAMP_NTZ
)
COMMENT = 'RAW copy of products.csv';

CREATE OR REPLACE TABLE RAW.ORDERS (
    order_id            VARCHAR(10)   NOT NULL COMMENT 'Business key, e.g. O000001 (duplicates possible in RAW)',
    customer_id         VARCHAR(10)            COMMENT 'Who ordered (may be missing / orphan in RAW)',
    product_id          VARCHAR(10)            COMMENT 'What was ordered (may be missing / orphan in RAW)',
    quantity            NUMBER(10,0)           COMMENT 'Units ordered (may be invalid in RAW)',
    order_date          DATE                   COMMENT 'Date the order was placed',
    order_status        VARCHAR(30)            COMMENT 'Status text exactly as sent',
    payment_method      VARCHAR(30)            COMMENT 'Payment method (may be missing)',
    total_amount        NUMBER(12,2)           COMMENT 'Order value sent by source system, INR',
    _source_file        VARCHAR(500),
    _loaded_at          TIMESTAMP_NTZ
)
COMMENT = 'RAW copy of orders.csv';

/* -----------------------------------------------------------------------------
   PART 2 - TRANSFORMED LAYER (a simple star schema)
     CUSTOMERS  = dimension (who)
     PRODUCTS   = dimension (what)
     ORDERS     = fact      (the business event, with measures: quantity, revenue)
   Here the rules are strict: required columns are NOT NULL and keys are
   declared. ORDERS is dropped first because it references the other two.
   ----------------------------------------------------------------------------- */

DROP TABLE IF EXISTS TRANSFORMED.ORDERS;

CREATE OR REPLACE TABLE TRANSFORMED.CUSTOMERS (
    customer_id         VARCHAR(10)   NOT NULL,
    first_name          VARCHAR(100)  NOT NULL,
    last_name           VARCHAR(100)  NOT NULL,
    full_name           VARCHAR(201)  NOT NULL COMMENT 'first_name || '' '' || last_name',
    email               VARCHAR(255)           COMMENT 'Lower-cased; NULL kept (flagged, not rejected)',
    has_valid_email     BOOLEAN       NOT NULL,
    city                VARCHAR(100)  NOT NULL COMMENT 'Trimmed + Init Caps',
    state               VARCHAR(100)  NOT NULL,
    registration_date   DATE          NOT NULL,
    _source_file        VARCHAR(500),
    _loaded_at          TIMESTAMP_NTZ,
    _transformed_at     TIMESTAMP_NTZ NOT NULL,
    CONSTRAINT pk_customers PRIMARY KEY (customer_id)
)
COMMENT = 'Dimension: cleaned, unique customers';

CREATE OR REPLACE TABLE TRANSFORMED.PRODUCTS (
    product_id          VARCHAR(10)   NOT NULL,
    product_name        VARCHAR(200)  NOT NULL,
    category            VARCHAR(50)   NOT NULL,
    brand               VARCHAR(100)  NOT NULL,
    price               NUMBER(10,2)  NOT NULL COMMENT 'Always > 0 here',
    stock_quantity      NUMBER(10,0)  NOT NULL,
    price_band          VARCHAR(20)   NOT NULL COMMENT 'Budget / Mid-range / Premium (CASE)',
    stock_status        VARCHAR(20)   NOT NULL COMMENT 'Out of Stock / Low Stock / In Stock (CASE)',
    _source_file        VARCHAR(500),
    _loaded_at          TIMESTAMP_NTZ,
    _transformed_at     TIMESTAMP_NTZ NOT NULL,
    CONSTRAINT pk_products PRIMARY KEY (product_id)
)
COMMENT = 'Dimension: cleaned, valid products';

CREATE OR REPLACE TABLE TRANSFORMED.ORDERS (
    order_id            VARCHAR(10)   NOT NULL,
    customer_id         VARCHAR(10)   NOT NULL,
    product_id          VARCHAR(10)   NOT NULL,
    quantity            NUMBER(10,0)  NOT NULL COMMENT 'Always > 0 here',
    unit_price          NUMBER(10,2)  NOT NULL COMMENT 'Catalogue price from PRODUCTS',
    order_date          DATE          NOT NULL,
    order_month         DATE          NOT NULL COMMENT 'DATE_TRUNC(MONTH, order_date)',
    order_status        VARCHAR(30)   NOT NULL COMMENT 'Standardised: Delivered/Shipped/Processing/Cancelled/Returned',
    payment_method      VARCHAR(30)   NOT NULL COMMENT 'Missing values replaced with Unknown',
    total_amount        NUMBER(12,2)  NOT NULL COMMENT 'Value sent by the source system',
    calculated_amount   NUMBER(12,2)  NOT NULL COMMENT 'quantity * unit_price (recomputed)',
    is_revenue_order    BOOLEAN       NOT NULL COMMENT 'TRUE unless Cancelled or Returned',
    net_revenue         NUMBER(12,2)  NOT NULL COMMENT 'calculated_amount if revenue order, else 0',
    _load_type          VARCHAR(20)   NOT NULL COMMENT 'FULL or INCREMENTAL (optional MERGE demo)',
    _source_file        VARCHAR(500),
    _loaded_at          TIMESTAMP_NTZ,
    _transformed_at     TIMESTAMP_NTZ NOT NULL,
    CONSTRAINT pk_orders PRIMARY KEY (order_id),
    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES TRANSFORMED.CUSTOMERS (customer_id),
    CONSTRAINT fk_orders_product  FOREIGN KEY (product_id)  REFERENCES TRANSFORMED.PRODUCTS (product_id)
)
COMMENT = 'Fact: one row per valid, unique order';

/* -----------------------------------------------------------------------------
   PART 3 - DATA QUALITY TABLES
   REJECTED_RECORDS   every row that failed validation, with the reason and the
                      full record as JSON (VARIANT) - nothing is silently dropped.
   DATA_QUALITY_REPORT one row per check per run; keeps history across runs.
   ----------------------------------------------------------------------------- */

CREATE OR REPLACE TABLE TRANSFORMED.REJECTED_RECORDS (
    rejection_id        NUMBER        AUTOINCREMENT START 1 INCREMENT 1,
    source_table        VARCHAR(100)  NOT NULL COMMENT 'e.g. RAW.ORDERS',
    record_key          VARCHAR(100)           COMMENT 'Business key of the rejected row (may be NULL)',
    rejection_reason    VARCHAR(100)  NOT NULL COMMENT 'First rule the row failed',
    record_content      VARIANT                COMMENT 'Whole row as JSON for investigation / reprocessing',
    source_file         VARCHAR(500),
    load_type           VARCHAR(20)   NOT NULL COMMENT 'FULL or INCREMENTAL',
    rejected_at         TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP()
)
COMMENT = 'Quarantine for invalid records';

CREATE TABLE IF NOT EXISTS TRANSFORMED.DATA_QUALITY_REPORT (
    check_id            NUMBER        AUTOINCREMENT START 1 INCREMENT 1,
    run_timestamp       TIMESTAMP_NTZ NOT NULL,
    layer               VARCHAR(20)   NOT NULL COMMENT 'RAW, TRANSFORMED or RECONCILIATION',
    table_name          VARCHAR(100)  NOT NULL,
    check_name          VARCHAR(100)  NOT NULL,
    severity            VARCHAR(10)   NOT NULL COMMENT 'ERROR (row is rejected) or WARNING (row is kept)',
    records_checked     NUMBER        NOT NULL,
    failed_records      NUMBER        NOT NULL,
    failure_pct         NUMBER(6,2),
    status              VARCHAR(10)   NOT NULL COMMENT 'PASS / FAIL / WARN',
    action_taken        VARCHAR(200),
    description         VARCHAR(500)
)
COMMENT = 'History of every data quality check run';

-- -----------------------------------------------------------------------------
-- VERIFY: expected 3 tables in RAW and 5 in TRANSFORMED
-- -----------------------------------------------------------------------------
SELECT table_schema, table_name, row_count
FROM RETAIL_DB.INFORMATION_SCHEMA.TABLES
WHERE table_schema IN ('RAW', 'TRANSFORMED')
ORDER BY table_schema, table_name;
