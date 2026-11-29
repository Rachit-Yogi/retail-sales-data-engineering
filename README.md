# Retail Sales Data Engineering Pipeline using Python, Snowflake and SQL

**+ ShopKart Analytics — a full-stack Flask dashboard on top of the warehouse**

An end-to-end, beginner-friendly ETL/ELT project: synthetic retail data is generated with Python, loaded into Snowflake through an internal stage, cleaned and validated with SQL, and turned into analytics tables that answer real business questions. Invalid records are never silently dropped: they are quarantined with a reason, and every run writes a data quality report. A full-stack web app (Flask REST API + HTML/JS dashboard) then serves the results to business users.

![ShopKart Analytics dashboard](screenshots/dashboard_overview.png)

> Everything in the core pipeline runs on a Snowflake free trial. No AWS, Airflow, Databricks or paid tools are required.

---

## 1. Business problem

**ShopKart India** (a fictional e-commerce company) sells electronics, fashion, home, beauty, sports, books, grocery and toys to customers across 25 Indian cities. Its data arrives as three separate CSV exports — customers, products and orders — and the exports are not perfectly clean: some orders are sent twice, some reference customers or products that do not exist, some have negative quantities or unknown statuses, and status text is inconsistently typed.

Management wants trustworthy answers to questions such as:

- How much revenue did we make each month, and is the festive season really busier?
- Who are our most valuable customers, and who registered but never bought?
- Which products and categories drive revenue, and where are cancellations highest?

## 2. Objectives

1. Generate realistic, reproducible synthetic datasets (1,000 customers, 100 products, 10,000 orders for 2025).
2. Ingest CSV files into Snowflake with Python (`PUT` to an internal stage + `COPY INTO`).
3. Keep an untouched copy of the source in a **RAW** layer, with lineage columns.
4. Cleanse, de-duplicate and validate in a **TRANSFORMED** layer; quarantine bad rows in `REJECTED_RECORDS`.
5. Record every quality check in `DATA_QUALITY_REPORT` and reconcile row counts end to end.
6. Publish business-ready objects in an **ANALYTICS** layer and answer business questions with SQL.
7. Serve the results through a **full-stack web app**: a Flask REST API and an interactive dashboard (works with Snowflake, or with the local CSVs in demo mode).
8. *(Optional)* Demonstrate an incremental load with `MERGE` and audit logging.

## 3. Technology stack

| Layer | Technology | Used for |
|---|---|---|
| Data generation | Python 3, Pandas, NumPy, Faker | Synthetic, seeded, relationally consistent CSVs |
| Ingestion | snowflake-connector-python, python-dotenv | `PUT` + `COPY INTO`, credentials from `.env` |
| Warehouse | Snowflake (free trial) | Storage, compute (XSMALL warehouse), internal stage |
| Transformation | Snowflake SQL | CTEs, joins, window functions, CASE, MERGE |
| Backend | Flask (Python) | Read-only REST API, input validation, JSON |
| Frontend | HTML, CSS, vanilla JavaScript, SVG charts | Dashboard: KPIs, charts, drill-down tables, dark mode, mobile |
| Testing | pytest | 18 API tests (demo mode) |
| Version control | Git, GitHub | Source control and portfolio |
| Optional | SnowSQL / Snowflake CLI | Command-line `PUT` (not required) |

## 4. Architecture

```mermaid
flowchart LR
    subgraph LOCAL["Local machine (VS Code)"]
        G["generate_data.py<br/>Faker + NumPy, seed 42"] --> CSV[("data/*.csv<br/>customers, products, orders")]
        CSV --> V["validate_data.py<br/>schema + quality profile<br/>+ expected results"]
        CSV --> L["load_data.py<br/>Pandas checks, PUT, COPY INTO"]
    end

    subgraph SF["Snowflake: RETAIL_DB (warehouse RETAIL_WH)"]
        ST[["@RAW.RETAIL_STAGE<br/>internal stage + CSV_FORMAT"]]
        subgraph RAW["RAW schema"]
            R1["CUSTOMERS"]; R2["PRODUCTS"]; R3["ORDERS"]
        end
        subgraph TR["TRANSFORMED schema"]
            T1["CUSTOMERS (dim)"]; T2["PRODUCTS (dim)"]; T3["ORDERS (fact)"]
            REJ["REJECTED_RECORDS"]; DQ["DATA_QUALITY_REPORT"]
        end
        subgraph AN["ANALYTICS schema"]
            A1["CUSTOMER_SALES_SUMMARY"]; A2["PRODUCT_PERFORMANCE"]; A3["MONTHLY_SALES (view)"]
        end
    end

    L -- "PUT (gzip)" --> ST
    ST -- "COPY INTO" --> RAW
    RAW -- "05: cleanse, ROW_NUMBER dedupe,<br/>validate" --> TR
    RAW -. "invalid rows + reason" .-> REJ
    TR -- "06: quality checks" --> DQ
    TR -- "07: aggregate, rank" --> AN

    subgraph WEB["Full-stack web app (webapp/)"]
        API["Flask REST API<br/>/api/kpis, /api/customers, ..."] --> UI["Dashboard<br/>HTML/CSS/JS + SVG charts"]
    end
    AN -- "SELECT (live mode)" --> API
    TR -- "SELECT (live mode)" --> API
    CSV -. "demo mode: same rules in Pandas" .-> API
```

**Flow in one sentence:** CSV files → internal stage → RAW (as-is) → TRANSFORMED (clean star schema + rejects + quality report) → ANALYTICS (business tables) → Flask API → browser dashboard.

## 5. Dataset details

| File | Rows | Columns | Notes |
|---|---:|---|---|
| `data/customers.csv` | 1,000 | customer_id, first_name, last_name, email, city, state, registration_date | 25 Indian cities; registered 2022–2024 |
| `data/products.csv` | 100 | product_id, product_name, category, brand, price, stock_quantity | 8 categories, prices in INR |
| `data/orders.csv` | 10,000 | order_id, customer_id, product_id, quantity, order_date, order_status, payment_method, total_amount | Jan–Dec 2025, festive-season peak |
| `data/incremental/orders_incremental.csv` | 230 | same as orders | *Optional* January 2026 batch for the MERGE demo |

**Intentional data quality issues** (so the quality layer has something real to catch):

| Issue | Rows | How it is handled |
|---|---:|---|
| Duplicate order rows | 15 | First copy kept, extra copies → `REJECTED_RECORDS` |
| Missing customer_id / product_id | 5 / 5 | Rejected |
| Negative quantity | 5 | Rejected |
| Unknown order status (`Unknown`, `On Hold`, `Lost`, …) | 5 | Rejected |
| Orphan customer (C9001–C9005) / orphan product (P9001–P9005) | 5 / 5 | Rejected |
| Invalid product price (P0099 = -499, P0100 = 0) | 2 | Rejected |
| Messy status text (`" delivered"`, `"SHIPPED"`) | 30 | Cleansed with `INITCAP(TRIM())` |
| Blank payment method | 25 | Cleansed to `Unknown` |
| Messy city text (`"  pune "`) | 12 | Cleansed |
| Missing email | 8 | Kept, flagged `has_valid_email = FALSE` |

A full data dictionary (every column, type and purpose) is in [documentation/PROJECT_GUIDE.md](documentation/PROJECT_GUIDE.md#3-data-dictionary).

## 6. Project features

- **Reproducible data**: one seed (`42`) drives every number, date and relationship.
- **Pre-load validation in Python**: schema, row counts and a full quality profile before anything touches Snowflake.
- **Idempotent full load**: `TRUNCATE` + `COPY INTO ... FORCE = TRUE`, so re-running never duplicates rows; row counts are verified against the CSVs.
- **Lineage columns**: every RAW row records its source file and load time.
- **Validate → split pattern**: each row gets a `rejection_reason` from a single `CASE`; valid rows go to the clean layer, invalid rows to quarantine with the full record as JSON (`VARIANT`).
- **Simple star schema**: `ORDERS` fact with `CUSTOMERS` and `PRODUCTS` dimensions, declared keys and enforced `NOT NULL`s.
- **Data quality report** with 27 checks across RAW, TRANSFORMED and reconciliation layers, kept as history.
- **Business analytics**: customer segmentation, product and category rankings, month-over-month growth, cancellation analysis, re-engagement list.
- **Reconciliation tests** proving raw = clean + rejected and that all analytics objects agree on revenue.
- **Full-stack dashboard**: Flask REST API (14 endpoints, parameterised SQL, input validation, 60 s cache) and a dependency-free HTML/JS frontend with KPI tiles, charts with tooltips and table views, customer search and drill-down, product rankings and the live data quality report. Light/dark mode, keyboard accessible, works on phones. See [documentation/WEBAPP_GUIDE.md](documentation/WEBAPP_GUIDE.md).
- **Demo mode**: the app runs without Snowflake by applying the same business rules to the CSVs in Pandas — ideal for an interview laptop with no internet.
- *(Optional)* **Incremental MERGE** with three layers of duplicate prevention and an audit log.

## 7. Folder structure

```
retail-sales-data-engineering/
├── data/
│   ├── customers.csv
│   ├── products.csv
│   ├── orders.csv
│   └── incremental/orders_incremental.csv      (optional demo)
├── scripts/
│   ├── generate_data.py      step 1 - create the CSV files
│   ├── validate_data.py      step 2 - local checks + expected Snowflake results
│   └── load_data.py          step 3 - PUT + COPY INTO RAW tables
├── sql/
│   ├── 01_database_setup.sql     warehouse, database, schemas
│   ├── 02_table_creation.sql     RAW, TRANSFORMED and quality tables
│   ├── 03_stage_setup.sql        file format + internal stage
│   ├── 04_data_loading.sql       COPY INTO (manual path) + load verification
│   ├── 05_transformations.sql    cleanse, dedupe, validate, reject
│   ├── 06_data_quality.sql       DATA_QUALITY_REPORT
│   ├── 07_analytics.sql          analytics objects + business insights
│   └── optional/08_incremental_load.sql   MERGE + audit log (optional)
├── documentation/
│   ├── PROJECT_GUIDE.md          step-by-step build + test handbook
│   ├── CONCEPTS_EXPLAINED.md     every concept explained simply
│   ├── INTERVIEW_PREPARATION.md  40+ questions, pitches
│   ├── TROUBLESHOOTING.md        common errors and fixes
│   └── WEBAPP_GUIDE.md           full-stack app: architecture, API, run, interview Qs
├── webapp/                       full-stack dashboard
│   ├── app.py                    Flask app + REST API routes
│   ├── datasource.py             Snowflake (live) and CSV (demo) data sources
│   ├── local_pipeline.py         SQL rules re-implemented in Pandas for demo mode
│   ├── templates/index.html      dashboard page
│   └── static/                   css/styles.css, js/app.js, js/charts.js
├── tests/
│   └── test_webapp.py            18 pytest API tests
├── screenshots/                  dashboard screenshots (+ add your Snowflake ones)
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## 8. Setup instructions (quick version)

Full step-by-step instructions, including Snowflake trial sign-up, are in [documentation/PROJECT_GUIDE.md](documentation/PROJECT_GUIDE.md).

```bash
# VS Code terminal, inside the project folder
python -m venv venv
venv\Scripts\activate             # Windows   (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt

python scripts/generate_data.py   # creates data/*.csv
python scripts/validate_data.py   # local checks + expected results
```

```sql
-- Snowsight worksheet, Run All, in this order
sql/01_database_setup.sql
sql/02_table_creation.sql
sql/03_stage_setup.sql
```

```bash
# VS Code terminal: copy .env.example to .env, fill in your account, then:
python scripts/load_data.py
```

```sql
-- Snowsight worksheet, Run All, in this order
sql/04_data_loading.sql   -- run only SECTION 3 (verify) if you used load_data.py
sql/05_transformations.sql
sql/06_data_quality.sql
sql/07_analytics.sql
```

```bash
# VS Code terminal: start the dashboard -> http://127.0.0.1:5000
python webapp/app.py                 # live mode if .env works, otherwise demo mode
python -m pytest -v                  # 18 tests

# No Snowflake yet? Demo mode works straight after generating the data:
#   Windows PowerShell:  $env:DATA_SOURCE="demo"; python webapp/app.py
#   macOS / Linux:       DATA_SOURCE=demo python webapp/app.py
```

## 9. Sample analytical outputs

These values were computed locally by `scripts/validate_data.py` from the CSV files in this repository, using the same rules as the SQL. After you run the pipeline, Snowflake should return the same numbers — that comparison is one of the project's tests.

**Pipeline counts**

| Entity | RAW rows | TRANSFORMED rows | Rejected |
|---|---:|---:|---:|
| Customers | 1,000 | 1,000 | 0 |
| Products | 100 | 98 | 2 |
| Orders | 10,000 | 9,955 | 45 |

**Headline KPIs (completed orders = Delivered, Shipped, Processing)**

| Metric | Value |
|---|---:|
| Completed orders | 8,026 |
| Total revenue | ₹54,748,380.00 |
| Average order value | ₹6,821.38 |
| Cancelled orders excluded | 1,154 (₹7,111,805.00) |

**MONTHLY_SALES (excerpt)**

| Month | Orders | Revenue (₹) | AOV (₹) |
|---|---:|---:|---:|
| 2025-01 | 555 | 3,966,175.00 | 7,146.26 |
| 2025-09 | 725 | 5,120,193.00 | 7,062.34 |
| 2025-10 | 815 | 5,639,279.00 | 6,919.36 |
| 2025-11 | 859 | 6,176,490.00 | 7,190.33 |
| 2025-12 | 832 | 5,077,931.00 | 6,103.28 |

**PRODUCT_PERFORMANCE (top 3)**

| Rank | Product | Category | Units | Revenue (₹) |
|---:|---|---|---:|---:|
| 1 | Dell Laptop Air | Electronics | 218 | 12,164,182.00 |
| 2 | Samsung Smartphone Ultra | Electronics | 182 | 7,807,618.00 |
| 3 | Samsung Smartphone Prime | Electronics | 125 | 5,299,875.00 |

**Insights the data supports**

- November is the strongest month (859 orders, ₹6.18M) — the Diwali/festive peak.
- Electronics produces ~75% of revenue (₹41.2M of ₹54.7M) from 18 of 98 products.
- 66 "Platinum" customers (≥ ₹2 lakh spend) generate ~36% of revenue.
- 84 registered customers never placed an order — a ready-made re-engagement list.
- UPI is the most popular payment method (3,193 of 8,026 completed orders).

> Customer names in the shipped CSVs were generated with Faker (`en_IN`). Without Faker the script falls back to a built-in name list, so names and emails change; every number above stays the same because they come from a separate seeded generator.

## 10. Screenshots

**Web dashboard** (captured in demo mode from the shipped CSVs):

| Customer drill-down | Data quality |
|---|---|
| ![Customer detail](screenshots/dashboard_customer_detail.png) | ![Data quality](screenshots/dashboard_data_quality.png) |
| **Dark mode** | **Mobile** |
| ![Dark mode](screenshots/dashboard_dark_mode.png) | ![Mobile](screenshots/dashboard_mobile.png) |

**Snowflake** — add screenshots from your own run to `screenshots/` (see `screenshots/README.md` for the list):

| | |
|---|---|
| Schemas in Snowsight | `![schemas](screenshots/01_schemas.png)` |
| load_data.py output | `![load](screenshots/02_load_data_output.png)` |
| Reconciliation | `![recon](screenshots/03_reconciliation.png)` |
| Data quality report | `![dq](screenshots/04_data_quality_report.png)` |
| Monthly sales chart | `![monthly](screenshots/05_monthly_sales.png)` |
| Top products | `![products](screenshots/06_top_products.png)` |

## 11. Future enhancements

- Orchestrate the steps with Airflow, Snowflake Tasks or GitHub Actions instead of running them by hand.
- Load from cloud storage (S3/Azure Blob) with an external stage and Snowpipe for continuous ingestion.
- Move SQL models to dbt for testing, documentation and lineage graphs.
- Slowly Changing Dimension (SCD Type 2) for customer address history.
- A date dimension; user login (SSO) and deployment of the dashboard with Gunicorn + Docker.
- Unit tests with pytest for the Python scripts and CI on every push.
- Role-based access control with a dedicated least-privilege role (template in `01_database_setup.sql`).

None of these are implemented; they are listed as natural next steps.

## 12. What can and cannot be tested without Snowflake

| Step | Runs locally? |
|---|---|
| `generate_data.py`, `validate_data.py`, `load_data.py --dry-run` | Yes |
| Web app in demo mode, `pytest` (18 tests) | Yes |
| `load_data.py` (real load), all `sql/*.sql` scripts, web app in live mode | Needs a Snowflake account |
