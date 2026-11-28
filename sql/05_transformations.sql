/* =============================================================================
   05_transformations.sql
   RAW  ->  TRANSFORMED   (cleanse, de-duplicate, validate, reject, enrich)

   WHERE TO RUN : Snowsight SQL worksheet, after the RAW tables are loaded
   HOW TO RUN   : Run All (statements must run in order: customers and
                  products are built before orders, because orders are
                  validated against them)
   RE-RUNNABLE  : Yes. This is a FULL REFRESH: the TRANSFORMED tables and the
                  FULL-load rejected records are rebuilt from RAW every time.

   Pattern used for every entity (the "validate -> split" pattern):
     1. CLEANSE   fix problems that can be fixed safely (TRIM, case, defaults)
     2. DEDUPE    number the copies of each key with ROW_NUMBER()
     3. VALIDATE  CASE expression gives each row a rejection_reason (or NULL)
     4. SPLIT     rejection_reason IS NULL  -> TRANSFORMED table
                  rejection_reason NOT NULL -> TRANSFORMED.REJECTED_RECORDS
   Steps 1-3 are saved in a TRANSIENT staging table (STG_*_VALIDATED) so you
   can inspect exactly why each row passed or failed. TRANSIENT = no Fail-safe
   storage cost, appropriate for intermediate data that can be rebuilt.

   SQL concepts demonstrated: CTEs, ROW_NUMBER, CASE, NULLIF/COALESCE (NULL
   handling), INNER JOIN, LEFT JOIN (anti-join for orphans), GROUP BY + HAVING
   (duplicate detection), aggregate functions, calculated revenue.
   The analytical objects (CUSTOMER_SALES_SUMMARY, PRODUCT_PERFORMANCE,
   MONTHLY_SALES) are built from this layer in 07_analytics.sql.
   ============================================================================= */

USE ROLE SYSADMIN;
USE WAREHOUSE RETAIL_WH;
USE DATABASE RETAIL_DB;

/* =============================================================================
   STEP 0 - EXPLORE: duplicate detection with GROUP BY + HAVING
   GROUP BY order_id     -> one group per order_id
   COUNT(*)              -> how many rows share that order_id
   HAVING COUNT(*) > 1   -> keep only groups with more than one row
                            (HAVING filters groups; WHERE filters rows)
   Expected on the provided data: 15 order_ids, each with 2 copies.
   ============================================================================= */
SELECT order_id,
       COUNT(*) AS copies
FROM RAW.ORDERS
GROUP BY order_id
HAVING COUNT(*) > 1
ORDER BY order_id;

-- A full load replaces the previous FULL-load rejections (history of
-- incremental rejections from the optional script 08 is kept).
DELETE FROM TRANSFORMED.REJECTED_RECORDS WHERE load_type = 'FULL';


/* =============================================================================
   STEP 1 - CUSTOMERS
   ============================================================================= */
CREATE OR REPLACE TRANSIENT TABLE TRANSFORMED.STG_CUSTOMERS_VALIDATED AS
WITH cleaned AS (                                   -- CTE 1: cleansing
    SELECT
        NULLIF(TRIM(customer_id), '')   AS customer_id,   -- '' -> NULL
        NULLIF(TRIM(first_name), '')    AS first_name,
        NULLIF(TRIM(last_name), '')     AS last_name,
        LOWER(NULLIF(TRIM(email), ''))  AS email,         -- emails are case-insensitive
        NULLIF(INITCAP(TRIM(city)), '') AS city,          -- '  pune ' -> 'Pune'
        NULLIF(TRIM(state), '')         AS state,
        registration_date,
        _source_file,
        _loaded_at
    FROM RAW.CUSTOMERS
),
ranked AS (                                         -- CTE 2: number duplicates
    SELECT
        c.*,
        ROW_NUMBER() OVER (
            PARTITION BY c.customer_id               -- restart numbering per customer
            ORDER BY c._loaded_at DESC,               -- newest load first...
                     c.registration_date DESC         -- ...then newest record
        ) AS row_num                                  -- 1 = keep, 2+ = duplicate
    FROM cleaned c
)
SELECT                                              -- validation: first failed rule wins
    r.*,
    CASE
        WHEN r.customer_id IS NULL                    THEN 'MISSING_CUSTOMER_ID'
        WHEN r.row_num > 1                            THEN 'DUPLICATE_CUSTOMER_ID'
        WHEN r.first_name IS NULL OR r.last_name IS NULL THEN 'MISSING_CUSTOMER_NAME'
        WHEN r.city IS NULL OR r.state IS NULL        THEN 'MISSING_LOCATION'
        WHEN r.registration_date IS NULL              THEN 'MISSING_REGISTRATION_DATE'
        ELSE NULL                                     -- passed every rule
    END AS rejection_reason
FROM ranked r;

-- Valid rows -> dimension table
TRUNCATE TABLE TRANSFORMED.CUSTOMERS;
INSERT INTO TRANSFORMED.CUSTOMERS
    (customer_id, first_name, last_name, full_name, email, has_valid_email,
     city, state, registration_date, _source_file, _loaded_at, _transformed_at)
SELECT
    customer_id,
    first_name,
    last_name,
    first_name || ' ' || last_name                        AS full_name,
    email,                                                -- NULL kept: a missing email is a WARNING, not a reason to lose a customer
    CASE WHEN email LIKE '%_@_%._%' THEN TRUE ELSE FALSE END AS has_valid_email,
    city,
    state,
    registration_date,
    _source_file,
    _loaded_at,
    CURRENT_TIMESTAMP()
FROM TRANSFORMED.STG_CUSTOMERS_VALIDATED
WHERE rejection_reason IS NULL;

-- Invalid rows -> quarantine (never silently discarded)
INSERT INTO TRANSFORMED.REJECTED_RECORDS
    (source_table, record_key, rejection_reason, record_content, source_file, load_type)
SELECT
    'RAW.CUSTOMERS',
    customer_id,
    rejection_reason,
    OBJECT_CONSTRUCT_KEEP_NULL(                           -- whole row as JSON
        'customer_id', customer_id, 'first_name', first_name, 'last_name', last_name,
        'email', email, 'city', city, 'state', state,
        'registration_date', registration_date),
    _source_file,
    'FULL'
FROM TRANSFORMED.STG_CUSTOMERS_VALIDATED
WHERE rejection_reason IS NOT NULL;


/* =============================================================================
   STEP 2 - PRODUCTS
   ============================================================================= */
CREATE OR REPLACE TRANSIENT TABLE TRANSFORMED.STG_PRODUCTS_VALIDATED AS
WITH cleaned AS (
    SELECT
        NULLIF(TRIM(product_id), '')     AS product_id,
        NULLIF(TRIM(product_name), '')   AS product_name,
        NULLIF(TRIM(category), '')       AS category,
        COALESCE(NULLIF(TRIM(brand), ''), 'Unbranded') AS brand,   -- default value
        price,
        stock_quantity,
        _source_file,
        _loaded_at
    FROM RAW.PRODUCTS
),
ranked AS (
    SELECT c.*,
           ROW_NUMBER() OVER (PARTITION BY c.product_id ORDER BY c._loaded_at DESC) AS row_num
    FROM cleaned c
)
SELECT
    r.*,
    CASE
        WHEN r.product_id IS NULL                      THEN 'MISSING_PRODUCT_ID'
        WHEN r.row_num > 1                             THEN 'DUPLICATE_PRODUCT_ID'
        WHEN r.product_name IS NULL OR r.category IS NULL THEN 'MISSING_PRODUCT_DETAILS'
        WHEN r.price IS NULL OR r.price <= 0           THEN 'INVALID_PRICE'
        WHEN r.stock_quantity IS NULL OR r.stock_quantity < 0 THEN 'INVALID_STOCK_QUANTITY'
        ELSE NULL
    END AS rejection_reason
FROM ranked r;

TRUNCATE TABLE TRANSFORMED.PRODUCTS;
INSERT INTO TRANSFORMED.PRODUCTS
    (product_id, product_name, category, brand, price, stock_quantity,
     price_band, stock_status, _source_file, _loaded_at, _transformed_at)
SELECT
    product_id,
    product_name,
    category,
    brand,
    price,
    stock_quantity,
    CASE                                                  -- derived attribute
        WHEN price < 1000  THEN 'Budget'
        WHEN price < 10000 THEN 'Mid-range'
        ELSE 'Premium'
    END AS price_band,
    CASE
        WHEN stock_quantity = 0   THEN 'Out of Stock'
        WHEN stock_quantity < 50  THEN 'Low Stock'
        ELSE 'In Stock'
    END AS stock_status,
    _source_file,
    _loaded_at,
    CURRENT_TIMESTAMP()
FROM TRANSFORMED.STG_PRODUCTS_VALIDATED
WHERE rejection_reason IS NULL;

INSERT INTO TRANSFORMED.REJECTED_RECORDS
    (source_table, record_key, rejection_reason, record_content, source_file, load_type)
SELECT
    'RAW.PRODUCTS',
    product_id,
    rejection_reason,
    OBJECT_CONSTRUCT_KEEP_NULL(
        'product_id', product_id, 'product_name', product_name, 'category', category,
        'brand', brand, 'price', price, 'stock_quantity', stock_quantity),
    _source_file,
    'FULL'
FROM TRANSFORMED.STG_PRODUCTS_VALIDATED
WHERE rejection_reason IS NOT NULL;


/* =============================================================================
   STEP 3 - ORDERS
   Orders are validated against the CLEAN customers and products, so an order
   that points to a rejected or non-existent product is caught as an orphan.
   ============================================================================= */
CREATE OR REPLACE TRANSIENT TABLE TRANSFORMED.STG_ORDERS_VALIDATED AS
WITH cleaned AS (
    SELECT
        TRIM(order_id)                                   AS order_id,
        NULLIF(TRIM(customer_id), '')                    AS customer_id,
        NULLIF(TRIM(product_id), '')                     AS product_id,
        quantity,
        order_date,
        INITCAP(TRIM(order_status))                      AS order_status,    -- ' delivered' -> 'Delivered'
        COALESCE(NULLIF(TRIM(payment_method), ''), 'Unknown') AS payment_method, -- NULL -> 'Unknown'
        total_amount,
        _source_file,
        _loaded_at
    FROM RAW.ORDERS
),
ranked AS (
    SELECT
        c.*,
        ROW_NUMBER() OVER (
            PARTITION BY c.order_id
            ORDER BY c._loaded_at DESC, c._source_file DESC
        ) AS row_num        -- the 15 duplicates are exact copies, so which copy
                            -- gets row_num = 1 does not change the result
    FROM cleaned c
)
SELECT
    r.*,
    p.price AS unit_price,                      -- NULL when the product is unknown
    CASE
        WHEN r.row_num > 1                         THEN 'DUPLICATE_ORDER_ID'
        WHEN r.customer_id IS NULL                 THEN 'MISSING_CUSTOMER_ID'
        WHEN r.product_id IS NULL                  THEN 'MISSING_PRODUCT_ID'
        WHEN r.quantity IS NULL OR r.quantity <= 0 THEN 'INVALID_QUANTITY'
        WHEN r.order_date IS NULL                  THEN 'MISSING_ORDER_DATE'
        WHEN r.order_status NOT IN ('Delivered', 'Shipped', 'Processing', 'Cancelled', 'Returned')
             OR r.order_status IS NULL             THEN 'INVALID_ORDER_STATUS'
        WHEN c.customer_id IS NULL                 THEN 'ORPHAN_CUSTOMER_REFERENCE'  -- no match in LEFT JOIN
        WHEN p.product_id IS NULL                  THEN 'ORPHAN_PRODUCT_REFERENCE'
        ELSE NULL
    END AS rejection_reason
FROM ranked r
LEFT JOIN TRANSFORMED.CUSTOMERS c          -- LEFT JOIN keeps every order, even
       ON r.customer_id = c.customer_id    -- when the customer does not exist
LEFT JOIN TRANSFORMED.PRODUCTS p           -- (c.customer_id IS NULL = orphan)
       ON r.product_id = p.product_id;

-- Valid rows -> fact table, with calculated revenue
TRUNCATE TABLE TRANSFORMED.ORDERS;
INSERT INTO TRANSFORMED.ORDERS
    (order_id, customer_id, product_id, quantity, unit_price, order_date, order_month,
     order_status, payment_method, total_amount, calculated_amount, is_revenue_order,
     net_revenue, _load_type, _source_file, _loaded_at, _transformed_at)
SELECT
    s.order_id,
    s.customer_id,
    s.product_id,
    s.quantity,
    p.price                                           AS unit_price,
    s.order_date,
    DATE_TRUNC('MONTH', s.order_date)                 AS order_month,       -- 2025-03-17 -> 2025-03-01
    s.order_status,
    s.payment_method,
    s.total_amount,
    ROUND(s.quantity * p.price, 2)                    AS calculated_amount,
    s.order_status IN ('Delivered', 'Shipped', 'Processing') AS is_revenue_order,
    CASE                                              -- business rule: cancelled and
        WHEN s.order_status IN ('Delivered', 'Shipped', 'Processing')   -- returned orders
            THEN ROUND(s.quantity * p.price, 2)       -- earn no revenue
        ELSE 0
    END                                               AS net_revenue,
    'FULL'                                            AS _load_type,
    s._source_file,
    s._loaded_at,
    CURRENT_TIMESTAMP()
FROM TRANSFORMED.STG_ORDERS_VALIDATED s
INNER JOIN TRANSFORMED.PRODUCTS p                     -- INNER JOIN: only orders whose
        ON s.product_id = p.product_id                -- product exists (always true here)
WHERE s.rejection_reason IS NULL;

INSERT INTO TRANSFORMED.REJECTED_RECORDS
    (source_table, record_key, rejection_reason, record_content, source_file, load_type)
SELECT
    'RAW.ORDERS',
    order_id,
    rejection_reason,
    OBJECT_CONSTRUCT_KEEP_NULL(
        'order_id', order_id, 'customer_id', customer_id, 'product_id', product_id,
        'quantity', quantity, 'order_date', order_date, 'order_status', order_status,
        'payment_method', payment_method, 'total_amount', total_amount),
    _source_file,
    'FULL'
FROM TRANSFORMED.STG_ORDERS_VALIDATED
WHERE rejection_reason IS NOT NULL;


/* =============================================================================
   STEP 4 - RECONCILIATION: every RAW row must be accounted for
   raw_rows = transformed_rows + rejected_rows  (balanced = TRUE)
   Expected on the provided data:
     CUSTOMERS  1000 = 1000 +  0
     PRODUCTS    100 =   98 +  2
     ORDERS    10000 = 9955 + 45
   ============================================================================= */
WITH counts AS (
    SELECT 'CUSTOMERS' AS entity,
           (SELECT COUNT(*) FROM RAW.CUSTOMERS)         AS raw_rows,
           (SELECT COUNT(*) FROM TRANSFORMED.CUSTOMERS) AS transformed_rows,
           (SELECT COUNT(*) FROM TRANSFORMED.REJECTED_RECORDS
             WHERE source_table = 'RAW.CUSTOMERS' AND load_type = 'FULL') AS rejected_rows
    UNION ALL
    SELECT 'PRODUCTS',
           (SELECT COUNT(*) FROM RAW.PRODUCTS),
           (SELECT COUNT(*) FROM TRANSFORMED.PRODUCTS),
           (SELECT COUNT(*) FROM TRANSFORMED.REJECTED_RECORDS
             WHERE source_table = 'RAW.PRODUCTS' AND load_type = 'FULL')
    UNION ALL
    SELECT 'ORDERS',
           (SELECT COUNT(*) FROM RAW.ORDERS),
           (SELECT COUNT(*) FROM TRANSFORMED.ORDERS WHERE _load_type = 'FULL'),
           (SELECT COUNT(*) FROM TRANSFORMED.REJECTED_RECORDS
             WHERE source_table = 'RAW.ORDERS' AND load_type = 'FULL')
)
SELECT entity, raw_rows, transformed_rows, rejected_rows,
       raw_rows = transformed_rows + rejected_rows AS balanced
FROM counts;

-- Why were rows rejected?  (expected: 2 INVALID_PRICE, and 15 + 6 x 5 for orders)
SELECT source_table, rejection_reason, COUNT(*) AS rejected_rows
FROM TRANSFORMED.REJECTED_RECORDS
WHERE load_type = 'FULL'
GROUP BY source_table, rejection_reason
ORDER BY source_table, rejection_reason;

-- Look inside a rejected record (VARIANT -> columns with the : operator)
SELECT record_key,
       rejection_reason,
       record_content:customer_id::STRING  AS customer_id,
       record_content:product_id::STRING   AS product_id,
       record_content:quantity::NUMBER     AS quantity,
       record_content:order_status::STRING AS order_status
FROM TRANSFORMED.REJECTED_RECORDS
WHERE source_table = 'RAW.ORDERS'
ORDER BY rejection_reason, record_key
LIMIT 50;

-- Cleansing worked: only the 5 standard statuses remain, and no NULL payments
SELECT order_status, payment_method = 'Unknown' AS payment_was_missing, COUNT(*) AS orders
FROM TRANSFORMED.ORDERS
GROUP BY 1, 2
ORDER BY 1, 2;
