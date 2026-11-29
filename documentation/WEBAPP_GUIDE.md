# WEB APP GUIDE — ShopKart Analytics (Full-Stack Layer)

The data pipeline builds trustworthy tables in Snowflake. This web application is the **full-stack layer** on top: a Flask REST API that serves those tables as JSON, and a browser dashboard that turns them into KPIs, charts and drill-down tables.

![Dashboard overview](../screenshots/dashboard_overview.png)

---

## 1. What it does

| Tab | What you see | Pipeline object behind it |
|---|---|---|
| **Overview** | 4 KPI tiles, monthly revenue chart (with table view), revenue by category, payment-method mix, top 5 products, top cities | `TRANSFORMED.ORDERS`, `ANALYTICS.MONTHLY_SALES`, `ANALYTICS.PRODUCT_PERFORMANCE` |
| **Customers** | Segment chart; searchable, filterable, paginated customer table; click a row for a detail drawer with recent orders | `ANALYTICS.CUSTOMER_SALES_SUMMARY`, `TRANSFORMED.ORDERS` |
| **Products** | Ranked product table with category filter, sort options, revenue-share bars | `ANALYTICS.PRODUCT_PERFORMANCE` |
| **Data quality** | Reconciliation (RAW → transformed + rejected), the 27-check quality report with PASS/WARN/FAIL badges, rejected records with JSON viewer | `TRANSFORMED.DATA_QUALITY_REPORT`, `TRANSFORMED.REJECTED_RECORDS` |

Other features: light/dark mode (follows the OS, with a toggle), works on phones, keyboard navigation (arrow keys switch tabs, Enter opens a customer, chart bars are focusable), no external CDN — it works on offline or restricted Wi-Fi.

---

## 2. Architecture

```mermaid
flowchart LR
    B["Browser<br/>index.html + app.js + charts.js"] -- "fetch /api/... (JSON)" --> F["Flask REST API<br/>webapp/app.py<br/>validation, errors, JSON"]
    F --> DS{"Data source<br/>webapp/datasource.py"}
    DS -- "live mode" --> SF[("Snowflake RETAIL_DB<br/>ANALYTICS + TRANSFORMED")]
    DS -- "demo mode" --> LP["local_pipeline.py<br/>same rules in Pandas"] --> CSV[("data/*.csv")]
```

**Three tiers**

| Tier | Technology | Files |
|---|---|---|
| Presentation (frontend) | HTML, CSS, vanilla JavaScript, hand-written SVG charts | `webapp/templates/index.html`, `webapp/static/css/styles.css`, `webapp/static/js/app.js`, `webapp/static/js/charts.js` |
| Application (backend) | Python, Flask | `webapp/app.py` |
| Data access | snowflake-connector-python / Pandas | `webapp/datasource.py`, `webapp/local_pipeline.py` |
| Data | Snowflake (or CSV files in demo mode) | built by `sql/05`–`07` |

**Design decisions you can explain**

- **Adapter (repository) pattern.** `SnowflakeDataSource` and `DemoDataSource` expose the same methods (`kpis()`, `customers()`, …) and return the same JSON shapes. The API never knows which one it is using. This makes the app testable without Snowflake and lets the database be swapped.
- **Demo mode uses the same business rules.** `local_pipeline.py` reimplements the cleansing, deduplication, rejection, revenue and quality rules from `sql/05`–`07` in Pandas. The automated tests check that it returns the same numbers the SQL produces (₹54,748,380.00 revenue, 45 rejected orders, 27 checks).
- **Read-only, least data.** The API only runs `SELECT` statements and only returns aggregated or per-customer data the dashboard needs. Credentials stay on the server (`.env`), never in the browser.
- **Safe SQL.** Filters are passed as bound parameters (`%(segment)s`); sort columns come from a whitelist. User input is never concatenated into SQL, so SQL injection is not possible.
- **Input validation.** Every query-string parameter is checked (type, range, allowed values); bad input returns HTTP 400 with a clear message.
- **XSS-safe frontend.** Data is inserted with `textContent`, never `innerHTML`, so a malicious value stored in the database cannot run script in the browser.
- **Caching.** In live mode, identical queries are cached for 60 seconds (`CACHE_SECONDS`), so clicking around does not keep the warehouse running.
- **Resilience.** If the Snowflake session expires, the data source reconnects once. If Snowflake is unreachable, the API returns HTTP 503 instead of crashing. With `DATA_SOURCE=auto`, the app starts in demo mode when Snowflake is not configured.
- **No chart library.** The charts are about 200 lines of SVG code (`charts.js`): bars with a hover/focus tooltip, recessive grid, one series colour, and a table view for accessibility. No CDN means it works anywhere.

---

## 3. Run it

### 3.1 Demo mode (no Snowflake needed) — **[VS Code terminal]**, venv active, project root
```bash
pip install -r requirements.txt          # adds Flask and pytest

# Windows PowerShell
$env:DATA_SOURCE="demo"; python webapp/app.py
# macOS / Linux
DATA_SOURCE=demo python webapp/app.py
```
Open **http://127.0.0.1:5000**. The header badge shows **Demo · local CSV**. Press Ctrl+C in the terminal to stop.

### 3.2 Live mode (reads Snowflake)
Prerequisite: the pipeline has run (`load_data.py`, then `sql/05`, `06`, `07`) and `.env` is filled in.
```bash
python webapp/app.py                     # DATA_SOURCE defaults to auto
```
The badge shows **Live · Snowflake**. If the connection fails in `auto` mode the app falls back to demo mode and the badge tooltip explains why. Use `DATA_SOURCE=snowflake` to fail instead of falling back.

> Live mode needs password or key-pair authentication. An MFA passcode is not supported for the web server because it expires after about 30 seconds (see TROUBLESHOOTING.md §3.4).

### 3.3 Settings (environment variables / `.env`)

| Variable | Default | Meaning |
|---|---|---|
| `DATA_SOURCE` | `auto` | `auto`, `snowflake` or `demo` |
| `CACHE_SECONDS` | `60` | How long live-mode query results are reused |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Where the server listens |
| `FLASK_DEBUG` | unset | `1` = auto-reload on code changes (development only) |
| `SNOWFLAKE_*` | — | Same connection settings as `load_data.py` |

### 3.4 Run the tests — **[VS Code terminal]**
```bash
python -m pytest -v
```
Expected: `18 passed`. The tests run in demo mode and cover every endpoint, the business numbers, pagination, filters, input validation and error responses.

---

## 4. REST API reference

All endpoints are `GET` and return JSON. Try them in the browser, e.g. `http://127.0.0.1:5000/api/kpis`.

| Endpoint | Parameters | Returns |
|---|---|---|
| `/api/health` | — | `{status, mode, reason, data_as_of, source}` |
| `/api/filters` | — | categories, segments, sort options for the UI dropdowns |
| `/api/kpis` | — | total/completed/cancelled/returned orders, revenue, AOV, cancellation rate, customer and product counts |
| `/api/monthly-sales` | — | 12 rows: month, orders, revenue, AOV, unique customers, MoM growth % |
| `/api/categories` | — | revenue, orders, units and cancelled/returned % per category |
| `/api/products` | `category`, `sort` (`rank`, `revenue`, `units`, `price`, `name`), `limit` (1–500) | product performance rows |
| `/api/customers` | `search` (≤ 50 chars), `segment`, `page`, `page_size` (1–100) | `{total, page, page_size, items[]}` |
| `/api/customers/<id>` | — | `{customer, recent_orders[]}` or 404 |
| `/api/segments` | — | customers and revenue per segment |
| `/api/payment-methods` | — | orders, share % and revenue per payment method |
| `/api/cities` | `limit` (1–50) | top cities by revenue |
| `/api/data-quality` | — | latest quality run: `{run_timestamp, checks[], summary}` |
| `/api/rejected-records` | `reason`, `limit` (1–500) | `{total, items[], reasons[]}` |
| `/api/pipeline` | — | raw / transformed / rejected counts per entity, `balanced` flag |

**Example**
```
GET /api/customers?search=pune&segment=Platinum&page=1&page_size=2

{ "total": 4, "page": 1, "page_size": 2,
  "items": [ { "customer_id": "C0148", "customer_name": "Sai Palla", "city": "Pune",
               "total_orders": 42, "total_spending": 782815.0, "spending_rank": 1, ... }, ... ] }
```

**Errors**: `400 {"error": "'page' must be between 1 and 10000"}` · `404 {"error": "Customer 'C9999' not found"}` · `503 {"error": "The data source is unavailable. See server log."}`

---

## 5. How a request flows (explain this in the interview)

Example: the user types "pune" in the customer search box.

1. **Browser** — `app.js` waits 250 ms after the last keystroke (debounce), then calls `fetch("/api/customers?page=1&page_size=20&search=pune")`.
2. **Flask route** — `customers()` in `app.py` validates the parameters (length, allowed segment, page range).
3. **Data source** — `source.customers(search="pune", ...)`.
   - *Live:* runs `SELECT ... FROM ANALYTICS.CUSTOMER_SALES_SUMMARY WHERE customer_name ILIKE %(like)s ... LIMIT %(limit)s OFFSET %(offset)s` with bound parameters, plus a `COUNT(*)` for the total.
   - *Demo:* filters the Pandas DataFrame built by `local_pipeline.py`.
4. **Response** — JSON `{total, page, page_size, items}`.
5. **Browser** — `app.js` rebuilds the table with `textContent` and updates the pager ("1–20 of 63 customers").

---

## 6. File-by-file

| File | Lines of interest |
|---|---|
| `webapp/app.py` | `create_app()` application factory · one function per route · `int_arg()` / `choice_arg()` validation · error handlers for 400/404/503 · `ApiJSONProvider` for Decimal/date |
| `webapp/datasource.py` | `create_data_source()` picks the mode · `DemoDataSource` · `SnowflakeDataSource` with `_query()` (parameters, cache, reconnect) |
| `webapp/local_pipeline.py` | `LocalWarehouse`: `_transform_*` = script 05, `_build_analytics` = script 07, `_run_quality_checks` = script 06 |
| `webapp/templates/index.html` | Page structure: header, tabs, four panels, drawer, tooltip |
| `webapp/static/js/app.js` | `api()` fetch helper · `table()` builder · one `load*()` per tab · customer drawer |
| `webapp/static/js/charts.js` | `barChart()` — vertical and horizontal SVG bars with tooltips |
| `webapp/static/css/styles.css` | Design tokens (`:root`), dark mode, layout, responsive rules |
| `tests/test_webapp.py` | 18 pytest tests using Flask's test client |

---

## 7. Interview questions about the web app

**Q1. Why Flask and not Django?**
Flask is a small framework: routing, requests and responses, nothing more. This app is a read-only JSON API plus one page, so Django's ORM, admin and auth would be unused weight. If I needed user accounts and an admin panel, Django would be the better choice. FastAPI is another option that adds automatic OpenAPI docs and async support.

**Q2. What is a REST API? Is yours RESTful?**
REST exposes resources at URLs and uses HTTP methods and status codes: `GET /api/customers` lists customers, `GET /api/customers/C0148` gets one. Mine is read-only, so it only uses GET, returns JSON, uses 200/400/404/503 correctly, and is stateless — every request carries everything needed (filters, page number).

**Q3. How do you prevent SQL injection?**
Every user value is passed as a bound parameter (`%(search)s`), never formatted into the SQL string. The only part that changes the SQL text is the sort column, and that comes from a fixed whitelist dictionary. Invalid values are rejected with HTTP 400 before reaching the database.

**Q4. How would this handle many users?**
Run it with a production server (Gunicorn/Waitress) behind a reverse proxy, keep the 60-second cache (or move it to Redis so all workers share it), and let Snowflake's multi-cluster warehouses absorb concurrency. Because the API is stateless it scales horizontally by adding instances. The analytics tables are already pre-aggregated, so each query is small.

**Q5. Why pre-aggregated tables instead of querying the fact table for everything?**
Dashboards ask the same questions repeatedly. `CUSTOMER_SALES_SUMMARY` and `PRODUCT_PERFORMANCE` compute the expensive GROUP BYs once per pipeline run; the API then reads small tables, which is fast and cheap. That is the job of the ANALYTICS layer.

**Q6. How did you test it?**
18 pytest tests with Flask's test client run in demo mode: every endpoint, the exact business numbers, pagination, filters, input validation (400s), not-found (404) and unknown endpoints. Because demo mode applies the SQL's rules, matching numbers also confirm the business logic. I also checked the UI in a headless browser in light, dark and mobile layouts.

**Q7. What happens if Snowflake goes down while the app is running?**
`_query()` reconnects once; if that fails it raises `DataSourceError`, which the error handler turns into HTTP 503 with a generic message (details go to the server log, not to the user). The frontend shows an error banner instead of breaking.

**Q8. How would you deploy it?**
Containerise it (Dockerfile with Gunicorn), store Snowflake credentials in the platform's secret manager instead of `.env`, use key-pair auth with a read-only role limited to the ANALYTICS and TRANSFORMED schemas, and deploy to a service such as Azure App Service, AWS App Runner or Render. Snowflake also offers Streamlit in Snowflake as an alternative for internal dashboards.

**Q9. Why vanilla JavaScript instead of React?**
The UI has four tabs and a handful of tables, so a framework and build step would add complexity without much benefit, and the dashboard works with no `npm install`. The code is still structured like components (`table()`, `barChart()`, one loader per tab). For a larger app with shared state and many screens I would use React.

---

## 8. Limitations (be honest about these)

- Read-only: there is no login, so it is meant for local use or behind a company SSO, not the public internet.
- The Flask development server (`python webapp/app.py`) is for development; use Gunicorn or Waitress in production.
- Demo mode recomputes everything in memory at start-up — fine for 10,000 orders, not for millions.
- Live mode has been written against the tables the SQL scripts create but could not be run here without a Snowflake account; the demo path and the UI were tested.
