# INTERVIEW PREPARATION — Retail Sales Data Engineering Pipeline

Use this file the night before and the morning of the interview. Learn the pitches by heart, then practise answering each question aloud in your own words.

---

## 30-second elevator pitch

> "I built an end-to-end retail sales data pipeline using Python, Snowflake and SQL. Python generates realistic synthetic data — 1,000 customers, 100 products and 10,000 orders — and loads it into Snowflake through an internal stage with COPY INTO. In Snowflake I organised the data into RAW, TRANSFORMED and ANALYTICS layers. The SQL cleans and de-duplicates the data, rejects invalid records into a quarantine table instead of deleting them, writes a data quality report, and builds analytics tables like monthly sales and product rankings. It found and isolated all 45 bad orders I'd planted, and every revenue figure reconciles back to the source. On top of the warehouse I built a full-stack dashboard — a Flask REST API and an HTML/JavaScript frontend — so business users can explore revenue, customers, products and data quality."

## 2-minute project explanation

> **Problem.** "I imagined an Indian e-commerce company, ShopKart, whose customer, product and order data arrives as separate CSV exports — and the exports are messy: some orders are sent twice, some reference customers or products that don't exist, some have negative quantities or unknown statuses. Management needs reliable revenue and customer reports."
>
> **Data.** "I wrote a Python script with Faker and NumPy that generates the three datasets with a fixed seed, so the data is identical every run. It keeps the relationships valid — every order points to a real customer and product — and then injects a known set of problems: 15 duplicate orders, 30 invalid orders of six types, 2 invalid prices, plus fixable issues like messy status text and blank payment methods. Because I know exactly what I planted, I can test whether the pipeline catches it."
>
> **Ingestion.** "A second script validates the files locally. Then `load_data.py` reads each CSV with Pandas, connects to Snowflake with the Python connector using credentials from a `.env` file, uploads the files to an internal stage with PUT, truncates the RAW table and runs COPY INTO, adding the source file name and load time for lineage. It finishes by comparing the Snowflake row count with the CSV row count."
>
> **Transformation and quality.** "RAW keeps the data exactly as received. In the TRANSFORMED layer I use CTEs: first cleanse — trim, standardise case, default blank payments to 'Unknown' — then number duplicates with ROW_NUMBER, then a CASE expression assigns each row a rejection reason. Valid rows go into a star schema — an orders fact table with customer and product dimensions — and invalid rows go to a REJECTED_RECORDS table with the reason and the full row as JSON. A data quality script runs 27 checks across raw, clean and reconciliation layers into a DATA_QUALITY_REPORT table. The key result is that 10,000 raw orders equal 9,955 clean plus 45 rejected — nothing is lost."
>
> **Analytics.** "Finally I build CUSTOMER_SALES_SUMMARY, PRODUCT_PERFORMANCE with RANK window functions, and a MONTHLY_SALES view with month-over-month growth, excluding cancelled and returned orders from revenue. That showed, for example, that November is the peak month and Electronics drives about three-quarters of revenue. I also built an optional incremental load with MERGE and an audit log, and verified every number against an independent Pandas calculation."
>
> **Full stack.** "To make it usable, I added a Flask REST API with 14 read-only endpoints that query the ANALYTICS layer with parameterised SQL, and a dashboard in plain HTML, CSS and JavaScript with KPI tiles, charts, customer search with drill-down, and the live data quality report. The API sits behind a data-source interface, so it can read Snowflake or — in demo mode — the local CSVs with the same rules, which also let me write 18 automated tests that run without a Snowflake account."

**Likely follow-ups after the pitch:** *Why Snowflake? Why keep RAW? How do you handle duplicates? What happens if the job runs twice? How would you productionise it?* — all answered below.

---

## A. Python (8 questions)

### A1. What are Pandas and NumPy, and why did you use both?
**Answer.** NumPy provides fast arrays and maths, including a good random-number generator. Pandas builds on NumPy and adds DataFrames — tables with named columns — plus easy CSV reading/writing, filtering and grouping.
**Example.** `rng = np.random.default_rng(42); rng.integers(1, 6, size=5)` gives five quantities; `pd.DataFrame(rows).to_csv("orders.csv", index=False)` saves a table.
**Project link.** NumPy generates every ID, date, price and quantity from one seeded generator; Pandas assembles the DataFrames, writes the CSVs, and in `validate_data.py` recomputes the expected Snowflake results.

### A2. Why did you set a random seed?
**Answer.** A seed makes "random" numbers repeatable. Same seed, same sequence, every run and every machine.
**Example.** `np.random.default_rng(42).integers(100)` returns the same number every time.
**Project link.** With `SEED = 42`, I know the exact expected outputs — 15 duplicates, 9,955 clean orders, ₹54,748,380.00 revenue — so tests are deterministic. Names come from Faker with a separate seed, so switching the name source doesn't change any number.

### A3. How do you handle errors in Python? Give an example from your code.
**Answer.** With `try / except / finally`. Catch specific exceptions, show a clear message, and clean up resources in `finally`. Return a non-zero exit code so a scheduler knows the step failed.
**Example.**
```python
try:
    conn = snowflake.connector.connect(**params)
except snowflake.connector.errors.DatabaseError as exc:
    raise LoadError(f"Could not connect to Snowflake: {exc}")
finally:
    if conn: conn.close()
```
**Project link.** `load_data.py` converts connection failures, missing environment variables, missing files and SQL errors into a single `LoadError` with a helpful message, and always closes the connection.

### A4. How do you keep credentials out of your code?
**Answer.** Store them in environment variables, often loaded from a `.env` file that is excluded from Git. Commit only a template.
**Example.** `password = os.environ["SNOWFLAKE_PASSWORD"]` after `load_dotenv()`.
**Project link.** `.env.example` has placeholders, `.env` is in `.gitignore`, and the script checks required variables before connecting. It also supports key-pair authentication so no password is needed at all.

### A5. What is a virtual environment and why use one?
**Answer.** An isolated folder with its own Python packages, so projects with different library versions don't conflict.
**Example.** `python -m venv venv`, activate it, `pip install -r requirements.txt`.
**Project link.** `requirements.txt` lists pandas, numpy, Faker, snowflake-connector-python and python-dotenv; anyone can recreate my environment in two commands.

### A6. How do you read a CSV so that empty values become proper missing values?
**Answer.** `pd.read_csv` turns empty fields into `NaN` by default; you can control this with `na_values` and `keep_default_na`, and use `dtype=str` to stop Pandas changing IDs like `0012` into numbers.
**Example.** `pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])`
**Project link.** That exact call mirrors Snowflake's `NULL_IF = ('')`, so Python and Snowflake treat blanks identically and their counts match.

### A7. How do you find duplicates in a DataFrame?
**Answer.** `df.duplicated(subset=[...])` flags repeats; `df.drop_duplicates()` removes them; `df["id"].value_counts()` shows how often each key appears; `groupby().cumcount()` numbers copies like SQL's ROW_NUMBER.
**Example.** `len(df) - df["order_id"].nunique()` → 15.
**Project link.** `validate_data.py` uses this to report 15 duplicate copies before load, and `groupby("order_id").cumcount()` to replicate the SQL ROW_NUMBER logic exactly.

### A8. What does `if __name__ == "__main__":` do?
**Answer.** Code under it runs only when the file is executed directly, not when it is imported. It keeps functions reusable and testable.
**Example.** `python scripts/load_data.py` runs `main()`; `import load_data` in a test does not start a load.
**Project link.** All three scripts use `main()` returning an exit code with `sys.exit(main())`, so they can be chained (`&&`) or scheduled.

---

## B. SQL (12 questions)

### B1. Explain INNER JOIN vs LEFT JOIN.
**Answer.** INNER JOIN returns only matching rows from both tables. LEFT JOIN returns every row of the left table and NULLs where the right has no match.
**Example.** 1,000 customers LEFT JOIN orders → all 1,000 customers appear; INNER JOIN → only the 916 who ordered.
**Project link.** INNER JOIN products to get each order's unit price; LEFT JOIN customers/products to detect orphans; LEFT JOIN from customers in CUSTOMER_SALES_SUMMARY so the 84 non-buyers appear with zero.

### B2. How do you find duplicate records?
**Answer.** `GROUP BY` the key with `HAVING COUNT(*) > 1`, or `ROW_NUMBER() OVER (PARTITION BY key ...)` and look for `> 1`.
**Example.**
```sql
SELECT order_id, COUNT(*) FROM RAW.ORDERS GROUP BY order_id HAVING COUNT(*) > 1;
```
**Project link.** Returns 15 order_ids; the extra copies are rejected with reason `DUPLICATE_ORDER_ID`.

### B3. How do you remove duplicates but keep one row?
**Answer.** Number rows per key with ROW_NUMBER and keep `= 1`.
**Example.**
```sql
SELECT * FROM (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY _loaded_at DESC) rn FROM RAW.ORDERS
) WHERE rn = 1;
```
**Project link.** Exactly the approach in `05_transformations.sql`; the `rn > 1` rows are kept in REJECTED_RECORDS, not deleted.

### B4. ROW_NUMBER vs RANK vs DENSE_RANK?
**Answer.** For 100, 90, 90, 80: ROW_NUMBER 1, 2, 3, 4; RANK 1, 2, 2, 4; DENSE_RANK 1, 2, 2, 3.
**Example.** Use ROW_NUMBER to pick one row; RANK/DENSE_RANK for leaderboards.
**Project link.** ROW_NUMBER for deduplication; RANK for `product_rank`, `category_rank` and `spending_rank`.

### B5. WHERE vs HAVING?
**Answer.** WHERE filters rows before grouping; HAVING filters groups after aggregation and can use aggregates.
**Example.** `WHERE is_revenue_order GROUP BY category HAVING SUM(net_revenue) > 1000000`.
**Project link.** Query 4.6 in `07_analytics.sql` lists the four categories above ₹10 lakh.

### B6. What is a CTE and when do you use it?
**Answer.** A named temporary result defined with `WITH`, used to split complex queries into readable steps.
**Example.** `WITH cleaned AS (...), ranked AS (...) SELECT ... FROM ranked;`
**Project link.** Every validation query is cleaned → ranked → validated using CTEs.

### B7. What are window functions? Give one beyond ranking.
**Answer.** Functions that compute across related rows while keeping each row, using `OVER (PARTITION BY ... ORDER BY ...)`. Examples: LAG/LEAD, running SUM, moving AVG.
**Example.** `LAG(revenue) OVER (ORDER BY month)` gives the previous month's revenue.
**Project link.** MONTHLY_SALES uses LAG for month-over-month growth; PRODUCT_PERFORMANCE uses `SUM() OVER ()` for revenue share %.

### B8. How does NULL behave in comparisons? How do you handle it?
**Answer.** Any comparison with NULL returns NULL (unknown), so rows silently fall out of filters. Use IS NULL, COALESCE, NULLIF.
**Example.** `NULL NOT IN ('A','B')` is NULL, not TRUE.
**Project link.** Status validation adds `OR order_status IS NULL`; `COALESCE(payment_method,'Unknown')`; `NULLIF(total_orders, 0)` avoids divide-by-zero.

### B9. Write a query for the top 3 products in each category.
**Answer.**
```sql
SELECT category, product_name, total_revenue,
       RANK() OVER (PARTITION BY category ORDER BY total_revenue DESC) AS rnk
FROM ANALYTICS.PRODUCT_PERFORMANCE
QUALIFY rnk <= 3;
```
**Example.** Without QUALIFY: wrap in a subquery and use `WHERE rnk <= 3`.
**Project link.** Query 4.5 in `07_analytics.sql`.

### B10. COUNT(*) vs COUNT(column) vs COUNT(DISTINCT column)?
**Answer.** All rows; non-NULL values; unique non-NULL values.
**Example.** RAW.ORDERS: `COUNT(*) = 10000`, `COUNT(customer_id) = 9995`, `COUNT(DISTINCT order_id) = 9985`.
**Project link.** `COUNT(*) - COUNT(DISTINCT order_id)` is my duplicate check.

### B11. How would you calculate revenue excluding cancelled orders?
**Answer.** Filter with WHERE, or use a CASE inside SUM so you can compute several metrics in one pass.
**Example.**
```sql
SELECT SUM(CASE WHEN order_status IN ('Delivered','Shipped','Processing')
                THEN quantity * unit_price ELSE 0 END) AS revenue
FROM TRANSFORMED.ORDERS;
```
**Project link.** I store `is_revenue_order` and `net_revenue` (0 for Cancelled/Returned) in the fact table, and a quality check confirms no cancelled order has revenue.

### B12. Table vs view — when do you use each?
**Answer.** A table stores data (fast reads, must be refreshed). A view stores a query (always current, computed on read). Materialized views store results and refresh automatically (Enterprise edition feature in Snowflake).
**Example.** `CREATE VIEW monthly_sales AS SELECT ...`.
**Project link.** CUSTOMER_SALES_SUMMARY and PRODUCT_PERFORMANCE are tables (rebuilt by script 07); MONTHLY_SALES is a view, so it automatically includes rows added by the optional MERGE.

---

## C. ETL and Data Engineering (8 questions)

### C1. ETL vs ELT?
**Answer.** ETL transforms before loading (on a separate engine); ELT loads raw data first and transforms inside the warehouse.
**Example.** Informatica → Oracle (ETL) vs COPY into Snowflake + SQL models (ELT).
**Project link.** Mine is ELT in practice: COPY INTO RAW, then SQL transformations in Snowflake. Python does extraction and a pre-load validation.

### C2. Why have RAW, TRANSFORMED and ANALYTICS layers?
**Answer.** Separation of concerns: RAW preserves the source, TRANSFORMED holds trusted clean data, ANALYTICS holds business-shaped data. Each layer can be rebuilt from the one before.
**Example.** Often called bronze/silver/gold.
**Project link.** If a rule in script 05 is wrong, I fix it and re-run from RAW without reloading files.

### C3. What is data quality and how did you measure it?
**Answer.** Fitness for use: completeness, uniqueness, validity, referential integrity, consistency. Measure with rule-based checks and track results over time.
**Example.** % of orders with a valid customer.
**Project link.** 27 checks into DATA_QUALITY_REPORT with records checked, failures, %, PASS/FAIL/WARN and action taken. The gate: every TRANSFORMED and RECONCILIATION check must PASS.

### C4. Validation vs cleansing vs rejection?
**Answer.** Validation checks a rule; cleansing fixes a value when the right value is certain; rejection isolates rows that can't be trusted.
**Example.** `' delivered'` → cleanse to `'Delivered'`; quantity −2 → reject.
**Project link.** 30 statuses and 25 payment methods cleansed; 45 orders and 2 products rejected; 8 missing emails kept as warnings.

### C5. What is idempotency and why does it matter?
**Answer.** Running a job more than once gives the same result as running it once. Jobs get retried; non-idempotent jobs create duplicates.
**Example.** `INSERT` twice duplicates; `TRUNCATE + INSERT` or `MERGE` does not.
**Project link.** Full load = TRUNCATE + COPY; transformations = TRUNCATE + INSERT; incremental = MERGE. I tested running the load twice: still 10,000 rows.

### C6. Full load vs incremental load?
**Answer.** Full replaces everything (simple, slower); incremental applies only new/changed rows (fast, needs keys and change detection).
**Example.** Small reference tables → full; large transaction tables → incremental.
**Project link.** Core pipeline is full load; optional script 08 MERGEs a January batch: 200 inserted, 20 updated, re-run 0/0.

### C7. What is data lineage? How did you implement it?
**Answer.** Tracking where data came from and how it changed.
**Example.** A report value traced back to the source file.
**Project link.** `_source_file` (METADATA$FILENAME) and `_loaded_at` on every RAW row, carried into TRANSFORMED with `_transformed_at`; rejected rows keep their source file.

### C8. How would you productionise this pipeline?
**Answer.** Schedule and orchestrate (Airflow or Snowflake Tasks), land files in cloud storage with Snowpipe, add alerts on failed quality gates, CI tests, a dedicated least-privilege role, and monitoring of row counts and costs.
**Example.** An Airflow DAG: wait for file → load → transform → quality gate → analytics → notify.
**Project link.** Each step already returns clear exit codes and the quality gate query returns a single number, which makes orchestration straightforward.

---

## D. Snowflake (8 questions)

### D1. Explain Snowflake's architecture.
**Answer.** Three layers: storage (compressed columnar micro-partitions in cloud object storage), compute (independent virtual warehouses), and cloud services (security, metadata, optimisation).
**Example.** Two teams use separate warehouses on the same data without slowing each other.
**Project link.** RETAIL_DB is storage; RETAIL_WH (XSMALL) is compute; cloud services track loaded files and handle my Python login.

### D2. What is a virtual warehouse and how is it billed?
**Answer.** A compute cluster that runs queries. Billed in credits per second while running (60-second minimum per start), by size.
**Example.** X-Small = 1 credit/hour.
**Project link.** `AUTO_SUSPEND = 60`, `AUTO_RESUME = TRUE`, `INITIALLY_SUSPENDED = TRUE` keep the trial cost very low.

### D3. What is a stage? Internal vs external?
**Answer.** A location for files to load/unload. Internal = Snowflake-managed storage; external = your S3/Azure/GCS bucket.
**Example.** `@~` user stage, `@%ORDERS` table stage, `@RETAIL_STAGE` named stage.
**Project link.** Named internal stage `@RETAIL_DB.RAW.RETAIL_STAGE` with one folder per dataset; no cloud account needed.

### D4. How does COPY INTO avoid loading the same file twice?
**Answer.** Snowflake keeps load metadata per table for 64 days and skips files already loaded (same name and content). `FORCE = TRUE` overrides this.
**Example.** Re-running COPY returns "0 files processed".
**Project link.** Full load uses TRUNCATE + `FORCE = TRUE` on purpose; the incremental script omits FORCE to demonstrate the skip.

### D5. Does Snowflake enforce primary and foreign keys?
**Answer.** No — only NOT NULL is enforced. PK/UNIQUE/FK are informational.
**Example.** You can insert two rows with the same declared PK.
**Project link.** I declare keys in TRANSFORMED for documentation and enforce uniqueness and integrity with ROW_NUMBER, LEFT JOIN orphan checks and the quality report.

### D6. What are Time Travel and Fail-safe?
**Answer.** Time Travel lets you query or restore data as it was in the past (default 1 day, up to 90 on Enterprise). Fail-safe is a further 7-day recovery period handled by Snowflake support. Transient tables have no Fail-safe.
**Example.** `SELECT * FROM RAW.ORDERS AT (OFFSET => -60*5);` — the table 5 minutes ago. `UNDROP TABLE` restores a dropped table.
**Project link.** My STG tables are TRANSIENT because they are rebuilt every run; if I accidentally truncated TRANSFORMED.ORDERS, Time Travel could recover it.

### D7. How does Snowflake handle semi-structured data?
**Answer.** With VARIANT, OBJECT and ARRAY types; query fields with `:` notation and cast with `::`.
**Example.** `record_content:order_status::STRING`.
**Project link.** REJECTED_RECORDS stores each bad row as JSON built with `OBJECT_CONSTRUCT_KEEP_NULL`, so the full record is kept even when the reason concerns one column.

### D8. What is QUALIFY?
**Answer.** A Snowflake clause that filters on window-function results, the way HAVING filters on aggregates — avoiding a subquery.
**Example.** `... QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY _loaded_at DESC) = 1`.
**Project link.** Used for "top 3 products per category" in `07_analytics.sql`.

---

## E. Project-specific scenarios (4 questions)

### E1. The source starts sending the same file twice. What happens?
**Answer.** With the full load, the RAW table is truncated before each COPY, so a re-sent file simply replaces the snapshot — no duplicates. If the duplicates are *inside* a file, ROW_NUMBER isolates the extra copies into REJECTED_RECORDS and the DUPLICATE_ORDER_ID check reports how many. In the incremental design, COPY load metadata skips the repeated file and MERGE on `order_id` can't insert an order twice.
**Example.** Running `load_data.py` twice still gives 10,000 RAW rows.
**Project link.** Tests T8 and T17 in PROJECT_GUIDE.md.

### E2. A manager says revenue in your report is too high. How do you investigate?
**Answer.** First reconcile: compare `SUM(net_revenue)` in the fact table with each analytics object (query 4.14). Then check the business rule — are Cancelled/Returned excluded (`REVENUE_ON_CANCELLED_OR_RETURNED` check)? Check duplicates in TRANSFORMED (must be 0). Then compare with an independent calculation — I use `validate_data.py`, which recomputes revenue in Pandas. Finally use lineage columns to trace suspicious orders to their source file.
**Example.** If 4.14 shows `ALL_MATCH = FALSE`, the bug is in an analytics query, not the data.
**Project link.** My expected revenue is ₹54,748,380.00 from both Snowflake and Pandas.

### E3. Orders arrive for a product that isn't in the products file yet. What does your pipeline do, and what would you change in production?
**Answer.** Today the order is rejected as `ORPHAN_PRODUCT_REFERENCE` and kept in REJECTED_RECORDS with the full record, so nothing is lost. In production, late-arriving dimensions are common, so I'd reprocess rejected orphans on the next run once the product arrives, or insert a placeholder "Unknown product" dimension row so the order's revenue is counted and later corrected.
**Example.** P9001–P9005 in my data are deliberate orphans.
**Project link.** The `record_content` VARIANT column makes reprocessing possible.

### E4. Data grows from 10,000 to 100 million orders a day. What changes?
**Answer.** Switch to incremental loads (MERGE or Streams + Tasks), land files in cloud storage with Snowpipe for continuous loading, split large files into ~100–250 MB compressed chunks so COPY loads in parallel, size the warehouse up (or use multi-cluster for concurrency), consider clustering keys on `order_date` for very large tables, and orchestrate with Airflow or Tasks with monitoring and alerts.
**Example.** Daily incremental MERGE instead of nightly TRUNCATE + reload.
**Project link.** The optional script 08 already demonstrates the MERGE pattern and audit log that would become the default.

---

## F. Full-stack web app (quick answers)

Detailed answers with examples are in **WEBAPP_GUIDE.md §7**. The short versions:

| Question | Short answer |
|---|---|
| Why Flask? | Small, explicit framework; a read-only JSON API + one page doesn't need Django's ORM/admin. |
| How do you stop SQL injection? | Bound parameters for every user value; sort column from a whitelist; invalid input → HTTP 400. |
| How does the frontend get data? | `fetch('/api/...')` returns JSON; `app.js` builds tables with `textContent` (XSS-safe) and SVG charts. |
| Why a demo mode? | The API depends on an interface, not on Snowflake; demo mode applies the same rules to the CSVs, so the app and its tests run anywhere. |
| How would it scale? | Stateless API → more instances behind Gunicorn/a load balancer; shared cache (Redis); pre-aggregated ANALYTICS tables keep queries small. |
| What if Snowflake is down? | One automatic reconnect, then HTTP 503 with a generic message; details logged server-side. |
| How is it tested? | 18 pytest tests with Flask's test client: numbers, pagination, filters, 400/404 responses. |

## Numbers to remember

| Fact | Value |
|---|---|
| Customers / products / orders | 1,000 / 100 / 10,000 |
| Orders rejected | 45 (15 duplicates + 6 types × 5) |
| Products rejected | 2 (invalid price) |
| Clean orders | 9,955 |
| Completed (revenue) orders | 8,026 |
| Total revenue | ₹54,748,380.00 |
| Average order value | ₹6,821.38 |
| Peak month | November 2025 (₹6.18M) |
| Top category | Electronics (~75% of revenue) |
| Quality checks per run | 27 |
| Customers who never ordered | 84 |
| API endpoints / tests | 14 / 18 |

## Tips for the interview

- Say "I" and explain *why* you made each choice (why RAW is untouched, why reject instead of delete, why TRUNCATE + COPY).
- Be honest about scope: the data is synthetic, orchestration is manual, the incremental load is an optional demo. Then say how you would extend it.
- If you don't know something, say what you do know and how you'd find out.
- Have Snowsight open with the quality report and MONTHLY_SALES if the interview is online and screen sharing is allowed.
