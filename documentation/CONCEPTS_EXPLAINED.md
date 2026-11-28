# CONCEPTS EXPLAINED — Data Engineering from Zero, Using This Project

This file explains every idea used in the project in simple language. You only need basic Python and SQL. Each concept follows the same seven parts:

1. **What it means** 2. **Why it is required** 3. **Where it is used in this project** 4. **Real-world example** 5. **Simple analogy** 6. **Small code or SQL example** 7. **Likely interview question** (with a short answer)

---

## The whole project in one story

ShopKart India sells products online. Every day its website database records new customers, products and orders. Managers want to know *"How much did we sell last month? Who are our best customers? Which products are failing?"* — but the website database is busy serving shoppers and its data is messy.

So a **data engineer** builds a **pipeline**:

```
Python makes CSV files ──► Python uploads them to a Snowflake STAGE
     ──► COPY INTO puts them in RAW tables (exact copy)
     ──► SQL cleans, de-duplicates, validates ──► TRANSFORMED tables (+ REJECTED_RECORDS)
     ──► SQL aggregates ──► ANALYTICS tables that managers query
```

Every concept below is one piece of that story.

## Contents

| # | Concept | # | Concept |
|---|---|---|---|
| 1 | [Data Engineering](#1-data-engineering) | 21 | [COPY INTO](#21-copy-into) |
| 2 | [ETL](#2-etl) | 22 | [Python-Snowflake Connector](#22-python-snowflake-connector) |
| 3 | [ELT](#3-elt) | 23 | [SQL JOINs](#23-sql-joins) |
| 4 | [Data Pipeline](#4-data-pipeline) | 24 | [CTEs](#24-ctes-common-table-expressions) |
| 5 | [Data Warehouse](#5-data-warehouse) | 25 | [Window Functions](#25-window-functions) |
| 6 | [OLTP vs OLAP](#6-oltp-vs-olap) | 26 | [ROW_NUMBER](#26-row_number) |
| 7 | [Structured Data](#7-structured-data) | 27 | [RANK](#27-rank) |
| 8 | [Synthetic Data](#8-synthetic-data) | 28 | [GROUP BY](#28-group-by-and-having) |
| 9 | [Data Ingestion](#9-data-ingestion) | 29 | [Aggregations](#29-aggregations) |
| 10 | [Data Transformation](#10-data-transformation) | 30 | [NULL Handling](#30-null-handling) |
| 11 | [Data Cleaning](#11-data-cleaning) | 31 | [Data Deduplication](#31-data-deduplication) |
| 12 | [Data Quality](#12-data-quality) | 32 | [Fact Tables](#32-fact-tables) |
| 13 | [RAW Layer](#13-raw-layer) | 33 | [Dimension Tables](#33-dimension-tables) |
| 14 | [Staging](#14-staging) | 34 | [Star Schema](#34-star-schema) |
| 15 | [Snowflake Architecture](#15-snowflake-architecture) | 35 | [Full Load](#35-full-load) |
| 16 | [Virtual Warehouse](#16-virtual-warehouse) | 36 | [Incremental Load](#36-incremental-load) |
| 17 | [Role](#17-role) | 37 | [MERGE](#37-merge) |
| 18 | [Database, Schema and Table](#18-database-schema-and-table) | 38 | [Data Lineage](#38-data-lineage) |
| 19 | [Internal Stage](#19-internal-stage) | 39 | [Audit Logging](#39-audit-logging) |
| 20 | [File Format](#20-file-format) | | [Quick glossary](#quick-glossary) |

---

## 1. Data Engineering

**1. What it means.** Data engineering is building and running the systems that collect data, move it, clean it and store it so that others (analysts, data scientists, managers, applications) can use it reliably.

**2. Why it is required.** Raw data is scattered across systems, arrives in different formats and contains errors. Without data engineering, every analyst would rebuild the same messy cleanup, and different reports would give different answers.

**3. Where it is used in this project.** The entire project: generating source files, loading them into Snowflake, cleaning and validating them, and publishing analytics tables.

**4. Real-world example.** Swiggy collects orders, delivery partner GPS pings and restaurant menus. Data engineers combine them so a dashboard can show "average delivery time per city per hour".

**5. Analogy.** A water-supply system. Rivers (source systems) have dirty water. Engineers build pipes, treatment plants and tanks so that clean water reaches every tap (report).

**6. Example.**
```python
# The smallest possible "data engineering" step: read raw data, clean it, store it.
import pandas as pd
orders = pd.read_csv("data/orders.csv")
orders["order_status"] = orders["order_status"].str.strip().str.title()
orders.drop_duplicates().to_csv("clean_orders.csv", index=False)
```

**7. Interview question.** *What is the difference between a data engineer and a data analyst?*
A data engineer builds and maintains the pipelines and tables; a data analyst queries those tables to answer business questions. In this project I did the engineering (pipeline, quality, model) and also wrote analyst-style queries to prove the tables are useful.

---

## 2. ETL

**1. What it means.** **E**xtract, **T**ransform, **L**oad: take data out of a source, transform it (clean, join, calculate) on a separate processing server, then load the finished result into the target.

**2. Why it is required.** It gives a repeatable, automated way to move data from where it is created to where it is analysed, applying the same business rules every time.

**3. Where it is used in this project.** In the broad sense, the project is an ETL pipeline: Python *extracts* the CSVs and checks them, SQL *transforms*, and the results are *loaded* into TRANSFORMED and ANALYTICS. Technically, the heavy transformation happens inside Snowflake after loading, which is ELT (next concept).

**4. Real-world example.** A bank's nightly job extracts transactions from its core system, converts currencies and masks card numbers in an ETL tool such as Informatica, then loads the result into the reporting database.

**5. Analogy.** Cooking at home and then carrying the finished dish to a party: the work happens before the food arrives.

**6. Example.**
```python
df = pd.read_csv("data/orders.csv")                 # Extract
df = df[df["quantity"] > 0]                          # Transform (in Python)
df.to_sql("orders_clean", connection)                # Load
```

**7. Interview question.** *Is your project ETL or ELT?*
Both words are used loosely. The extract and a first validation happen in Python, but cleansing, deduplication and aggregation run as SQL inside Snowflake after the raw load — so strictly it follows the ELT pattern, which is the usual approach with cloud warehouses.

---

## 3. ELT

**1. What it means.** **E**xtract, **L**oad, **T**ransform: load the raw data into the warehouse first, then transform it there with SQL.

**2. Why it is required.** Cloud warehouses like Snowflake have powerful, scalable compute. Loading raw data first keeps an untouched copy (you can always re-transform) and avoids a separate transformation server.

**3. Where it is used in this project.** `COPY INTO` loads the CSVs unchanged into RAW (E + L). Scripts `05`, `06`, `07` transform inside Snowflake (T).

**4. Real-world example.** A startup lands raw app events into Snowflake every hour with Snowpipe, and dbt models transform them into daily active user tables.

**5. Analogy.** Bringing raw ingredients to the party venue's large kitchen and cooking there. If someone wants a different dish later, the ingredients are still available.

**6. Example.**
```sql
-- L: raw load
COPY INTO RAW.ORDERS FROM @RETAIL_STAGE/orders/ FILE_FORMAT = (FORMAT_NAME = 'CSV_FORMAT');
-- T: transform inside the warehouse
INSERT INTO TRANSFORMED.ORDERS SELECT ... FROM RAW.ORDERS WHERE quantity > 0;
```

**7. Interview question.** *Why is ELT popular with Snowflake?*
Because storage is cheap and compute scales on demand, it is easier to load everything raw and transform with SQL in the warehouse. You also keep the raw history, so if a rule changes you re-run the SQL without re-extracting.

---

## 4. Data Pipeline

**1. What it means.** A sequence of automated steps where the output of one step is the input of the next, moving data from source to destination.

**2. Why it is required.** It makes data movement repeatable, testable and schedulable, instead of manual copy-paste.

**3. Where it is used in this project.** `generate_data.py → validate_data.py → load_data.py → 05 → 06 → 07`. Each step has a clear input, output and check.

**4. Real-world example.** At Flipkart, a pipeline collects clickstream events, sessionises them, joins product data and feeds the recommendation model every night.

**5. Analogy.** A car assembly line: each station does one job and passes the car on; if one station fails, the line stops.

**6. Example.**
```bash
python scripts/generate_data.py && python scripts/validate_data.py && python scripts/load_data.py
```
(`&&` runs the next step only if the previous one succeeded — the scripts return exit code 1 on failure.)

**7. Interview question.** *How would you schedule your pipeline in production?*
With an orchestrator such as Airflow, or Snowflake Tasks for the SQL steps, running daily. Each step would have retries and alerts, and the quality gate (`failing_clean_layer_checks = 0`) would block the analytics refresh if the data was bad. I ran the steps manually here to keep the project simple.

---

## 5. Data Warehouse

**1. What it means.** A central database designed for analysis: it stores large amounts of historical, integrated, cleaned data from many sources and answers big analytical queries quickly.

**2. Why it is required.** Business questions span years of data and many systems. Operational databases are not built for that; a warehouse is.

**3. Where it is used in this project.** Snowflake is the warehouse; `RETAIL_DB` holds the three layers.

**4. Real-world example.** A retail chain keeps 5 years of sales from 2,000 stores in a warehouse to compare this Diwali with the last four.

**5. Analogy.** A library archive: books (data) from many publishers (sources), catalogued and organised so researchers can find answers quickly — not a bookshop counter where sales happen.

**6. Example.**
```sql
-- A typical warehouse question: a year of data, grouped and summarised
SELECT order_month, SUM(net_revenue) FROM TRANSFORMED.ORDERS GROUP BY order_month;
```

**7. Interview question.** *Data warehouse vs data lake?*
A warehouse stores structured, modelled data queried with SQL (Snowflake tables). A lake stores raw files of any type (CSV, JSON, images) cheaply, often in S3. Many companies land data in a lake and load curated data into a warehouse. Snowflake can also query staged files directly.

---

## 6. OLTP vs OLAP

**1. What it means.**
- **OLTP** (Online *Transaction* Processing): many small, fast reads/writes of individual rows — e.g. "insert this order".
- **OLAP** (Online *Analytical* Processing): fewer, large queries that scan and aggregate many rows — e.g. "revenue by month".

**2. Why it is required.** The two workloads need different designs. Running heavy analytics on the OLTP database slows down the website.

**3. Where it is used in this project.** The CSV files represent exports from ShopKart's OLTP systems. Snowflake is the OLAP system where we analyse them.

**4. Real-world example.** IRCTC's booking database (OLTP) handles thousands of ticket bookings per second; a separate warehouse (OLAP) answers "which routes sell out most during festivals?".

**5. Analogy.** A shop's billing counter (OLTP: one customer at a time, fast) vs the owner's monthly accounts review (OLAP: everything at once, summarised).

**6. Example.**
```sql
-- OLTP style: touch one row
UPDATE orders SET order_status = 'Shipped' WHERE order_id = 'O000123';
-- OLAP style: scan everything, aggregate
SELECT category, SUM(net_revenue) FROM ... GROUP BY category;
```

**7. Interview question.** *Why is Snowflake not used as the website's database?*
Snowflake is optimised for OLAP: columnar storage and large parallel scans. A website needs millisecond single-row writes and many concurrent small transactions, which OLTP databases like PostgreSQL or MySQL handle better.

---

## 7. Structured Data

**1. What it means.** Data with a fixed schema: rows and columns, each column with a known type. (Semi-structured = JSON/XML with flexible fields; unstructured = images, audio, free text.)

**2. Why it is required.** Structured data can be stored in tables, validated by type and queried with SQL directly.

**3. Where it is used in this project.** All three CSVs are structured. We also store rejected rows as JSON in a `VARIANT` column — a small example of semi-structured data.

**4. Real-world example.** A payroll table (employee_id, salary, month) is structured; customer support call recordings are unstructured.

**5. Analogy.** A neatly filled Excel sheet with column headers vs a pile of handwritten notes.

**6. Example.**
```sql
-- structured: typed columns
SELECT order_id, quantity FROM TRANSFORMED.ORDERS;
-- semi-structured: fields inside a JSON VARIANT
SELECT record_content:order_status::STRING FROM TRANSFORMED.REJECTED_RECORDS;
```

**7. Interview question.** *How does Snowflake handle JSON?*
With the `VARIANT` data type. You can load JSON into a VARIANT column and query fields with the colon syntax, e.g. `record_content:customer_id::STRING`. I used it to keep the full content of every rejected record.

---

## 8. Synthetic Data

**1. What it means.** Artificially generated data that looks and behaves like real data but describes no real person or business.

**2. Why it is required.** Real customer data is private and protected by law (in India, the Digital Personal Data Protection Act 2023). Synthetic data lets you build and test pipelines safely and share them publicly.

**3. Where it is used in this project.** `generate_data.py` uses Faker (names) and NumPy (IDs, dates, prices, quantities) with a fixed seed of 42, so the data is reproducible. It also injects a known number of errors, so the quality checks have something real to find.

**4. Real-world example.** Banks generate synthetic transactions to test fraud-detection systems without exposing real account holders.

**5. Analogy.** A flight simulator: realistic enough to train on, but nobody is actually in danger.

**6. Example.**
```python
from faker import Faker
import numpy as np
Faker.seed(42); fake = Faker("en_IN")
rng = np.random.default_rng(42)
print(fake.first_name(), rng.integers(1, 6))   # same output every run
```

**7. Interview question.** *Why did you use a random seed?*
So every run produces exactly the same data. That makes tests repeatable: I know there must be 15 duplicates and 45 rejected orders, and that total revenue must be ₹54,748,380.00. If a number changes, something in the code changed.

---

## 9. Data Ingestion

**1. What it means.** Bringing data from its source into your storage platform — the "E" and "L" of ETL/ELT.

**2. Why it is required.** Nothing can be analysed until it is inside the warehouse. Ingestion must be reliable: no lost rows, no duplicates, clear errors.

**3. Where it is used in this project.** `load_data.py`: read CSV with Pandas → connect → `PUT` to stage → `TRUNCATE` + `COPY INTO` RAW → compare row counts.

**4. Real-world example.** Every night, a logistics company ingests delivery files from 50 courier partners via SFTP into its warehouse.

**5. Analogy.** Unloading a delivery truck into a warehouse: count the boxes on the truck, unload, count them on the shelf, sign only if the numbers match.

**6. Example.**
```python
cur.execute("PUT 'file:///home/me/project/data/orders.csv' @RETAIL_DB.RAW.RETAIL_STAGE/orders/")
cur.execute("COPY INTO RAW.ORDERS FROM @RETAIL_DB.RAW.RETAIL_STAGE/orders/ ...")
cur.execute("SELECT COUNT(*) FROM RAW.ORDERS")
```

**7. Interview question.** *Batch vs streaming ingestion?*
Batch loads data in chunks on a schedule (this project: whole files). Streaming loads events continuously within seconds (Kafka, Snowpipe Streaming). Batch is simpler and cheaper; streaming is for when freshness matters, like fraud alerts.

---

## 10. Data Transformation

**1. What it means.** Changing data into a more useful form: cleaning values, joining tables, calculating new columns, aggregating, reshaping.

**2. Why it is required.** Raw data answers no business question directly. "Revenue by month excluding cancellations" needs joins, filters and calculations.

**3. Where it is used in this project.** `05_transformations.sql` (clean, validate, enrich: `calculated_amount`, `net_revenue`, `price_band`) and `07_analytics.sql` (aggregate into summaries and rankings).

**4. Real-world example.** Converting raw GPS pings into "trip distance" and "trip duration" for each Ola ride.

**5. Analogy.** Turning raw cotton into thread, then thread into a shirt.

**6. Example.**
```sql
SELECT order_id,
       quantity * unit_price                AS calculated_amount,   -- new column
       DATE_TRUNC('MONTH', order_date)      AS order_month          -- reshaped date
FROM TRANSFORMED.ORDERS;
```

**7. Interview question.** *Why did you recalculate revenue instead of using total_amount from the file?*
Because the source value cannot be fully trusted. I recompute quantity × catalogue price, and a data quality check (`TOTAL_AMOUNT_MISMATCH`) compares the two. It found 0 mismatches here, but the check would catch a source-system bug.

---

## 11. Data Cleaning

**1. What it means.** Fixing data problems that can be fixed safely: extra spaces, wrong letter case, blank strings, missing values that have a sensible default. Also called *cleansing*.

**2. Why it is required.** `"delivered"`, `" Delivered"` and `"DELIVERED"` are the same status, but SQL treats them as three different values. Without cleaning, `GROUP BY order_status` gives wrong totals.

**3. Where it is used in this project.** `INITCAP(TRIM(order_status))` fixes 30 messy statuses; `COALESCE(..., 'Unknown')` fills 25 blank payment methods; `INITCAP(TRIM(city))` fixes 12 messy cities; `LOWER(email)` standardises emails.

**4. Real-world example.** Standardising phone numbers so `+91 98765 43210`, `09876543210` and `9876543210` are all stored as `9876543210`.

**5. Analogy.** Ironing and folding clothes: the clothes are fine, they just need to look the same before going on the shelf.

**6. Example.**
```sql
SELECT INITCAP(TRIM('  delivered ')) AS status,        -- 'Delivered'
       COALESCE(NULLIF(TRIM(''), ''), 'Unknown') AS payment;   -- 'Unknown'
```

**7. Interview question.** *When should you clean a value and when should you reject the row?*
Clean when the correct value is certain (case, spaces, a documented default). Reject when fixing would mean guessing — a negative quantity or an unknown customer cannot be "fixed" without inventing data.

---

## 12. Data Quality

**1. What it means.** How fit the data is for its purpose. Common dimensions: **completeness** (no missing required values), **uniqueness** (no duplicate keys), **validity** (values follow rules), **consistency/integrity** (references exist), **accuracy** and **timeliness**.

**2. Why it is required.** Decisions made on bad data are bad decisions. Counting 15 duplicate orders twice inflates revenue; orders for non-existent products break joins.

**3. Where it is used in this project.** `06_data_quality.sql` runs 27 checks and writes them to `DATA_QUALITY_REPORT`; invalid rows go to `REJECTED_RECORDS`.

**Validation vs cleansing vs rejection** — three different actions:

| Action | Meaning | Row afterwards | Examples here |
|---|---|---|---|
| **Validation** | *Checking* data against a rule and recording the result | Unchanged | Count duplicate order_ids; count orphan products |
| **Cleansing** | *Fixing* a value when the correct value is certain | Kept, value corrected | `' delivered'` → `'Delivered'`; blank payment → `'Unknown'` |
| **Rejection** | *Isolating* a row that cannot be trusted or fixed | Moved to `REJECTED_RECORDS` with a reason | Negative quantity, missing customer_id, orphan reference |

Some issues are only **warnings**: the row is kept and flagged (8 customers without email are still real customers; `has_valid_email = FALSE`).

**4. Real-world example.** An insurance company rejects claim records with no policy number and sends them back to the branch for correction, while auto-formatting dates.

**5. Analogy.** Airport security. *Validation* is the scanner checking every bag. *Cleansing* is asking you to take your laptop out and re-scan — you continue. *Rejection* is moving a bag with a prohibited item to a separate area — not thrown away, but not allowed on the plane.

**6. Example.**
```sql
SELECT 'INVALID_QUANTITY' AS check_name,
       COUNT(*)                                   AS records_checked,
       COUNT_IF(quantity IS NULL OR quantity <= 0) AS failed_records   -- expected 5
FROM RAW.ORDERS;
```

**7. Interview question.** *How do you make sure invalid data is not silently lost?*
Every row gets a `rejection_reason` or NULL. Valid rows go to the clean table, the others to `REJECTED_RECORDS` with the reason and the full row as JSON. A reconciliation check proves `raw = transformed + rejected` (10,000 = 9,955 + 45), so no row disappears.

---

## 13. RAW Layer

**1. What it means.** The first layer in the warehouse, holding data exactly as received from the source — no business rules applied — plus technical metadata such as the file name and load time. Also called *landing* or *bronze* layer.

**2. Why it is required.** If a transformation has a bug, you can fix the SQL and re-run from RAW without asking the source system for the data again. It is also evidence of what the source actually sent.

**3. Where it is used in this project.** `RAW.CUSTOMERS`, `RAW.PRODUCTS`, `RAW.ORDERS`. The file format uses `TRIM_SPACE = FALSE`, so even `"  pune "` is stored as sent. Duplicates and negative quantities are present in RAW on purpose.

**4. Real-world example.** A telecom company keeps raw call-detail records for months so billing disputes can be re-checked against the original data.

**5. Analogy.** Keeping the original receipt even after you have entered the expense in a spreadsheet.

**6. Example.**
```sql
-- RAW still shows the messy values the source sent
SELECT order_status, COUNT(*) FROM RAW.ORDERS GROUP BY order_status;
```

**7. Interview question.** *Why not clean the data while loading?*
Then the original would be lost. If my cleaning rule were wrong (say I mapped "On Hold" incorrectly), I could not recover the source value. Keeping RAW untouched separates "what we received" from "what we believe is correct".

---

## 14. Staging

**1. What it means.** "Staging" has two common meanings in data engineering:
- a **staging area for files** — a place where files wait before loading (in Snowflake, a *stage*);
- **staging tables** — intermediate tables used during transformation before writing final tables.

**2. Why it is required.** It separates steps: upload files independently of loading; inspect intermediate results before committing them.

**3. Where it is used in this project.** Both kinds: `@RAW.RETAIL_STAGE` holds the uploaded CSV files; `TRANSFORMED.STG_ORDERS_VALIDATED` (and the customer/product equivalents) hold every row with its `rejection_reason` before the split into clean and rejected.

**4. Real-world example.** An ETL job writes the day's transactions to a staging table, runs checks, and only then swaps it into the production table.

**5. Analogy.** The waiting area at a hospital: patients (rows) wait, are checked by a nurse (validation), then go to the right ward (clean table or quarantine).

**6. Example.**
```sql
-- Inspect why rows failed before they are split
SELECT rejection_reason, COUNT(*) FROM TRANSFORMED.STG_ORDERS_VALIDATED GROUP BY 1;
```

**7. Interview question.** *Why are your staging tables TRANSIENT?*
They are rebuilt on every run, so they do not need Snowflake's 7-day Fail-safe recovery storage. Transient tables skip Fail-safe and so cost less storage.

---

## 15. Snowflake Architecture

**1. What it means.** Snowflake is a cloud data platform built from three separate layers:
- **Storage** — data stored in compressed, columnar *micro-partitions* in cloud object storage (AWS S3, Azure Blob or GCS).
- **Compute** — *virtual warehouses* that run queries; each is independent.
- **Cloud services** — the "brain": login, security, metadata, query optimisation, transactions.

**2. Why it is required.** Separating storage from compute means you can scale them independently: many warehouses can read the same data without competing, and you pay for compute only while it runs.

**3. Where it is used in this project.** Data lives in RETAIL_DB (storage); `RETAIL_WH` runs every query (compute); cloud services handle login from Python, track which staged files were loaded, and keep table metadata.

**4. Real-world example.** A company gives the finance team one warehouse and the data science team another; both read the same tables, and a heavy ML query never slows finance reports.

**5. Analogy.** A shared library (storage) with separate reading rooms (warehouses) that can be opened or closed independently, and a front desk (cloud services) that checks membership and knows where every book is.

**6. Example.**
```sql
CREATE WAREHOUSE IF NOT EXISTS RETAIL_WH WAREHOUSE_SIZE = 'XSMALL' AUTO_SUSPEND = 60;
-- same data, different compute:
USE WAREHOUSE RETAIL_WH; SELECT COUNT(*) FROM RETAIL_DB.RAW.ORDERS;
```

**7. Interview question.** *What does "separation of storage and compute" mean?*
Data is stored once, and any number of virtual warehouses can process it. You can resize or pause compute without touching the data, and pay for storage and compute separately.

---

## 16. Virtual Warehouse

**1. What it means.** A named cluster of compute resources in Snowflake that executes queries and loads. Sizes go from X-Small upwards; each size up roughly doubles compute and credit usage.

**2. Why it is required.** No query, `COPY INTO` or transformation runs without an active warehouse.

**3. Where it is used in this project.** `RETAIL_WH`, size XSMALL, `AUTO_SUSPEND = 60` (pause after 60 idle seconds), `AUTO_RESUME = TRUE` (wake on the next query), `INITIALLY_SUSPENDED = TRUE` (no cost until first use).

**4. Real-world example.** An e-commerce company scales its reporting warehouse up during the Big Billion Days sale and back down afterwards.

**5. Analogy.** A taxi meter: it runs only while you ride. Auto-suspend is the driver stopping the meter when you get out.

**6. Example.**
```sql
ALTER WAREHOUSE RETAIL_WH SET WAREHOUSE_SIZE = 'SMALL';   -- scale up
ALTER WAREHOUSE RETAIL_WH SUSPEND;                        -- stop billing now
```

**7. Interview question.** *How are warehouses billed?*
In credits per hour depending on size (X-Small = 1 credit/hour), charged per second with a 60-second minimum each time the warehouse starts. Auto-suspend avoids paying for idle time.

---

## 17. Role

**1. What it means.** A role is a named set of privileges (what you are allowed to do). Privileges are granted to roles, and roles are granted to users. Every object is owned by a role.

**2. Why it is required.** Security and least privilege: people and pipelines get only the access they need.

**3. Where it is used in this project.** Every script runs `USE ROLE SYSADMIN;` and `.env` sets `SNOWFLAKE_ROLE=SYSADMIN`, so the worksheet and Python use the same owner role. `01_database_setup.sql` includes an optional template for a least-privilege `RETAIL_ENGINEER` role.

**4. Real-world example.** Analysts get a `REPORTING_READER` role with SELECT on ANALYTICS only; the pipeline gets a `LOADER` role that can write RAW.

**5. Analogy.** Office ID cards: a "finance" card opens the finance room, an "admin" card opens every room. You give people the card they need, not the master key.

**6. Example.**
```sql
USE ROLE SYSADMIN;
GRANT SELECT ON ALL TABLES IN SCHEMA RETAIL_DB.ANALYTICS TO ROLE REPORTING_READER;
```

**7. Interview question.** *Why not use ACCOUNTADMIN for everything?*
It can change billing, users and security for the whole account; a mistake or leaked credential would be very damaging. SYSADMIN is the standard role for creating databases and warehouses; in production I would create a narrower role for the pipeline.

---

## 18. Database, Schema and Table

**1. What it means.**
- **Database** — top-level container (`RETAIL_DB`).
- **Schema** — a folder inside a database that groups related objects (`RAW`, `TRANSFORMED`, `ANALYTICS`).
- **Table** — stores rows and columns of data (`RAW.ORDERS`). A **view** is a saved query that looks like a table (`ANALYTICS.MONTHLY_SALES`).
- Full name: `DATABASE.SCHEMA.OBJECT` → `RETAIL_DB.RAW.ORDERS`.

**2. Why it is required.** Organisation and security: you can grant access per schema (analysts read ANALYTICS only) and see at a glance which layer a table belongs to.

**3. Where it is used in this project.** One database, three schemas (one per pipeline layer), 8 core tables, 2 analytics tables, 1 view.

**4. Real-world example.** A company has databases per domain (`SALES_DB`, `HR_DB`) and schemas per layer inside each.

**5. Analogy.** A cupboard (database) with labelled shelves (schemas) holding boxes (tables).

**6. Example.**
```sql
CREATE SCHEMA IF NOT EXISTS RETAIL_DB.ANALYTICS;
SELECT * FROM RETAIL_DB.ANALYTICS.MONTHLY_SALES;   -- fully qualified name
```

**7. Interview question.** *Does Snowflake enforce primary keys?*
No. PRIMARY KEY, UNIQUE and FOREIGN KEY are declared but not enforced; only NOT NULL is enforced. That is why I declared keys in TRANSFORMED for documentation but enforce uniqueness myself with `ROW_NUMBER()`, and check it in the data quality report.

---

## 19. Internal Stage

**1. What it means.** A stage is a location where data files are stored so Snowflake can load (or unload) them. An **internal** stage is inside Snowflake's own storage; an **external** stage points to your cloud storage (S3, Azure, GCS). Internal stages come in three types: user (`@~`), table (`@%TABLE`) and **named** (`@MY_STAGE`).

**2. Why it is required.** `COPY INTO` loads from files in a stage, not directly from your laptop. Uploading first also lets you inspect the file in Snowflake before loading.

**3. Where it is used in this project.** Named internal stage `@RETAIL_DB.RAW.RETAIL_STAGE` with one folder per dataset. `PUT` uploads and gzips the files; files are encrypted automatically.

**4. Real-world example.** A team drops daily partner files into an S3 bucket defined as an external stage; Snowpipe loads each new file automatically.

**5. Analogy.** The loading dock of a warehouse: goods are dropped at the dock before being put on shelves.

**6. Example.**
```sql
CREATE OR REPLACE STAGE RETAIL_DB.RAW.RETAIL_STAGE FILE_FORMAT = RETAIL_DB.RAW.CSV_FORMAT;
LIST @RETAIL_DB.RAW.RETAIL_STAGE;      -- see uploaded files
```

**7. Interview question.** *Why a named stage instead of the user stage?*
A named stage is a shared schema object: it can have a default file format, its access can be granted to roles, and other users or pipelines can use it. The user stage belongs to one user only.

---

## 20. File Format

**1. What it means.** A reusable Snowflake object describing how to parse files: type (CSV, JSON, Parquet), delimiter, header rows, quoting, NULL markers, date format, compression.

**2. Why it is required.** Without it, every `COPY INTO` would repeat these options, and a small difference (forgetting `SKIP_HEADER`) would load the header as a data row.

**3. Where it is used in this project.** `RETAIL_DB.RAW.CSV_FORMAT`: `SKIP_HEADER = 1`, `FIELD_OPTIONALLY_ENCLOSED_BY = '"'`, `NULL_IF = ('', 'NULL', 'null')`, `EMPTY_FIELD_AS_NULL = TRUE`, `TRIM_SPACE = FALSE`, `DATE_FORMAT = 'YYYY-MM-DD'`, `ERROR_ON_COLUMN_COUNT_MISMATCH = TRUE`. It is the stage's default and is named in every COPY.

**4. Real-world example.** One format for pipe-delimited bank files and another for JSON API dumps, reused by dozens of loads.

**5. Analogy.** The instruction sheet that tells the warehouse staff how a supplier packs its boxes.

**6. Example.**
```sql
CREATE OR REPLACE FILE FORMAT RETAIL_DB.RAW.CSV_FORMAT
  TYPE = CSV SKIP_HEADER = 1 FIELD_OPTIONALLY_ENCLOSED_BY = '"' NULL_IF = ('', 'NULL');
```

**7. Interview question.** *Why did you set TRIM_SPACE = FALSE?*
RAW should be an exact copy of the source. Trimming happens later in the transformation, where it is visible, tested and counted (`NON_STANDARD_CITY_FORMAT` found 12 rows).

---

## 21. COPY INTO

**1. What it means.** Snowflake's bulk-load command: reads files from a stage and inserts their rows into a table (or, in the other direction, unloads a table to files).

**2. Why it is required.** It is the fastest, most reliable way to load files: parallel, transactional per file, and it remembers which files were loaded (load metadata kept for 64 days) so it does not load the same file twice by accident.

**3. Where it is used in this project.** `load_data.py` and `04_data_loading.sql`. It uses a transformation `SELECT` to add `METADATA$FILENAME` and `CURRENT_TIMESTAMP()`, `ON_ERROR = 'ABORT_STATEMENT'` (no silent partial loads), and `FORCE = TRUE` after a `TRUNCATE` for a clean full reload. The optional incremental script deliberately omits FORCE to show the skip-already-loaded behaviour.

**4. Real-world example.** Loading 500 compressed CSV files of yesterday's transactions into a fact table in minutes.

**5. Analogy.** A conveyor belt from the loading dock to the shelves that refuses to run the same box twice unless you say "force".

**6. Example.**
```sql
COPY INTO RAW.ORDERS (order_id, customer_id, product_id, quantity, order_date,
                      order_status, payment_method, total_amount, _source_file, _loaded_at)
FROM (SELECT t.$1, t.$2, t.$3, t.$4, t.$5, t.$6, t.$7, t.$8, METADATA$FILENAME, CURRENT_TIMESTAMP()
      FROM @RETAIL_DB.RAW.RETAIL_STAGE/orders/ t)
FILE_FORMAT = (FORMAT_NAME = 'RETAIL_DB.RAW.CSV_FORMAT')
ON_ERROR = 'ABORT_STATEMENT';
```

**7. Interview question.** *What ON_ERROR options exist and which did you choose?*
`ABORT_STATEMENT` (default for COPY: stop, load nothing), `CONTINUE` (skip bad rows), `SKIP_FILE` (skip the whole file). I chose ABORT_STATEMENT because a malformed source file should stop the pipeline loudly. Business-rule errors (negative quantity) are type-valid, load into RAW, and are handled in SQL where they are counted and quarantined.

---

## 22. Python-Snowflake Connector

**1. What it means.** `snowflake-connector-python` is Snowflake's official Python library. It opens a session, runs any SQL (including `PUT`) and returns results to Python.

**2. Why it is required.** It lets Python automate steps that cannot run in a browser worksheet, such as uploading local files with `PUT`, and lets you add checks and error handling around SQL.

**3. Where it is used in this project.** `load_data.py`: credentials from `.env` via `python-dotenv` (never hardcoded), `snowflake.connector.connect(...)`, a cursor for `PUT`/`TRUNCATE`/`COPY`/`COUNT`, connection errors caught and explained, connection closed in `finally`.

**4. Real-world example.** An Airflow task uses the connector to run a stored procedure after files arrive.

**5. Analogy.** A phone line between your Python program and Snowflake: dial (connect), talk (execute SQL), listen (fetch results), hang up (close).

**6. Example.**
```python
import os, snowflake.connector
from dotenv import load_dotenv
load_dotenv()
conn = snowflake.connector.connect(account=os.environ["SNOWFLAKE_ACCOUNT"],
                                   user=os.environ["SNOWFLAKE_USER"],
                                   password=os.environ["SNOWFLAKE_PASSWORD"],
                                   warehouse="RETAIL_WH", database="RETAIL_DB", schema="RAW")
try:
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM RAW.ORDERS")
    print(cur.fetchone()[0])
finally:
    conn.close()
```

**7. Interview question.** *How did you keep credentials safe?*
They live in a `.env` file loaded into environment variables; `.env` is in `.gitignore`, and only `.env.example` with placeholders is committed. The script fails with a clear message if a variable is missing. It also supports key-pair authentication, which avoids passwords entirely.

---

## 23. SQL JOINs

**1. What it means.** Combining rows from two tables using a related column.
- **INNER JOIN** — only rows that match in both tables.
- **LEFT JOIN** — all rows from the left table, plus matches from the right (NULLs where there is no match).
- (RIGHT and FULL OUTER joins also exist.)

**2. Why it is required.** Data is split across tables (orders, customers, products). Questions like "revenue by city" need columns from more than one table.

**3. Where it is used in this project.**
- `INNER JOIN TRANSFORMED.PRODUCTS` to get `unit_price` for each valid order.
- `LEFT JOIN TRANSFORMED.CUSTOMERS` in validation: a NULL on the right side means an **orphan** (anti-join).
- `LEFT JOIN` from customers in CUSTOMER_SALES_SUMMARY so customers with no orders still appear (84 never ordered).

**4. Real-world example.** Joining payments to orders to find orders that were never paid (LEFT JOIN, payment is NULL).

**5. Analogy.** Matching students to exam results. INNER: only students who took the exam. LEFT: every student, with a blank for those who were absent.

**6. Example.**
```sql
-- customers who never ordered (LEFT JOIN anti-join)
SELECT c.customer_id, c.full_name
FROM TRANSFORMED.CUSTOMERS c
LEFT JOIN TRANSFORMED.ORDERS o ON c.customer_id = o.customer_id
WHERE o.order_id IS NULL;
```

**7. Interview question.** *How do you find records in table A that have no match in table B?*
`LEFT JOIN B` and filter `WHERE B.key IS NULL` (or `NOT EXISTS`). I use exactly this to detect orders whose customer or product does not exist.

---

## 24. CTEs (Common Table Expressions)

**1. What it means.** A named, temporary result defined with `WITH name AS (...)` at the start of a query and used like a table in the rest of it.

**2. Why it is required.** It breaks a complex query into readable, ordered steps instead of deeply nested subqueries.

**3. Where it is used in this project.** In `05_transformations.sql`, each validation query uses `WITH cleaned AS (...)` then `ranked AS (...)` then the final SELECT. In `07_analytics.sql`, `customer_orders` and `product_sales` CTEs pre-aggregate before joining.

**4. Real-world example.** A monthly KPI query with CTEs for "orders", "returns" and "targets", joined at the end.

**5. Analogy.** Writing rough work on the side of an exam paper, labelling each step, then using the results in the final answer.

**6. Example.**
```sql
WITH cleaned AS (
    SELECT order_id, INITCAP(TRIM(order_status)) AS order_status FROM RAW.ORDERS
)
SELECT order_status, COUNT(*) FROM cleaned GROUP BY order_status;
```

**7. Interview question.** *CTE vs subquery vs temporary table?*
A CTE and a subquery exist only during one query; a CTE is more readable and can be referenced several times. A temporary or transient table persists for the session (or until dropped) and can be inspected by later queries — that is why I saved the validation result in a transient STG table.

---

## 25. Window Functions

**1. What it means.** Functions that calculate across a set of related rows (a "window") while **keeping every row** — unlike GROUP BY, which collapses rows. Syntax: `FUNCTION() OVER (PARTITION BY ... ORDER BY ...)`.

**2. Why it is required.** For rankings, running totals, previous/next values and de-duplication, where you need both row-level detail and group-level calculation.

**3. Where it is used in this project.** `ROW_NUMBER()` (deduplication), `RANK()` (product and customer rankings), `SUM() OVER ()` (revenue share %), `LAG()` (month-over-month growth), and `QUALIFY` (top 3 per category).

**4. Real-world example.** "Show each salesperson's sales and their rank within their region."

**5. Analogy.** In a class, each student keeps their own marksheet (row), but also gets written on it "rank 3 in Section B" (window result).

**6. Example.**
```sql
SELECT order_month, total_revenue,
       LAG(total_revenue) OVER (ORDER BY order_month) AS previous_month_revenue
FROM ANALYTICS.MONTHLY_SALES;
```

**7. Interview question.** *What does PARTITION BY do?*
It splits rows into groups, and the window function restarts for each group. `RANK() OVER (PARTITION BY category ORDER BY revenue DESC)` ranks products separately inside each category.

---

## 26. ROW_NUMBER

**1. What it means.** A window function giving each row in a partition a unique sequential number 1, 2, 3… in the stated order, even when values tie.

**2. Why it is required.** It is the standard way to pick exactly one row per key: the latest record, the first order, or one copy of a duplicate.

**3. Where it is used in this project.** `ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY _loaded_at DESC)` → `row_num = 1` is kept, `row_num > 1` is rejected as `DUPLICATE_ORDER_ID` (15 rows). Also used to find each customer's first order (query 4.13).

**4. Real-world example.** Keeping only the latest address per customer from an address-history table.

**5. Analogy.** Giving tokens at a bank counter: every person gets a different number, even two people who arrived at the same second.

**6. Example.**
```sql
SELECT order_id,
       ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY _loaded_at DESC) AS row_num
FROM RAW.ORDERS
QUALIFY row_num > 1;      -- the 15 duplicate copies
```

**7. Interview question.** *How do you delete duplicates but keep one copy?*
Number rows with `ROW_NUMBER() OVER (PARTITION BY key ORDER BY something)` and keep `row_num = 1`. I do not delete the extras; I move them to `REJECTED_RECORDS` so they stay auditable.

---

## 27. RANK

**1. What it means.** A window function that ranks rows by an ordering; tied rows get the same rank and the next rank is skipped (1, 2, 2, 4). `DENSE_RANK` does not skip (1, 2, 2, 3).

**2. Why it is required.** Business rankings should treat ties fairly — two products with equal revenue deserve the same position.

**3. Where it is used in this project.** `product_rank` and `category_rank` in PRODUCT_PERFORMANCE, `spending_rank` in CUSTOMER_SALES_SUMMARY, and the "top 3 per category" query.

**4. Real-world example.** Exam merit lists: two students with 98 marks both get rank 1; the next student is rank 3.

**5. Analogy.** An Olympic race where two runners tie for gold: both get gold, nobody gets silver, the next runner gets bronze.

**6. Example.**
```sql
SELECT product_name, total_revenue,
       RANK()       OVER (ORDER BY total_revenue DESC) AS rnk,
       DENSE_RANK() OVER (ORDER BY total_revenue DESC) AS dense_rnk,
       ROW_NUMBER() OVER (ORDER BY total_revenue DESC) AS row_num
FROM ANALYTICS.PRODUCT_PERFORMANCE;
```

**7. Interview question.** *ROW_NUMBER vs RANK vs DENSE_RANK?*
For values 100, 90, 90, 80: ROW_NUMBER = 1, 2, 3, 4; RANK = 1, 2, 2, 4; DENSE_RANK = 1, 2, 2, 3. Use ROW_NUMBER to pick one row, RANK or DENSE_RANK for business rankings.

---

## 28. GROUP BY and HAVING

**1. What it means.** `GROUP BY` collapses rows with the same values into one row per group so aggregate functions can summarise each group. `HAVING` filters groups after aggregation (`WHERE` filters rows before).

**2. Why it is required.** Every summary — revenue per month, orders per customer — is a GROUP BY.

**3. Where it is used in this project.** Duplicate detection (`GROUP BY order_id HAVING COUNT(*) > 1`), MONTHLY_SALES (`GROUP BY order_month`), categories above ₹10 lakh (`HAVING SUM(net_revenue) > 1000000`).

**4. Real-world example.** "Show cities where more than 1,000 orders were delivered last month."

**5. Analogy.** Sorting a pile of coins into boxes by value (GROUP BY), counting each box (aggregate), then keeping only boxes with more than 50 coins (HAVING).

**6. Example.**
```sql
SELECT order_id, COUNT(*) AS copies
FROM RAW.ORDERS
GROUP BY order_id
HAVING COUNT(*) > 1;          -- 15 rows on the provided data
```

**7. Interview question.** *WHERE vs HAVING?*
WHERE filters individual rows before grouping and cannot use aggregates; HAVING filters groups after aggregation and can. `WHERE is_revenue_order ... GROUP BY category HAVING SUM(net_revenue) > 1000000` uses both.

---

## 29. Aggregations

**1. What it means.** Functions that turn many values into one: `COUNT`, `SUM`, `AVG`, `MIN`, `MAX`, plus Snowflake's `COUNT_IF(condition)`.

**2. Why it is required.** KPIs are aggregates: total revenue, number of orders, average order value, last purchase date.

**3. Where it is used in this project.** Everywhere in `07`: `SUM(net_revenue)`, `COUNT_IF(is_revenue_order)`, `MAX(order_date)`, `AVG(net_revenue)`; in `06`: `COUNT_IF(quantity <= 0)` for each quality check.

**4. Real-world example.** A daily sales report: number of orders, total sales, average basket size.

**5. Analogy.** Summarising a cricket innings: total runs (SUM), balls faced (COUNT), strike rate (AVG-like), highest score (MAX).

**6. Example.**
```sql
SELECT COUNT(*)                         AS all_orders,
       COUNT_IF(order_status = 'Cancelled') AS cancelled,
       SUM(net_revenue)                 AS revenue,
       ROUND(AVG(net_revenue), 2)       AS avg_including_zeros
FROM TRANSFORMED.ORDERS;
```

**7. Interview question.** *COUNT(*) vs COUNT(column)?*
`COUNT(*)` counts all rows; `COUNT(column)` counts rows where that column is not NULL. `COUNT(DISTINCT order_id)` counts unique values — `COUNT(*) - COUNT(DISTINCT order_id)` is how I count duplicate copies.

---

## 30. NULL Handling

**1. What it means.** NULL means "unknown / missing" — not zero and not an empty string. Any comparison with NULL (`= NULL`, `<> 'x'`) gives NULL (unknown), not TRUE. Tools: `IS NULL`, `IS NOT NULL`, `COALESCE` (first non-NULL value), `NULLIF(a, b)` (NULL if a = b), `NVL`/`IFNULL`.

**2. Why it is required.** Mishandled NULLs silently drop rows from filters, break joins and cause divide-by-zero errors.

**3. Where it is used in this project.**
- `NULLIF(TRIM(customer_id), '')` turns blanks into NULL so they are caught as missing.
- `COALESCE(payment_method, 'Unknown')` gives a default.
- `COALESCE(total_spending, 0)` after a LEFT JOIN for customers with no orders.
- `NULLIF(total_orders, 0)` prevents division by zero in average order value.
- `order_status NOT IN (...) OR order_status IS NULL` — because `NULL NOT IN (...)` is NULL, not TRUE.

**4. Real-world example.** A survey where income is blank: treating blank as 0 would wrongly lower the average.

**5. Analogy.** A blank answer on an exam: you don't know if it was right or wrong — it is "unknown", not "zero".

**6. Example.**
```sql
SELECT customer_id,
       COALESCE(total_spending, 0)                        AS spending,
       ROUND(total_spending / NULLIF(total_orders, 0), 2) AS avg_order_value
FROM ANALYTICS.CUSTOMER_SALES_SUMMARY;
```

**7. Interview question.** *What does `WHERE status <> 'Cancelled'` do to rows where status is NULL?*
It excludes them, because `NULL <> 'Cancelled'` is NULL, not TRUE. To include them write `WHERE status <> 'Cancelled' OR status IS NULL`, or `COALESCE(status, '') <> 'Cancelled'`.

---

## 31. Data Deduplication

**1. What it means.** Detecting and removing (or isolating) repeated records so each real-world entity or event appears once.

**2. Why it is required.** Duplicates inflate counts and revenue. They appear when a source re-sends data, a job is retried, or two systems overlap.

**3. Where it is used in this project.** Detection: `GROUP BY order_id HAVING COUNT(*) > 1`. Resolution: `ROW_NUMBER()`; the extra 15 copies go to `REJECTED_RECORDS`. Prevention at load: `TRUNCATE` + `COPY` (full load) and, in the optional demo, COPY load metadata, in-batch ROW_NUMBER and MERGE on the key.

**4. Real-world example.** A payment gateway retry sends the same payment confirmation twice; the warehouse must count it once.

**5. Analogy.** Removing double entries from a wedding guest list so you don't order two plates for the same person.

**6. Example.**
```sql
SELECT COUNT(*) AS total_rows, COUNT(DISTINCT order_id) AS unique_orders,
       COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_copies     -- 10000, 9985, 15
FROM RAW.ORDERS;
```

**7. Interview question.** *Exact duplicates vs key duplicates?*
Exact duplicates have identical values in every column (`SELECT DISTINCT` removes them). Key duplicates share the key but differ elsewhere — you need a rule for which to keep (latest load, latest update). My `ROW_NUMBER() ... ORDER BY _loaded_at DESC` handles both.

---

## 32. Fact Tables

**1. What it means.** The central table of a dimensional model, storing measurable business events. It has foreign keys to dimensions and numeric **measures**. Its **grain** is what one row represents.

**2. Why it is required.** Analytics are mostly "sum/count a measure, sliced by dimensions" — fact tables are designed for that.

**3. Where it is used in this project.** `TRANSFORMED.ORDERS`. Grain: one row per order. Foreign keys: `customer_id`, `product_id`. Measures: `quantity`, `calculated_amount`, `net_revenue`.

**4. Real-world example.** A supermarket's `FACT_SALES` with one row per item scanned at the till.

**5. Analogy.** A shop's sales register: every line is an event with amounts.

**6. Example.**
```sql
SELECT customer_id, product_id, quantity, net_revenue      -- keys + measures
FROM TRANSFORMED.ORDERS LIMIT 5;
```

**7. Interview question.** *What is the grain of your fact table and why does it matter?*
One row per order. Grain decides which questions you can answer and prevents double counting: if I joined to a table with several rows per order, sums would multiply.

---

## 33. Dimension Tables

**1. What it means.** Tables of descriptive attributes — who, what, where — used to filter, group and label facts.

**2. Why it is required.** They give context to numbers: revenue *by category*, orders *by city*.

**3. Where it is used in this project.** `TRANSFORMED.CUSTOMERS` (name, city, state, registration date) and `TRANSFORMED.PRODUCTS` (name, category, brand, price band, stock status).

**4. Real-world example.** `DIM_STORE` with store name, city, region and manager, used to slice sales.

**5. Analogy.** The contacts list on your phone: the call log (fact) says "called 9876…"; contacts (dimension) tells you that is "Mom, Pune".

**6. Example.**
```sql
SELECT p.category, SUM(o.net_revenue)
FROM TRANSFORMED.ORDERS o JOIN TRANSFORMED.PRODUCTS p ON o.product_id = p.product_id
GROUP BY p.category;
```

**7. Interview question.** *What is a Slowly Changing Dimension?*
A dimension whose attributes change over time, e.g. a customer moving city. SCD Type 1 overwrites the old value; Type 2 keeps history with a new row and valid-from/valid-to dates. This project uses Type 1 behaviour (full refresh); Type 2 is a listed future enhancement.

---

## 34. Star Schema

**1. What it means.** A data model with one fact table in the centre connected directly to several dimension tables — drawn, it looks like a star.

**2. Why it is required.** Simple to understand, simple to query (one join per dimension) and fast for aggregations. It is the most common warehouse model.

**3. Where it is used in this project.** TRANSFORMED: `ORDERS` (fact) → `CUSTOMERS` and `PRODUCTS` (dimensions), with declared primary and foreign keys.

```
            CUSTOMERS
                 │
   PRODUCTS ── ORDERS ── (DATE: future enhancement)
```

**4. Real-world example.** Retail models with `FACT_SALES` joined to `DIM_DATE`, `DIM_STORE`, `DIM_PRODUCT`, `DIM_CUSTOMER`.

**5. Analogy.** A hub airport (fact) with direct flights to many cities (dimensions).

**6. Example.**
```sql
SELECT c.city, p.category, SUM(o.net_revenue) AS revenue
FROM TRANSFORMED.ORDERS o
JOIN TRANSFORMED.CUSTOMERS c ON o.customer_id = c.customer_id
JOIN TRANSFORMED.PRODUCTS  p ON o.product_id  = p.product_id
GROUP BY c.city, p.category;
```

**7. Interview question.** *Star vs snowflake schema?*
In a star schema dimensions are flat (category stored in PRODUCTS). In a snowflake schema dimensions are normalised into sub-tables (PRODUCTS → CATEGORIES). Star means fewer joins and faster, simpler queries; snowflake saves some storage. (The *snowflake schema* has nothing to do with the Snowflake product.)

---

## 35. Full Load

**1. What it means.** Replacing the entire target with a complete fresh copy of the source on every run.

**2. Why it is required.** It is the simplest way to stay correct: no change tracking, and deletions in the source are reflected automatically.

**3. Where it is used in this project.** `load_data.py` truncates each RAW table and reloads it; `05_transformations.sql` truncates and rebuilds the TRANSFORMED tables. Running twice gives the same result (idempotent).

**4. Real-world example.** Nightly reload of a 200-row branch-office reference table.

**5. Analogy.** Repainting the whole wall instead of touching up scratches.

**6. Example.**
```sql
TRUNCATE TABLE RAW.ORDERS;
COPY INTO RAW.ORDERS FROM (...) FILE_FORMAT = (...) FORCE = TRUE;
```

**7. Interview question.** *When does full load stop being a good idea?*
When tables are large (hundreds of millions of rows) or loads must be frequent: reloading everything wastes time and credits. Then you switch to incremental loads.

---

## 36. Incremental Load

**1. What it means.** Processing only new or changed records since the last run, and applying them to the target.

**2. Why it is required.** Faster and cheaper for large or frequently updated data.

**3. Where it is used in this project.** *Optional* `sql/optional/08_incremental_load.sql`: a January-2026 batch of 230 rows (200 new, 20 status changes, 5 unchanged, 5 in-file duplicates) is merged into `TRANSFORMED.ORDERS`.

**4. Real-world example.** Every 15 minutes, load only orders whose `updated_at` is later than the last successful run.

**5. Analogy.** Updating your phone's apps instead of reinstalling the operating system.

**6. Example.**
```sql
-- only the latest batch is processed
SELECT * FROM RAW.ORDERS_INCREMENTAL
WHERE _loaded_at = (SELECT MAX(_loaded_at) FROM RAW.ORDERS_INCREMENTAL);
```

**7. Interview question.** *How do you identify changed rows in an incremental load?*
With a watermark column such as `updated_at` or an increasing ID, change data capture (CDC) from the source, Snowflake Streams on a table, or — as in my demo — by comparing incoming rows to the target on the key and updating only when values differ.

---

## 37. MERGE

**1. What it means.** One SQL statement that compares a source with a target on a key and, per row, UPDATEs (when matched), INSERTs (when not matched) or DELETEs. Often called an *upsert*.

**2. Why it is required.** Incremental loads need "insert if new, update if changed" atomically, without separate statements that could double-insert.

**3. Where it is used in this project.** Optional script 08: `MERGE INTO TRANSFORMED.ORDERS t USING (valid batch rows) s ON t.order_id = s.order_id`. Updates only when status/quantity/payment/product changed; inserts new orders. First run: 200 inserted, 20 updated. Second run: 0 and 0.

**4. Real-world example.** Applying daily price changes from a supplier feed to a product table.

**5. Analogy.** Updating your contacts from a new list: if the name exists and the number changed, update it; if the name is new, add it; if nothing changed, leave it.

**6. Example.**
```sql
MERGE INTO TRANSFORMED.ORDERS t
USING TRANSFORMED.STG_ORDERS_INCREMENTAL s
   ON t.order_id = s.order_id
WHEN MATCHED AND t.order_status <> s.order_status THEN
     UPDATE SET t.order_status = s.order_status
WHEN NOT MATCHED THEN
     INSERT (order_id, customer_id, ...) VALUES (s.order_id, s.customer_id, ...);
```

**7. Interview question.** *How does your pipeline prevent duplicates in incremental loads?*
Three layers: COPY INTO skips files it already loaded (load metadata); ROW_NUMBER removes duplicates inside the batch; MERGE matches on `order_id`, so an existing order can only be updated, never inserted twice. Note the source must be unique per key, otherwise Snowflake raises a nondeterministic-merge error — the ROW_NUMBER step guarantees that.

---

## 38. Data Lineage

**1. What it means.** The ability to trace where data came from, what happened to it and where it went — from a number on a report back to the source file.

**2. Why it is required.** Debugging ("why is this revenue wrong?"), auditing and trust. Regulators and managers ask "where did this number come from?".

**3. Where it is used in this project.** Every RAW row stores `_source_file` (from `METADATA$FILENAME`) and `_loaded_at`; TRANSFORMED keeps them and adds `_transformed_at` and `_load_type`; rejected rows keep `source_file`. The layer names (RAW → TRANSFORMED → ANALYTICS) document the flow.

**4. Real-world example.** A bank traces a regulatory report figure back through its warehouse tables to the exact core-banking extract file.

**5. Analogy.** The "packed on / batch number" label on a medicine strip, which lets the maker trace it back to the factory batch.

**6. Example.**
```sql
SELECT order_id, _source_file, _loaded_at, _transformed_at
FROM TRANSFORMED.ORDERS WHERE order_id = 'O000003';
```

**7. Interview question.** *How would you trace a wrong value in MONTHLY_SALES?*
MONTHLY_SALES is a view over TRANSFORMED.ORDERS, so I find the orders for that month, check their `_source_file` and `_loaded_at`, compare with the RAW rows from the same file, and check `REJECTED_RECORDS` and the quality report from that run.

---

## 39. Audit Logging

**1. What it means.** Recording what each pipeline run did: when it ran, who ran it, what it processed, how many rows were inserted/updated/rejected, and whether it succeeded.

**2. Why it is required.** Monitoring, troubleshooting and accountability. Without it, you cannot answer "did last night's load run, and what did it change?".

**3. Where it is used in this project.** `DATA_QUALITY_REPORT` keeps a timestamped history of every quality run. The optional script 08 writes `TRANSFORMED.ETL_AUDIT_LOG` with rows in batch, rejected, inserted, updated, final row count, status and user, reading MERGE's own result through `RESULT_SCAN(LAST_QUERY_ID())`.

**4. Real-world example.** A job-run table showing every nightly load with start/end time and row counts, used to alert when a count drops suddenly.

**5. Analogy.** A ship's logbook: every voyage records departure, cargo, events and arrival.

**6. Example.**
```sql
SELECT logged_at, process_name, rows_inserted, rows_updated, rows_rejected, status
FROM TRANSFORMED.ETL_AUDIT_LOG ORDER BY audit_id DESC;
```

**7. Interview question.** *What would you put in an audit log?*
Run ID and timestamps, process name, source file, rows read, rows rejected, rows inserted/updated, target row count after the run, status (success/fail), error message and who/what triggered it. Snowflake also keeps its own history in `QUERY_HISTORY` and `COPY_HISTORY`.

---

## Quick glossary

| Term | One-line meaning |
|---|---|
| Credit | Snowflake's unit of compute billing |
| Micro-partition | Snowflake's internal compressed, columnar storage block |
| Time Travel | Query or restore data as it was in the past (default 1 day) |
| Fail-safe | 7-day disaster recovery after Time Travel (not on TRANSIENT tables) |
| TRANSIENT table | Table without Fail-safe — cheaper for rebuildable data |
| VARIANT | Column type that holds JSON/semi-structured data |
| `METADATA$FILENAME` | Name of the staged file a row is read from |
| `QUALIFY` | Filters on window-function results (like HAVING for windows) |
| `COUNT_IF` | Counts rows where a condition is TRUE |
| Idempotent | Running it twice gives the same result as running it once |
| Orphan record | A child row whose parent key does not exist |
| Reconciliation | Proving counts/totals match between source and target |
| Quarantine | Holding invalid records aside instead of deleting them |
| Grain | What one row of a table represents |
