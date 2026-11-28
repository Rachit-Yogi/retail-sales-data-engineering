/* =============================================================================
   03_stage_setup.sql
   Creates the FILE FORMAT (how to read the CSVs) and the INTERNAL STAGE
   (where the CSV files are uploaded before COPY INTO loads them).

   WHERE TO RUN : Snowsight SQL worksheet (after 02_table_creation.sql)
   HOW TO RUN   : Run All
   RE-RUNNABLE  : Yes. CREATE OR REPLACE STAGE removes files already uploaded
                  to the stage; just run load_data.py again afterwards.
   ============================================================================= */

USE ROLE SYSADMIN;
USE WAREHOUSE RETAIL_WH;
USE DATABASE RETAIL_DB;
USE SCHEMA RAW;

/* -----------------------------------------------------------------------------
   1. FILE FORMAT
   A reusable description of the file layout, so every COPY INTO reads the
   CSV files the same way.
     TYPE = CSV                         comma-separated text
     FIELD_DELIMITER = ','              column separator
     SKIP_HEADER = 1                    first line holds column names, not data
     FIELD_OPTIONALLY_ENCLOSED_BY = '"' values may be wrapped in double quotes
                                        (needed when a value contains a comma)
     NULL_IF = ('', 'NULL', 'null')     treat these strings as SQL NULL
     EMPTY_FIELD_AS_NULL = TRUE         an empty field (,,) becomes NULL
     TRIM_SPACE = FALSE                 keep spaces as sent - RAW must stay
                                        untouched; trimming happens in step 05
     DATE_FORMAT = 'YYYY-MM-DD'         how dates are written in the files
     ERROR_ON_COLUMN_COUNT_MISMATCH     a row with too many/few columns is an
                                        error instead of being silently shifted
     COMPRESSION = AUTO                 PUT gzips files; COPY detects it
   ----------------------------------------------------------------------------- */
CREATE OR REPLACE FILE FORMAT RETAIL_DB.RAW.CSV_FORMAT
    TYPE                           = CSV
    FIELD_DELIMITER                = ','
    SKIP_HEADER                    = 1
    FIELD_OPTIONALLY_ENCLOSED_BY   = '"'
    NULL_IF                        = ('', 'NULL', 'null')
    EMPTY_FIELD_AS_NULL            = TRUE
    TRIM_SPACE                     = FALSE
    DATE_FORMAT                    = 'YYYY-MM-DD'
    ERROR_ON_COLUMN_COUNT_MISMATCH = TRUE
    ENCODING                       = 'UTF8'
    COMPRESSION                    = AUTO
    COMMENT                        = 'CSV with header row, used for all retail source files';

/* -----------------------------------------------------------------------------
   2. INTERNAL NAMED STAGE
   A stage is a storage location for files that Snowflake can load from.
   An INTERNAL stage lives inside Snowflake (no AWS/Azure/GCP account needed)
   and is encrypted automatically. Files are uploaded with PUT (Python /
   SnowSQL / Snowflake CLI) or with the Snowsight "+ Files" button.
   Each dataset gets its own folder (path prefix) inside the stage:
       @RETAIL_STAGE/customers/   @RETAIL_STAGE/products/   @RETAIL_STAGE/orders/
   ----------------------------------------------------------------------------- */
CREATE OR REPLACE STAGE RETAIL_DB.RAW.RETAIL_STAGE
    FILE_FORMAT = RETAIL_DB.RAW.CSV_FORMAT
    COMMENT     = 'Internal stage for retail CSV source files';

-- -----------------------------------------------------------------------------
-- 3. VERIFY
-- -----------------------------------------------------------------------------
SHOW FILE FORMATS IN SCHEMA RETAIL_DB.RAW;   -- expected: CSV_FORMAT
SHOW STAGES IN SCHEMA RETAIL_DB.RAW;         -- expected: RETAIL_STAGE (type INTERNAL)
DESC STAGE RETAIL_DB.RAW.RETAIL_STAGE;        -- shows the file format settings
LIST @RETAIL_DB.RAW.RETAIL_STAGE;             -- empty until load_data.py runs
