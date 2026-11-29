# PROJECT GUIDE — Build the Retail Sales Pipeline Step by Step

This handbook takes you from an empty laptop to a working pipeline in Snowflake. Follow the steps in order; none can be skipped.

**How commands are labelled**

| Label | Where you type it |
|---|---|
| **[VS Code terminal]** | The terminal inside VS Code (`Terminal → New Terminal`), opened in the project folder |
| **[Python]** | A Python script run from the VS Code terminal (`python scripts/...`) |
| **[Snowflake worksheet]** | A SQL worksheet in Snowsight (Snowflake's web interface) |
| **[Git]** | Git commands, typed in the VS Code terminal |

On macOS/Linux, if `python` is not found, use `python3` (and `pip3`).

---

## Contents

1. [Time plan](#1-time-plan-one-day)
2. [Prerequisites](#2-prerequisites)
3. [Data dictionary](#3-data-dictionary)
4. [Software installation](#4-software-installation)
5. [Snowflake account setup](#5-snowflake-account-setup)
6. [Local project setup](#6-local-project-setup)
7. [Python environment setup](#7-python-environment-setup)
8. [Dataset generation](#8-dataset-generation)
9. [Local validation](#9-local-validation)
10. [Snowflake configuration](#10-snowflake-configuration)
11. [Database and schema creation](#11-database-and-schema-creation)
12. [Table creation](#12-table-creation)
13. [Stage creation](#13-stage-and-file-format-creation)
14. [Configure credentials (.env)](#14-configure-credentials-env)
15. [CSV uploading and COPY INTO](#15-csv-uploading-and-copy-into)
16. [SQL transformations](#16-sql-transformations)
17. [Data quality checks](#17-data-quality-checks)
18. [Analytical queries](#18-analytical-query-execution)
19. [Optional: incremental load](#19-optional-incremental-load-with-merge)
20. [Testing](#20-testing)
21. [SQL walkthrough (line by line)](#21-sql-walkthrough-line-by-line)
22. [GitHub upload](#22-github-upload)
23. [Cost control and cleanup](#23-cost-control-and-cleanup)
24. [What needs a live Snowflake account](#24-what-needs-a-live-snowflake-account)
25. [Full-stack web dashboard](#25-full-stack-web-dashboard)

---

## 1. Time plan (one day)

| Time | Activity | Steps |
|---|---|---|
| 0:00 – 0:45 | Install tools, create Snowflake trial | 2–5 |
| 0:45 – 1:30 | Project setup, generate and validate data | 6–9 |
| 1:30 – 2:30 | Snowflake objects, credentials, load data | 10–15 |
| 2:30 – 4:00 | Transformations, data quality, analytics | 16–18 |
| 4:00 – 5:00 | Run all tests, take screenshots | 20 |
| 5:00 – 5:30 | Push to GitHub | 22 |
| 5:30 – 6:30 | Run the web dashboard and its tests | 25 |
| 6:30 – 8:00 | Read CONCEPTS_EXPLAINED.md, INTERVIEW_PREPARATION.md, WEBAPP_GUIDE.md; optional step 19 | — |

---

## 2. Prerequisites

- A laptop with Windows 10/11, macOS or Linux, and internet access.
- Basic Python (running scripts, functions) and basic SQL (SELECT, WHERE, GROUP BY, JOIN).
- An email address for the Snowflake trial (a trial does not need a credit card).
- A GitHub account (free) for the final step.

---

## 3. Data dictionary

### 3.1 customers.csv → `RAW.CUSTOMERS` → `TRANSFORMED.CUSTOMERS`

| Column | Snowflake type | Example | Purpose |
|---|---|---|---|
| customer_id | VARCHAR(10) NOT NULL | `C0001` | Unique business key of a customer; joins to orders |
| first_name | VARCHAR(100) | `Neha` | Customer's first name |
| last_name | VARCHAR(100) | `Pillai` | Customer's last name |
| email | VARCHAR(255) | `neha.pillai0001@hotmail.com` | Contact address; 8 are missing on purpose |
| city | VARCHAR(100) | `Kochi` | City (25 Indian cities); 12 are messy on purpose, e.g. `"  pune "` |
| state | VARCHAR(100) | `Kerala` | State/UT, consistent with city |
| registration_date | DATE | `2024-05-02` | Sign-up date, 2022-01-01 to 2024-12-31 (always before any order) |

Added in TRANSFORMED: `full_name` (first + last), `has_valid_email` (BOOLEAN), lineage columns.

### 3.2 products.csv → `RAW.PRODUCTS` → `TRANSFORMED.PRODUCTS`

| Column | Snowflake type | Example | Purpose |
|---|---|---|---|
| product_id | VARCHAR(10) NOT NULL | `P0001` | Unique business key of a product |
| product_name | VARCHAR(200) | `boAt Smartwatch Edge` | Display name (brand + item + model) |
| category | VARCHAR(50) | `Electronics` | One of 8 retail categories |
| brand | VARCHAR(100) | `boAt` | Brand that makes the item |
| price | NUMBER(10,2) | `1499.00` | Unit selling price in INR; P0099 (-499) and P0100 (0) are invalid on purpose |
| stock_quantity | NUMBER(10,0) | `207` | Units in stock (0–500) |

Added in TRANSFORMED: `price_band` (Budget < ₹1,000 ≤ Mid-range < ₹10,000 ≤ Premium), `stock_status` (Out of Stock / Low Stock < 50 / In Stock).

### 3.3 orders.csv → `RAW.ORDERS` → `TRANSFORMED.ORDERS`

| Column | Snowflake type | Example | Purpose |
|---|---|---|---|
| order_id | VARCHAR(10) NOT NULL | `O000001` | Unique business key of an order (15 duplicates in RAW on purpose) |
| customer_id | VARCHAR(10) | `C0183` | Foreign key → customers (who bought) |
| product_id | VARCHAR(10) | `P0048` | Foreign key → products (what was bought) |
| quantity | NUMBER(10,0) | `1` | Units ordered (1–5; 5 negative on purpose) |
| order_date | DATE | `2025-01-01` | Order date, 2025-01-01 to 2025-12-31 |
| order_status | VARCHAR(30) | `Delivered` | Delivered / Shipped / Processing / Cancelled / Returned |
| payment_method | VARCHAR(30) | `UPI` | UPI, Credit Card, Debit Card, Cash on Delivery, Net Banking, Wallet |
| total_amount | NUMBER(12,2) | `1099.00` | Order value from the source = quantity × price |

Added in TRANSFORMED: `unit_price`, `order_month`, `calculated_amount` (quantity × unit_price), `is_revenue_order` (TRUE unless Cancelled/Returned), `net_revenue`, `_load_type`.

### 3.4 Lineage columns (every RAW and TRANSFORMED table)

| Column | Type | Purpose |
|---|---|---|
| _source_file | VARCHAR(500) | Staged file the row came from (`METADATA$FILENAME`) |
| _loaded_at | TIMESTAMP_NTZ | When `COPY INTO` loaded it |
| _transformed_at | TIMESTAMP_NTZ | When step 05 wrote it (TRANSFORMED only) |

### 3.5 Relationships

```
CUSTOMERS (1) ────< ORDERS >──── (1) PRODUCTS
customer_id          customer_id, product_id      product_id
```

One customer has many orders; one product appears in many orders. In the clean layer every order has exactly one valid customer and one valid product.

---

## 4. Software installation

### 4.1 Python 3.10 or newer
- **Windows:** download from python.org/downloads. In the installer, **tick "Add python.exe to PATH"**, then Install.
- **macOS:** download from python.org or `brew install python`.
- **Linux:** `sudo apt install python3 python3-venv python3-pip`.

Check — **[VS Code terminal]**
```bash
python --version        # expected: Python 3.10.x or newer
```

### 4.2 Visual Studio Code
Download from code.visualstudio.com. Install the **Python** extension (Microsoft) from the Extensions panel.

### 4.3 Git
Download from git-scm.com (Windows: keep the default options). Then set your identity — **[Git]**
```bash
git --version
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
```

---

## 5. Snowflake account setup

1. Go to **signup.snowflake.com** and start a free trial.
2. Choose an edition (**Enterprise** or **Standard** — both work), cloud provider **AWS**, and the region closest to you (e.g. **Asia Pacific (Mumbai)**).
3. Activate the account from the email, then create your username and password. **Write down the username.**
4. You land in **Snowsight**, Snowflake's web UI.
5. Find your **account identifier** (needed in step 14):
   - Click your name (bottom-left) → **Account** → **View account details**, *or*
   - **[Snowflake worksheet]** `SELECT CURRENT_ORGANIZATION_NAME() || '-' || CURRENT_ACCOUNT_NAME();`
   - It looks like `ABCDEFG-XY12345`.

> Trial accounts get free credits for 30 days. An XSMALL warehouse that auto-suspends after 60 seconds uses very little, and this whole project should consume only a small fraction of the credits.

**How to open a worksheet:** in Snowsight's left menu go to **Projects → Worksheets** and click **+** (SQL Worksheet). Snowsight's menus change from time to time; on some accounts the editor is called **Workspaces**. Any SQL editor in Snowsight works.

**How to run a script:** paste the whole file, then use the dropdown next to the blue Run button → **Run All** (shortcut Ctrl+Shift+Enter / Cmd+Shift+Enter). Plain **Run** executes only the statement under the cursor.

---

## 6. Local project setup

1. Extract the ZIP, e.g. to `C:\Projects\retail-sales-data-engineering` or `~/Projects/retail-sales-data-engineering`.
2. In VS Code: **File → Open Folder…** → choose `retail-sales-data-engineering`.
3. Open a terminal: **Terminal → New Terminal**. Check you are in the right folder — **[VS Code terminal]**

```bash
# Windows PowerShell
dir
# macOS / Linux
ls
```
Expected: `data  documentation  scripts  sql  README.md  requirements.txt  .env.example ...`

---

## 7. Python environment setup

A virtual environment keeps this project's packages separate from the rest of your computer.

**[VS Code terminal]**
```bash
python -m venv venv
```

Activate it:
```bash
# Windows PowerShell
venv\Scripts\Activate.ps1
# Windows Command Prompt
venv\Scripts\activate.bat
# macOS / Linux
source venv/bin/activate
```
Your prompt now starts with `(venv)`. Activate it again every time you open a new terminal.

> PowerShell error "running scripts is disabled on this system"? Run once:
> `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`, then activate again.

Install the packages:
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

Check — **[VS Code terminal]**
```bash
python -c "import pandas, numpy, faker, snowflake.connector, dotenv; print('All packages OK')"
```
Expected: `All packages OK`

In VS Code, press Ctrl+Shift+P → **Python: Select Interpreter** → choose the one inside `venv`.

---

## 8. Dataset generation

The ZIP already contains the CSV files, but generate them yourself so you know how it works.

**[Python]**
```bash
python scripts/generate_data.py
```

Expected output (with Faker installed):
```
================================================================
 Retail Sales Pipeline - Synthetic Data Generator
================================================================

[1/4] Generating customers ...
  Names generated with: Faker (en_IN)
[2/4] Generating products ...
[3/4] Generating orders ...
[4/4] Generating optional incremental batch ...

  Saved data/customers.csv                          1,000 rows
  Saved data/products.csv                             100 rows
  Saved data/orders.csv                            10,000 rows
  Saved data/incremental/orders_incremental.csv       230 rows

Done. Next step: python scripts/validate_data.py
```

**What the script does**
- One NumPy random generator with `SEED = 42` creates every ID, date, price, quantity and relationship, so the numbers are identical on every run and every computer.
- Faker (locale `en_IN`, also seeded) creates Indian first and last names. If Faker is missing, a built-in name list is used and a warning is printed. Only names and emails differ between the two modes.
- Orders only use customers and products that exist (valid relationships), except for the 10 orphan rows injected on purpose.
- Order dates follow a seasonal pattern: Oct–Dec are busier (festive season). Orders after 20 December are more likely to still be Processing/Shipped.
- `total_amount = quantity × price`.

---

## 9. Local validation

**[Python]**
```bash
python scripts/validate_data.py
```

What to look for (actual output from the shipped files, shortened):
```
PART A - File and schema checks
  [PASS] customers: columns match schema
  [PASS] customers: row count = 1,000  (found 1,000)
  [PASS] products: row count = 100  (found 100)
  [PASS] orders: row count = 10,000  (found 10,000)
  ...
PART B - Data-quality profile (same checks as sql/06_data_quality.sql)
  [FOUND] Duplicate order IDs (extra copies)            15   15 injected
  [FOUND] Missing customer_id in orders                  5   5 injected
  ...
PART C - Expected Snowflake results (compare after running the SQL)
  TRANSFORMED.CUSTOMERS rows ........    1,000
  TRANSFORMED.PRODUCTS rows .........       98
  TRANSFORMED.ORDERS rows ...........    9,955
  REJECTED_RECORDS (orders) .........       45
  Revenue orders (excl. Cancelled/Returned)    8,026
  Total revenue (INR) ......................    54,748,380.00
  Average order value (INR) ................         6,821.38
 RESULT: files are ready to load into Snowflake.
```

**Keep this output open.** Part C is the answer key for the Snowflake tests in step 20.

---

## 10. Snowflake configuration

**[Snowflake worksheet]** Open a new worksheet and run:
```sql
SELECT CURRENT_USER(), CURRENT_ROLE(), CURRENT_ACCOUNT_NAME(), CURRENT_REGION();
SHOW GRANTS TO USER <your_username>;   -- replace with the name returned by CURRENT_USER()
```
Expected: your user is granted `ACCOUNTADMIN` (which includes `SYSADMIN`). All project scripts use `USE ROLE SYSADMIN;` so objects are owned by SYSADMIN, the role Python will also use.

---

## 11. Database and schema creation

**[Snowflake worksheet]** Open `sql/01_database_setup.sql` in VS Code, copy everything, paste into a new worksheet, **Run All**.

Creates warehouse `RETAIL_WH` (XSMALL, auto-suspend 60 s), database `RETAIL_DB`, schemas `RAW`, `TRANSFORMED`, `ANALYTICS`.

Expected from `SHOW SCHEMAS IN DATABASE RETAIL_DB;`: `ANALYTICS`, `INFORMATION_SCHEMA`, `PUBLIC`, `RAW`, `TRANSFORMED`.

---

## 12. Table creation

**[Snowflake worksheet]** Paste `sql/02_table_creation.sql` → **Run All**.

Expected final result: 3 tables in RAW (`CUSTOMERS`, `ORDERS`, `PRODUCTS`) and 5 in TRANSFORMED (`CUSTOMERS`, `DATA_QUALITY_REPORT`, `ORDERS`, `PRODUCTS`, `REJECTED_RECORDS`), all with `row_count` 0 (DATA_QUALITY_REPORT keeps old rows if you re-run).

---

## 13. Stage and file format creation

**[Snowflake worksheet]** Paste `sql/03_stage_setup.sql` → **Run All**.

Expected: `SHOW FILE FORMATS` lists `CSV_FORMAT`; `SHOW STAGES` lists `RETAIL_STAGE`; `LIST @RETAIL_DB.RAW.RETAIL_STAGE` returns no rows yet.

---

## 14. Configure credentials (.env)

**[VS Code terminal]**
```bash
# Windows PowerShell
Copy-Item .env.example .env
# macOS / Linux
cp .env.example .env
```

Open `.env` in VS Code and fill in:
```ini
SNOWFLAKE_ACCOUNT=ABCDEFG-XY12345      # from step 5
SNOWFLAKE_USER=your_username
SNOWFLAKE_PASSWORD=your_password
SNOWFLAKE_ROLE=SYSADMIN
SNOWFLAKE_WAREHOUSE=RETAIL_WH
SNOWFLAKE_DATABASE=RETAIL_DB
SNOWFLAKE_SCHEMA=RAW
```

`.env` is listed in `.gitignore`, so it will never be pushed to GitHub. If your user has MFA enabled or password sign-in is blocked, see TROUBLESHOOTING.md §3 (MFA passcode and key-pair options are built into `load_data.py`).

---

## 15. CSV uploading and COPY INTO

### 15.1 Dry run first (no Snowflake needed) — **[Python]**
```bash
python scripts/load_data.py --dry-run
```
Prints the row counts and every `PUT`, `TRUNCATE` and `COPY INTO` statement the script will run.

### 15.2 Real load — **[Python]**
```bash
python scripts/load_data.py
```

What happens, in plain words:
1. **Extract** — Pandas reads each CSV and checks its columns and row count.
2. **Connect** — the connector logs in with the values from `.env`.
3. **Upload** — `PUT` copies each file into the internal stage (`@RETAIL_STAGE/customers/` …), compressing it to `.csv.gz`.
4. **Load** — the RAW table is emptied (`TRUNCATE`), then `COPY INTO` reads the staged file and inserts every row, adding the file name and load time.
5. **Verify** — `SELECT COUNT(*)` in Snowflake is compared with the CSV row count.

Expected output (the layout your run will show; file sizes, versions and timings will differ):
```
[1/3] Reading CSV files with Pandas
  customers.csv   1,000 rows, 7 columns
  products.csv      100 rows, 6 columns
  orders.csv     10,000 rows, 8 columns

[2/3] Connecting to Snowflake
  Connecting to account 'ABCDEFG-XY12345' as 'YOUR_USER' (role SYSADMIN, warehouse RETAIL_WH) ...
  Connected. account=XY12345 role=SYSADMIN warehouse=RETAIL_WH version=<version>

[3/3] Uploading to stage and loading RAW tables

  --- customers ---
  PUT   customers.csv -> customers.csv.gz : UPLOADED
  COPY  customers/customers.csv.gz : LOADED (parsed 1000, loaded 1000, errors 0)
  CHECK RETAIL_DB.RAW.CUSTOMERS: CSV rows 1,000 | Snowflake rows 1,000 -> OK
  ...
 Table                       CSV rows   Snowflake  Status
 RETAIL_DB.RAW.CUSTOMERS        1,000       1,000  OK
 RETAIL_DB.RAW.PRODUCTS           100         100  OK
 RETAIL_DB.RAW.ORDERS          10,000      10,000  OK
 Load complete. Next: run sql/05_transformations.sql
```

### 15.3 Alternative without Python (Path B)
Upload the three CSVs in Snowsight (**RETAIL_DB → RAW → Stages → RETAIL_STAGE → + Files**, folders `customers`, `products`, `orders`), then run all of `sql/04_data_loading.sql`. Use only one path, never both (see the warning at the top of script 04).

### 15.4 Verify — **[Snowflake worksheet]**
Run **SECTION 3** of `sql/04_data_loading.sql` (select those lines and press Run, or Run All if you used Path B). Expected row counts: 1000 / 100 / 10000, and the status list still shows the messy values such as `delivered`, `SHIPPED`, `Unknown` — RAW is untouched.

---

## 16. SQL transformations

**[Snowflake worksheet]** Paste `sql/05_transformations.sql` → **Run All**.

For customers, products and orders, the script cleanses values, numbers duplicates with `ROW_NUMBER()`, gives each row a `rejection_reason` with `CASE`, and splits rows into the TRANSFORMED table or `REJECTED_RECORDS`.

Expected reconciliation (last result tabs):

| ENTITY | RAW_ROWS | TRANSFORMED_ROWS | REJECTED_ROWS | BALANCED |
|---|---:|---:|---:|---|
| CUSTOMERS | 1000 | 1000 | 0 | TRUE |
| PRODUCTS | 100 | 98 | 2 | TRUE |
| ORDERS | 10000 | 9955 | 45 | TRUE |

Expected rejection reasons: `RAW.ORDERS` — DUPLICATE_ORDER_ID 15, INVALID_ORDER_STATUS 5, INVALID_QUANTITY 5, MISSING_CUSTOMER_ID 5, MISSING_PRODUCT_ID 5, ORPHAN_CUSTOMER_REFERENCE 5, ORPHAN_PRODUCT_REFERENCE 5; `RAW.PRODUCTS` — INVALID_PRICE 2.

Expected status mix in TRANSFORMED.ORDERS: Delivered 7,589 · Cancelled 1,154 · Returned 775 · Shipped 352 · Processing 85.

---

## 17. Data quality checks

**[Snowflake worksheet]** Paste `sql/06_data_quality.sql` → **Run All**.

Expected in the latest report:
- **RAW / FAIL** (expected — these issues were found and handled): DUPLICATE_ORDER_ID 15, MISSING_CUSTOMER_ID 5, MISSING_PRODUCT_ID 5, INVALID_QUANTITY 5, INVALID_ORDER_STATUS 5, ORPHAN_CUSTOMER_REFERENCE 5, ORPHAN_PRODUCT_REFERENCE 5, INVALID_PRICE 2.
- **RAW / WARN**: NON_STANDARD_STATUS_FORMAT 30, MISSING_PAYMENT_METHOD 25, NON_STANDARD_CITY_FORMAT 12, MISSING_EMAIL 8.
- **Everything else PASS**, including every TRANSFORMED and RECONCILIATION check.
- The quality-gate query returns `failing_clean_layer_checks = 0`.

---

## 18. Analytical query execution

**[Snowflake worksheet]** Paste `sql/07_analytics.sql` → **Run All**. Click through the result tabs (one per query).

Expected highlights:

| Query | Expected result |
|---|---|
| 4.1 Headline KPIs | completed_orders 8,026 · total_revenue 54,748,380.00 · AOV 6,821.38 · cancellation_rate_pct 11.59 |
| 4.2 Monthly trend | 12 rows; November highest revenue (6,176,490.00) |
| 4.4 Top product | P0017 Dell Laptop Air, revenue 12,164,182.00 |
| 4.6 Category revenue > ₹10 lakh | Electronics, Fashion, Home & Kitchen, Sports & Fitness |
| 4.9 Payment mix | UPI first with 3,193 orders |
| 4.10 Loyal customers (≥ 20 orders) | 85 customers |
| 4.11 Never ordered | 84 customers |
| 4.12 Segments | Platinum 66 · Gold 158 · Silver 268 · Bronze 409 · No Purchases 99 |
| 4.14 Revenue tests | `ALL_MATCH = TRUE` |

> "No Purchases" (99) is larger than "never ordered" (84) because 15 customers placed orders that were all cancelled or returned.

Tip: on a result grid click **Chart** to visualise MONTHLY_SALES (X = MONTH_LABEL, Y = TOTAL_REVENUE) for a screenshot.

---

## 19. Optional: incremental load with MERGE

Only after the core pipeline works.

1. **[Python]** `python scripts/load_data.py --incremental` (uploads `data/incremental/orders_incremental.csv` to `@RETAIL_STAGE/incremental/`).
2. **[Snowflake worksheet]** Paste `sql/optional/08_incremental_load.sql` → **Run All**.
3. Expected audit row: rows_in_batch 230, rows_rejected 5 (in-file duplicates), rows_inserted 200, rows_updated 20, target_row_count 10,155.
4. Run the script **again**: COPY reports 0 files processed; rows_inserted 0, rows_updated 0. This proves duplicate prevention.
5. Re-run `sql/07_analytics.sql`; MONTHLY_SALES now has a 2026-01 row (180 completed orders, revenue 803,340.00).

Re-running `05_transformations.sql` later rebuilds ORDERS from RAW and removes the merged rows (full refresh).

---

## 20. Testing

Run these after the matching step. "Expected" values are for the CSV files shipped in this repository; for your own regenerated files, compare with the Part C output of `validate_data.py`.

| # | Test | Where / how | Expected result |
|---|---|---|---|
| T1 | CSV files generated correctly | [Python] `python scripts/generate_data.py` | Exit without error; 4 "Saved" lines |
| T2 | Record counts and schemas | [Python] `python scripts/validate_data.py` | PART A: all `[PASS]`; customers 1,000, products 100, orders 10,000; RESULT "files are ready" |
| T3 | Relationships valid except injected orphans | `validate_data.py` PART B | Orphan customer 5, orphan product 5, nothing else orphaned |
| T4 | Reproducibility | Run `generate_data.py` twice, then `validate_data.py` | Identical counts and revenue each time |
| T5 | Loader works offline | [Python] `python scripts/load_data.py --dry-run` | Prints 3 × (PUT, TRUNCATE, COPY INTO); "no connection was made" |
| T6 | Snowflake connection | [Python] `python scripts/load_data.py` | Line starting `Connected. account=...` with role SYSADMIN and warehouse RETAIL_WH |
| T7 | Data loaded | `load_data.py` summary + script 04 §3.1 | 1000 / 100 / 10000, all `OK` |
| T8 | Re-running the load does not duplicate | Run `load_data.py` a second time, then §3.1 | Still 1000 / 100 / 10000 |
| T9 | Transformations | Script 05 reconciliation | 3 rows, `BALANCED = TRUE`; transformed 1000 / 98 / 9955 |
| T10 | Duplicates identified | Script 05 step 0 query | 15 order_ids with `COPIES = 2`; 15 DUPLICATE_ORDER_ID rejects |
| T11 | Invalid records detected | Script 05 rejection summary; script 06 report | 45 order rejects + 2 product rejects with the reasons in §16; RAW checks match §17 |
| T12 | Clean layer is clean | Script 06 quality gate | `failing_clean_layer_checks = 0` |
| T13 | Cancelled orders excluded from revenue | [Snowflake worksheet] `SELECT SUM(net_revenue) FROM TRANSFORMED.ORDERS WHERE order_status = 'Cancelled';` | `0` |
| T14 | Revenue calculation correct | Script 07 query 4.1 vs `validate_data.py` Part C | 54,748,380.00 in both |
| T15 | Analytics objects agree | Script 07 query 4.14 | `ALL_MATCH = TRUE` |
| T16 | Monthly figures match | `SELECT * FROM ANALYTICS.MONTHLY_SALES ORDER BY month;` vs Part C MONTHLY_SALES | Same 12 rows (e.g. 2025-01: 555 orders, 3,966,175.00) |
| T17 | *(Optional)* MERGE idempotent | Script 08 run twice | 1st: 200 inserted / 20 updated; 2nd: 0 / 0 |
| T18 | Web API tests | [VS Code terminal] `python -m pytest -v` | `18 passed` |
| T19 | Dashboard matches Snowflake | Live mode: Overview KPI "Total revenue" tooltip/sub-text vs script 07 query 4.1 | ₹5,47,48,380.00 in both (Indian digit grouping of 54,748,380.00) |

**Hand-check of one revenue value (T14 by hand)**
```sql
-- [Snowflake worksheet] pick any order and recompute it
SELECT o.order_id, o.quantity, p.price, o.quantity * p.price AS expected, o.net_revenue, o.order_status
FROM TRANSFORMED.ORDERS o JOIN TRANSFORMED.PRODUCTS p ON o.product_id = p.product_id
WHERE o.order_id = 'O000003';
```
Expected: `expected = net_revenue` (or `net_revenue = 0` if the order is Cancelled/Returned).

**Negative tests (prove the safeguards work)**
- Rename `.env` temporarily and run `load_data.py` → `ERROR: Missing environment variables: SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER`.
- Put a wrong password in `.env` → `ERROR: Could not connect to Snowflake: ... Incorrect username or password was specified.`
- Delete `data/orders.csv` and run `validate_data.py` → `[FAIL] orders.csv exists`, exit code 1. Regenerate afterwards.

---

## 21. SQL walkthrough (line by line)

The SQL files are commented line by line. This section explains the most important statements once more in plain words.

### 21.1 COPY INTO (script 04 / load_data.py)
```sql
COPY INTO RAW.ORDERS (order_id, ..., _source_file, _loaded_at)
```
Load into RAW.ORDERS, filling these columns in this order.
```sql
FROM ( SELECT t.$1, t.$2, ..., t.$8, METADATA$FILENAME, CURRENT_TIMESTAMP()
       FROM @RETAIL_DB.RAW.RETAIL_STAGE/orders/ t )
```
Read every file under `orders/` in the stage. `$1..$8` are CSV columns by position. `METADATA$FILENAME` is the file's name (lineage); `CURRENT_TIMESTAMP()` is the load time.
```sql
FILE_FORMAT = (FORMAT_NAME = 'RETAIL_DB.RAW.CSV_FORMAT')
ON_ERROR = 'ABORT_STATEMENT'
FORCE = TRUE;
```
Parse with our CSV rules; stop and load nothing if any row is broken; load even if this file was loaded before (we truncated the table first, so no duplicates).

### 21.2 The validation staging table for orders (script 05, step 3)
```sql
WITH cleaned AS ( SELECT TRIM(order_id) AS order_id, ...
                         INITCAP(TRIM(order_status)) AS order_status,
                         COALESCE(NULLIF(TRIM(payment_method), ''), 'Unknown') AS payment_method ...
                  FROM RAW.ORDERS )
```
CTE 1 — **cleansing**: remove spaces, standardise case, turn blank strings into NULL with `NULLIF`, then replace NULL with a default with `COALESCE`.
```sql
, ranked AS ( SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.order_id
                                            ORDER BY c._loaded_at DESC, c._source_file DESC) AS row_num
              FROM cleaned c )
```
CTE 2 — **deduplication**: within each order_id, number the rows 1, 2, 3… Row 1 is kept; row 2+ is a duplicate.
```sql
SELECT r.*, p.price AS unit_price,
       CASE WHEN r.row_num > 1 THEN 'DUPLICATE_ORDER_ID'
            WHEN r.customer_id IS NULL THEN 'MISSING_CUSTOMER_ID'
            ...
            WHEN c.customer_id IS NULL THEN 'ORPHAN_CUSTOMER_REFERENCE'
            WHEN p.product_id IS NULL THEN 'ORPHAN_PRODUCT_REFERENCE'
            ELSE NULL END AS rejection_reason
FROM ranked r
LEFT JOIN TRANSFORMED.CUSTOMERS c ON r.customer_id = c.customer_id
LEFT JOIN TRANSFORMED.PRODUCTS  p ON r.product_id  = p.product_id;
```
**Validation**: `CASE` checks rules top to bottom and returns the first one that fails. The `LEFT JOIN`s keep every order; if no customer matches, `c.customer_id` is NULL — that is how an orphan is detected (an "anti-join").

### 21.3 Insert valid orders with calculated revenue
```sql
INSERT INTO TRANSFORMED.ORDERS (...)
SELECT s.order_id, ..., p.price AS unit_price,
       DATE_TRUNC('MONTH', s.order_date) AS order_month,
       ROUND(s.quantity * p.price, 2) AS calculated_amount,
       s.order_status IN ('Delivered','Shipped','Processing') AS is_revenue_order,
       CASE WHEN s.order_status IN ('Delivered','Shipped','Processing')
            THEN ROUND(s.quantity * p.price, 2) ELSE 0 END AS net_revenue, ...
FROM TRANSFORMED.STG_ORDERS_VALIDATED s
INNER JOIN TRANSFORMED.PRODUCTS p ON s.product_id = p.product_id
WHERE s.rejection_reason IS NULL;
```
Only rows with no rejection reason are inserted. Revenue is recalculated from quantity × catalogue price, and set to 0 for Cancelled/Returned orders. `INNER JOIN` keeps only matching rows (all valid orders match a product).

### 21.4 Quarantine invalid orders
```sql
INSERT INTO TRANSFORMED.REJECTED_RECORDS (source_table, record_key, rejection_reason, record_content, source_file, load_type)
SELECT 'RAW.ORDERS', order_id, rejection_reason,
       OBJECT_CONSTRUCT_KEEP_NULL('order_id', order_id, ...), _source_file, 'FULL'
FROM TRANSFORMED.STG_ORDERS_VALIDATED
WHERE rejection_reason IS NOT NULL;
```
Every failed row is stored with its reason and the full record as JSON, so nothing disappears silently and rows can be fixed and reprocessed later.

### 21.5 One data quality check (script 06)
```sql
SELECT 'RAW', 'RAW.ORDERS', 'ORPHAN_CUSTOMER_REFERENCE', 'ERROR',
       COUNT(*),                                                  -- records checked
       COUNT_IF(o.customer_id IS NOT NULL AND c.customer_id IS NULL), -- failures
       'Rejected', 'customer_id does not exist in RAW.CUSTOMERS'
FROM RAW.ORDERS o
LEFT JOIN (SELECT DISTINCT TRIM(customer_id) AS customer_id FROM RAW.CUSTOMERS) c
       ON TRIM(o.customer_id) = c.customer_id
```
Each check returns one row. All checks are combined with `UNION ALL` and inserted in one statement, so they share one `run_timestamp`. The outer `CASE` converts counts into PASS / FAIL / WARN.

### 21.6 CUSTOMER_SALES_SUMMARY (script 07)
```sql
WITH customer_orders AS (
    SELECT customer_id,
           COUNT_IF(is_revenue_order) AS total_orders,
           SUM(net_revenue) AS total_spending,
           MAX(CASE WHEN is_revenue_order THEN order_date END) AS last_purchase_date ...
    FROM TRANSFORMED.ORDERS GROUP BY customer_id)
SELECT c.customer_id, c.full_name AS customer_name,
       COALESCE(o.total_orders, 0) AS total_orders,
       COALESCE(o.total_spending, 0) AS total_spending,
       ROUND(o.total_spending / NULLIF(o.total_orders, 0), 2) AS average_order_value,
       o.last_purchase_date,
       CASE WHEN ... >= 200000 THEN 'Platinum' ... END AS customer_segment,
       RANK() OVER (ORDER BY COALESCE(o.total_spending, 0) DESC) AS spending_rank
FROM TRANSFORMED.CUSTOMERS c LEFT JOIN customer_orders o ON c.customer_id = o.customer_id;
```
Aggregate orders per customer in a CTE, then `LEFT JOIN` from all customers so non-buyers appear with 0. `NULLIF(..., 0)` prevents division by zero. `RANK()` ranks customers by spend; equal spend gets the same rank.

### 21.7 PRODUCT_PERFORMANCE and MONTHLY_SALES
- `RANK() OVER (ORDER BY total_revenue DESC)` → overall product rank.
- `RANK() OVER (PARTITION BY category ORDER BY total_revenue DESC)` → rank restarts in each category.
- `SUM(...) OVER ()` → grand total on every row, used for revenue share %.
- MONTHLY_SALES: `GROUP BY order_month` gives one row per month; `LAG(SUM(net_revenue)) OVER (ORDER BY order_month)` fetches the previous month's revenue for month-over-month growth.

### 21.8 MERGE (optional script 08)
```sql
MERGE INTO TRANSFORMED.ORDERS t
USING (valid rows of the new batch) s
ON t.order_id = s.order_id
WHEN MATCHED AND (t.order_status <> s.order_status OR ...) THEN UPDATE SET ...
WHEN NOT MATCHED THEN INSERT (...) VALUES (...);
```
For each incoming order: if the order_id already exists and something changed → update it; if it does not exist → insert it; if it exists unchanged → do nothing.

---

## 22. GitHub upload

1. On github.com click **New repository**, name it `retail-sales-data-engineering`, leave it empty (no README), **Create**.
2. **[Git]** in the VS Code terminal, inside the project folder:
```bash
git init
git status                      # .env must NOT appear in the list
git add .
git commit -m "Retail sales data engineering pipeline: Python, Snowflake, SQL"
git branch -M main
git remote add origin https://github.com/<your-username>/retail-sales-data-engineering.git
git push -u origin main
```
3. GitHub asks you to sign in; use the browser window or a personal access token as the password.
4. Add screenshots to `screenshots/`, replace the placeholders in README §10 with real image links, then:
```bash
git add screenshots README.md
git commit -m "Add pipeline screenshots"
git push
```

**Security check before pushing:** `git status` must not list `.env`, `*.p8` or any key file. If you ever commit a password by mistake, change the password in Snowflake immediately — deleting the file in a later commit does not remove it from history.

---

## 23. Cost control and cleanup

- The warehouse auto-suspends after 60 seconds. To stop it immediately: **[Snowflake worksheet]** `ALTER WAREHOUSE RETAIL_WH SUSPEND;`
- To remove everything after the interview:
```sql
USE ROLE SYSADMIN;
DROP DATABASE IF EXISTS RETAIL_DB;
DROP WAREHOUSE IF EXISTS RETAIL_WH;
```

---

## 24. What needs a live Snowflake account

| Item | Tested locally? |
|---|---|
| `generate_data.py` | Yes — runs fully offline |
| `validate_data.py` | Yes — runs fully offline |
| `load_data.py --dry-run` | Yes — no connection made |
| `load_data.py` (real load and `--incremental`) | No — needs Snowflake |
| `sql/01` … `sql/07`, `sql/optional/08` | No — Snowflake SQL, run in a worksheet |
| Web app in demo mode + `pytest` | Yes — tested, including a headless-browser check of every tab |
| Web app in live mode | No — needs Snowflake |

The expected Snowflake results in this guide come from `validate_data.py`, which applies the same rules as the SQL in Pandas. They are the values your Snowflake run should match; they are not screenshots of a Snowflake run.

---

## 25. Full-stack web dashboard

The `webapp/` folder adds a Flask REST API and a browser dashboard on top of the warehouse. Full details: [WEBAPP_GUIDE.md](WEBAPP_GUIDE.md).

### 25.1 Install (once) — **[VS Code terminal]**
`requirements.txt` already includes Flask and pytest. If you installed it before this step, run `pip install -r requirements.txt` again.

### 25.2 Demo mode (works before Snowflake is set up) — **[Python]**
```bash
# Windows PowerShell
$env:DATA_SOURCE="demo"; python webapp/app.py
# macOS / Linux
DATA_SOURCE=demo python webapp/app.py
```
Expected terminal output:
```
  Data source : DEMO  (DATA_SOURCE=demo)
  Dashboard   : http://127.0.0.1:5000
```
Open the address in your browser. The header badge shows **Demo · local CSV**. Stop the server with **Ctrl+C**.

### 25.3 Live mode (after steps 15–18) — **[Python]**
```bash
python webapp/app.py
```
With a working `.env`, the badge shows **Live · Snowflake** and every number comes from `RETAIL_DB.ANALYTICS` / `TRANSFORMED`. Remove `DATA_SOURCE` from the terminal first (PowerShell: `Remove-Item Env:DATA_SOURCE`; macOS/Linux: `unset DATA_SOURCE`), or set `DATA_SOURCE=auto` in `.env`.

### 25.4 Walk through the dashboard
1. **Overview** — KPI tiles (₹5.5Cr revenue, 8,026 completed orders, ₹6,821 AOV, 11.59% cancellations). Hover a monthly bar for orders, AOV and month-over-month growth; click **Show table** for the numbers.
2. **Customers** — type `pune` in Search (63 customers), choose Segment **Platinum**, click a row to open the detail drawer.
3. **Products** — filter Category **Books**, change Sort.
4. **Data quality** — reconciliation shows 10,000 = 9,955 + 45; the report shows 15 pass / 4 warn / 8 fail with every TRANSFORMED and RECONCILIATION check PASS; filter rejected records by reason and open the JSON.
5. Try the API directly: `http://127.0.0.1:5000/api/kpis`, `/api/customers?search=pune`, `/api/products?sort=bogus` (returns a 400 error message).

### 25.5 Test — **[VS Code terminal]**
```bash
python -m pytest -v
```
Expected: `18 passed`.
