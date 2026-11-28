# Screenshots

Add your own screenshots here after running the pipeline, using these file names
so the links in the main README.md work:

| File name | What to capture |
|---|---|
| `01_schemas.png` | Snowsight database explorer showing RETAIL_DB with RAW, TRANSFORMED, ANALYTICS |
| `02_load_data_output.png` | VS Code terminal after `python scripts/load_data.py` (row-count summary) |
| `03_reconciliation.png` | Result of the reconciliation query at the end of `05_transformations.sql` |
| `04_data_quality_report.png` | Latest run of `TRANSFORMED.DATA_QUALITY_REPORT` |
| `05_monthly_sales.png` | `SELECT * FROM ANALYTICS.MONTHLY_SALES ORDER BY month` (chart view in Snowsight) |
| `06_top_products.png` | Top 10 rows of `ANALYTICS.PRODUCT_PERFORMANCE` |

Only use screenshots from your own run. Do not include your account URL or user name.
