/* =============================================================================
   01_database_setup.sql
   Retail Sales Data Engineering Pipeline - Snowflake environment setup

   WHERE TO RUN : Snowsight > Projects > Worksheets > + (new SQL worksheet)
   HOW TO RUN   : Paste the whole file, then click the down-arrow next to the
                  Run button and choose "Run All" (or press Ctrl/Cmd + Shift + Enter).
   RE-RUNNABLE  : Yes. Every statement uses IF NOT EXISTS, so running it again
                  changes nothing and never deletes data.

   Creates:
     RETAIL_WH                 virtual warehouse (compute)
     RETAIL_DB                 database (storage container)
     RETAIL_DB.RAW             schema - exact copy of the source CSV files
     RETAIL_DB.TRANSFORMED     schema - cleaned, validated, de-duplicated data
     RETAIL_DB.ANALYTICS       schema - business-ready tables and views
   ============================================================================= */

-- -----------------------------------------------------------------------------
-- 1. ROLE
--    A role is a named set of permissions. Objects belong to the role that
--    created them. SYSADMIN is Snowflake's built-in role for creating
--    warehouses and databases. On a free trial your user already has it.
--    (We avoid ACCOUNTADMIN for day-to-day work: least privilege.)
-- -----------------------------------------------------------------------------
USE ROLE SYSADMIN;

-- -----------------------------------------------------------------------------
-- 2. VIRTUAL WAREHOUSE (compute)
--    A warehouse is a cluster of compute that runs your queries. Storage and
--    compute are separate in Snowflake, so you pay for a warehouse only while
--    it is running.
--      WAREHOUSE_SIZE = 'XSMALL'   smallest size: 1 credit/hour, plenty for 10k rows
--      AUTO_SUSPEND = 60           pause after 60 seconds of no queries (saves credits)
--      AUTO_RESUME = TRUE          wake up automatically when a query arrives
--      INITIALLY_SUSPENDED = TRUE  do not start (or bill) until first used
-- -----------------------------------------------------------------------------
CREATE WAREHOUSE IF NOT EXISTS RETAIL_WH
    WAREHOUSE_SIZE      = 'XSMALL'
    AUTO_SUSPEND        = 60
    AUTO_RESUME         = TRUE
    INITIALLY_SUSPENDED = TRUE
    COMMENT             = 'Compute for the retail sales data engineering project';

USE WAREHOUSE RETAIL_WH;

-- -----------------------------------------------------------------------------
-- 3. DATABASE
--    The top-level container that holds schemas, tables, views, stages, etc.
-- -----------------------------------------------------------------------------
CREATE DATABASE IF NOT EXISTS RETAIL_DB
    COMMENT = 'Retail sales data warehouse (ShopKart India - synthetic data)';

USE DATABASE RETAIL_DB;

-- -----------------------------------------------------------------------------
-- 4. SCHEMAS (layers of the pipeline)
--    A schema is a folder inside a database that groups related objects.
--    Data flows RAW -> TRANSFORMED -> ANALYTICS (a "medallion"-style layering).
-- -----------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS RETAIL_DB.RAW
    COMMENT = 'Landing layer: data exactly as received from CSV files, plus load metadata';

CREATE SCHEMA IF NOT EXISTS RETAIL_DB.TRANSFORMED
    COMMENT = 'Cleaned, validated, de-duplicated data; rejected records; data quality report';

CREATE SCHEMA IF NOT EXISTS RETAIL_DB.ANALYTICS
    COMMENT = 'Business-ready aggregated tables and views for reporting';

-- -----------------------------------------------------------------------------
-- 5. VERIFY
--    Expected: RAW, TRANSFORMED, ANALYTICS (plus INFORMATION_SCHEMA and PUBLIC,
--    which Snowflake creates automatically in every database).
-- -----------------------------------------------------------------------------
SHOW WAREHOUSES LIKE 'RETAIL_WH';
SHOW SCHEMAS IN DATABASE RETAIL_DB;

SELECT CURRENT_ROLE()      AS current_role,
       CURRENT_WAREHOUSE() AS current_warehouse,
       CURRENT_DATABASE()  AS current_database;

/* -----------------------------------------------------------------------------
   OPTIONAL (not required for this project): a dedicated least-privilege role.
   In a company you would not use SYSADMIN for a pipeline; you would create a
   role with only the grants it needs. Run as SECURITYADMIN/ACCOUNTADMIN, then
   set SNOWFLAKE_ROLE=RETAIL_ENGINEER in .env. Left commented so the core
   project stays simple.

   USE ROLE SECURITYADMIN;
   CREATE ROLE IF NOT EXISTS RETAIL_ENGINEER;
   GRANT ROLE RETAIL_ENGINEER TO ROLE SYSADMIN;
   GRANT ROLE RETAIL_ENGINEER TO USER <your_user_name>;
   USE ROLE SYSADMIN;
   GRANT USAGE ON WAREHOUSE RETAIL_WH TO ROLE RETAIL_ENGINEER;
   GRANT USAGE ON DATABASE RETAIL_DB TO ROLE RETAIL_ENGINEER;
   GRANT USAGE, CREATE TABLE, CREATE VIEW, CREATE STAGE, CREATE FILE FORMAT
         ON ALL SCHEMAS IN DATABASE RETAIL_DB TO ROLE RETAIL_ENGINEER;
   -- the next three grants only cover objects that already exist, so run them
   -- after 02_table_creation.sql and 03_stage_setup.sql
   GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE
         ON ALL TABLES IN DATABASE RETAIL_DB TO ROLE RETAIL_ENGINEER;
   GRANT READ, WRITE ON ALL STAGES IN DATABASE RETAIL_DB TO ROLE RETAIL_ENGINEER;
   GRANT USAGE ON ALL FILE FORMATS IN DATABASE RETAIL_DB TO ROLE RETAIL_ENGINEER;
   ----------------------------------------------------------------------------- */
