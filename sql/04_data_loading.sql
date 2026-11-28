/* =============================================================================
   04_data_loading.sql
   Loads the staged CSV files into the RAW tables with COPY INTO, then verifies.

   There are two ways to get the data in. Pick ONE:

   PATH A (recommended) - Python does it for you
       VS Code terminal:  python scripts/load_data.py
       The script uploads the files with PUT and runs exactly the COPY INTO
       statements in SECTION 2 below. Afterwards, run only SECTION 3 (verify).

   PATH B (no Python) - Snowsight upload + this script
       1. Snowsight > Data (or Catalog) > Databases > RETAIL_DB > RAW > Stages > RETAIL_STAGE
       2. Click "+ Files". Upload customers.csv with the path/folder set to
          customers   . Repeat for products.csv (folder products) and orders.csv
          (folder orders).
       3. Run SECTIONS 1, 2 and 3 of this file (Run All).

   PATH C (optional, command line) - SnowSQL or Snowflake CLI
       PUT does NOT work inside a Snowsight worksheet; it only works from a
       client such as SnowSQL, Snowflake CLI or the Python connector:
         PUT 'file://C:/path/to/project/data/customers.csv' @RETAIL_DB.RAW.RETAIL_STAGE/customers/ AUTO_COMPRESS=TRUE OVERWRITE=TRUE;
         PUT 'file://C:/path/to/project/data/products.csv'  @RETAIL_DB.RAW.RETAIL_STAGE/products/  AUTO_COMPRESS=TRUE OVERWRITE=TRUE;
         PUT 'file://C:/path/to/project/data/orders.csv'    @RETAIL_DB.RAW.RETAIL_STAGE/orders/    AUTO_COMPRESS=TRUE OVERWRITE=TRUE;
       (macOS/Linux: 'file:///Users/you/project/data/customers.csv')
       Then run SECTIONS 1, 2 and 3.

   WARNING: use one path only. If a folder contains both customers.csv
   (Snowsight upload) and customers.csv.gz (PUT), COPY loads BOTH and every
   row appears twice. Fix with:  REMOVE @RETAIL_DB.RAW.RETAIL_STAGE/customers/;
   ============================================================================= */

USE ROLE SYSADMIN;
USE WAREHOUSE RETAIL_WH;
USE DATABASE RETAIL_DB;
USE SCHEMA RAW;

/* -----------------------------------------------------------------------------
   SECTION 1 - Look at the staged files BEFORE loading
   ----------------------------------------------------------------------------- */

-- Which files are in the stage? Expected: one file in each of the 3 folders.
LIST @RETAIL_DB.RAW.RETAIL_STAGE;

-- You can query a staged file directly, without loading it ($1 = column 1).
-- Good for checking that the file format reads the columns correctly.
SELECT t.$1 AS order_id, t.$2 AS customer_id, t.$3 AS product_id, t.$4 AS quantity,
       t.$5 AS order_date, t.$6 AS order_status, t.$7 AS payment_method, t.$8 AS total_amount,
       METADATA$FILENAME AS file_name, METADATA$FILE_ROW_NUMBER AS row_in_file
FROM @RETAIL_DB.RAW.RETAIL_STAGE/orders/ (FILE_FORMAT => 'RETAIL_DB.RAW.CSV_FORMAT') t
LIMIT 10;

/* -----------------------------------------------------------------------------
   SECTION 2 - FULL LOAD with COPY INTO
   Line by line (orders example):
     TRUNCATE TABLE ...          empty the RAW table first: a full load replaces
                                 the whole snapshot, so re-running never duplicates
     COPY INTO RAW.ORDERS (...)  target table and the columns we fill
     FROM ( SELECT t.$1 ... )    read the staged file; $n = nth column in the CSV
       METADATA$FILENAME         lineage: which file each row came from
       CURRENT_TIMESTAMP()       lineage: when it was loaded
     FROM @.../orders/ t         every file under the orders/ folder of the stage
     FILE_FORMAT = (...)         use the CSV_FORMAT created in 03_stage_setup.sql
     ON_ERROR = 'ABORT_STATEMENT' if any row cannot be parsed, load nothing and
                                 report the error (no silent partial loads)
     FORCE = TRUE                load the file even if Snowflake remembers loading
                                 it before (safe here because we truncated first)
   ----------------------------------------------------------------------------- */

TRUNCATE TABLE IF EXISTS RAW.CUSTOMERS;
COPY INTO RAW.CUSTOMERS (customer_id, first_name, last_name, email, city, state,
                         registration_date, _source_file, _loaded_at)
FROM (
    SELECT t.$1, t.$2, t.$3, t.$4, t.$5, t.$6, t.$7,
           METADATA$FILENAME, CURRENT_TIMESTAMP()
    FROM @RETAIL_DB.RAW.RETAIL_STAGE/customers/ t
)
FILE_FORMAT = (FORMAT_NAME = 'RETAIL_DB.RAW.CSV_FORMAT')
ON_ERROR = 'ABORT_STATEMENT'
FORCE = TRUE;

TRUNCATE TABLE IF EXISTS RAW.PRODUCTS;
COPY INTO RAW.PRODUCTS (product_id, product_name, category, brand, price,
                        stock_quantity, _source_file, _loaded_at)
FROM (
    SELECT t.$1, t.$2, t.$3, t.$4, t.$5, t.$6,
           METADATA$FILENAME, CURRENT_TIMESTAMP()
    FROM @RETAIL_DB.RAW.RETAIL_STAGE/products/ t
)
FILE_FORMAT = (FORMAT_NAME = 'RETAIL_DB.RAW.CSV_FORMAT')
ON_ERROR = 'ABORT_STATEMENT'
FORCE = TRUE;

TRUNCATE TABLE IF EXISTS RAW.ORDERS;
COPY INTO RAW.ORDERS (order_id, customer_id, product_id, quantity, order_date,
                      order_status, payment_method, total_amount, _source_file, _loaded_at)
FROM (
    SELECT t.$1, t.$2, t.$3, t.$4, t.$5, t.$6, t.$7, t.$8,
           METADATA$FILENAME, CURRENT_TIMESTAMP()
    FROM @RETAIL_DB.RAW.RETAIL_STAGE/orders/ t
)
FILE_FORMAT = (FORMAT_NAME = 'RETAIL_DB.RAW.CSV_FORMAT')
ON_ERROR = 'ABORT_STATEMENT'
FORCE = TRUE;

/* -----------------------------------------------------------------------------
   SECTION 3 - VERIFY THE LOAD (run this after Path A, B or C)
   ----------------------------------------------------------------------------- */

-- 3.1 Row counts. Expected: CUSTOMERS 1000, PRODUCTS 100, ORDERS 10000
SELECT 'RAW.CUSTOMERS' AS table_name, COUNT(*) AS row_count FROM RAW.CUSTOMERS
UNION ALL
SELECT 'RAW.PRODUCTS', COUNT(*) FROM RAW.PRODUCTS
UNION ALL
SELECT 'RAW.ORDERS', COUNT(*) FROM RAW.ORDERS;

-- 3.2 Lineage: which file did the rows come from and when?
SELECT _source_file, MIN(_loaded_at) AS loaded_at, COUNT(*) AS row_count
FROM RAW.ORDERS
GROUP BY _source_file;

-- 3.3 Sample rows
SELECT * FROM RAW.ORDERS ORDER BY order_id LIMIT 10;

-- 3.4 Snowflake's own load history for the last 24 hours
--     (status LOADED, row_count and error details per file)
SELECT file_name, table_name, status, row_count, row_parsed, first_error_message, last_load_time
FROM TABLE(RETAIL_DB.INFORMATION_SCHEMA.COPY_HISTORY(
        TABLE_NAME => 'ORDERS',
        START_TIME => DATEADD(HOUR, -24, CURRENT_TIMESTAMP())))
ORDER BY last_load_time DESC;

-- 3.5 Proof that RAW is untouched: the messy values are still there
SELECT order_status, COUNT(*) AS rows_with_this_text
FROM RAW.ORDERS
GROUP BY order_status
ORDER BY rows_with_this_text DESC;
