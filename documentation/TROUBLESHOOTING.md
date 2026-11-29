# TROUBLESHOOTING

Find the error message you see, then apply the fix. Sections follow the order of the pipeline.

---

## 1. Python and environment

| Symptom | Cause | Fix |
|---|---|---|
| `'python' is not recognized` (Windows) | Python not on PATH | Re-run the Python installer → **Modify** → tick "Add Python to environment variables", or use `py` instead of `python` |
| `python: command not found` (macOS/Linux) | Command is `python3` | Use `python3` and `pip3`, or `python3 -m venv venv` then activate (inside venv `python` works) |
| `running scripts is disabled on this system` | PowerShell execution policy | `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`, then `venv\Scripts\Activate.ps1` |
| `ModuleNotFoundError: No module named 'pandas'` (or faker, snowflake, dotenv) | venv not activated, or packages not installed | Activate the venv (prompt shows `(venv)`), then `pip install -r requirements.txt`. In VS Code choose the venv interpreter (Ctrl+Shift+P → Python: Select Interpreter) |
| `pip install snowflake-connector-python` fails building wheels | Very new Python version without prebuilt wheels yet | Install Python 3.11 or 3.12, recreate the venv, reinstall |
| `WARNING: Faker is not installed. Using built-in Indian names.` | Faker missing | `pip install Faker`, re-run `generate_data.py`. Counts and revenue stay identical; only names/emails change |
| `ERROR: could not write CSV files` | File open in Excel, or no write permission | Close the CSV in Excel; make sure the project folder is not read-only |

---

## 2. validate_data.py

| Symptom | Cause | Fix |
|---|---|---|
| `[FAIL] orders.csv exists` | Files not generated / wrong folder | Run from the project root: `python scripts/generate_data.py` |
| `[FAIL] orders: row count = 10,000 (found ...)` | File edited or saved by Excel | Regenerate: `python scripts/generate_data.py`. Don't save CSVs from Excel (it can change dates and quoting) |
| Numbers in Part C differ from the README | You regenerated with a different NumPy major version | Use the numbers your own `validate_data.py` prints as the expected values for your Snowflake tests |

---

## 3. Connecting to Snowflake (load_data.py)

### 3.1 Missing configuration
`ERROR: Missing environment variables: SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER`
→ `.env` does not exist or is in the wrong folder. It must sit next to `README.md`. Create it with `Copy-Item .env.example .env` (Windows) or `cp .env.example .env` (macOS/Linux) and fill it in. Check the file is named exactly `.env`, not `.env.txt` (Windows hides extensions: enable *View → File name extensions*).

### 3.2 Wrong account identifier
Errors such as `Failed to connect to DB`, `HTTP 403`, `Name or service not known`, or a long timeout.
→ `SNOWFLAKE_ACCOUNT` must be `ORGNAME-ACCOUNTNAME`, e.g. `ABCDEFG-XY12345`.
- Do **not** include `https://` or `.snowflakecomputing.com`.
- Get the exact value: **[Snowflake worksheet]** `SELECT CURRENT_ORGANIZATION_NAME() || '-' || CURRENT_ACCOUNT_NAME();`
- The older "account locator" format also works: `xy12345.ap-south-1.aws` (locator + region + cloud, as shown in your account URL).

### 3.3 Wrong user or password
`250001: Incorrect username or password was specified.`
→ Use the login name you type in Snowsight. Passwords containing `#` or spaces: put them in quotes in `.env`, e.g. `SNOWFLAKE_PASSWORD="my#pass word"`. After several failures the user may be locked for a short time — wait 15 minutes or reset the password in Snowsight.

### 3.4 MFA / password sign-in blocked
Snowflake is phasing out password-only sign-in for human users on regular accounts. Snowflake's published rollout says trial accounts are exempt, so a password works on the free trial; on a non-trial account you may see an MFA prompt or a message that password authentication is not allowed. `load_data.py` supports two alternatives:

**Option A — MFA passcode.** In `.env` add `SNOWFLAKE_MFA_PASSCODE=123456` with the current code from your authenticator app, then run the script immediately (the code expires after ~30 seconds).

**Option B — key-pair authentication (recommended for scripts).**
1. **[VS Code terminal]** (needs OpenSSL; included with Git for Windows in *Git Bash*):
   ```bash
   openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out rsa_key.p8 -nocrypt
   openssl rsa -in rsa_key.p8 -pubout -out rsa_key.pub
   ```
2. Open `rsa_key.pub`, copy the text **between** the `-----BEGIN PUBLIC KEY-----` and `-----END PUBLIC KEY-----` lines (one line, no line breaks).
3. **[Snowflake worksheet]** (as ACCOUNTADMIN or SECURITYADMIN):
   ```sql
   ALTER USER <your_username> SET RSA_PUBLIC_KEY = 'MIIBIjANBgkqh...';
   ```
4. In `.env`: `SNOWFLAKE_PRIVATE_KEY_FILE=C:/full/path/to/rsa_key.p8` (forward slashes). When this is set, the password is ignored.
5. Keep `rsa_key.p8` outside the project folder, or rely on `.gitignore` (it excludes `*.p8`). Never commit it.

### 3.5 Network problems
`Network error while connecting`, `Connection timed out`, SSL errors.
→ Check internet access; corporate/college Wi-Fi or a VPN may block Snowflake — try a mobile hotspot. Behind a proxy set `HTTPS_PROXY=http://proxy:port` in the terminal before running.

### 3.6 Warehouse missing
`Warehouse 'RETAIL_WH' is not available to role 'SYSADMIN'`, or `No active warehouse selected in the current session`.
→ Run `sql/01_database_setup.sql`. If you created objects while using ACCOUNTADMIN, see §4.

---

## 4. "Object does not exist or not authorized"

`SQL compilation error: Schema 'RETAIL_DB.RAW' does not exist or not authorized.` (or a table/stage/file format)

Causes and fixes:
1. **Scripts not run, or run out of order.** Run 01 → 02 → 03 first.
2. **Different role owns the objects.** If you ran the scripts as ACCOUNTADMIN (without the `USE ROLE SYSADMIN;` line), SYSADMIN cannot see them. Easiest fix — start clean as SYSADMIN:
   ```sql
   USE ROLE ACCOUNTADMIN;
   DROP DATABASE IF EXISTS RETAIL_DB;
   DROP WAREHOUSE IF EXISTS RETAIL_WH;
   ```
   then re-run 01, 02, 03 exactly as provided (they start with `USE ROLE SYSADMIN;`).
3. **Typo in `.env`.** `SNOWFLAKE_DATABASE=RETAIL_DB`, `SNOWFLAKE_SCHEMA=RAW`, `SNOWFLAKE_ROLE=SYSADMIN`.

---

## 5. Uploading files (PUT)

| Symptom | Cause | Fix |
|---|---|---|
| `File doesn't exist: ...` | Wrong path | Run `load_data.py` from the project root; the script builds absolute paths automatically. For manual PUT use forward slashes: `file://C:/Projects/.../orders.csv` |
| `Unsupported feature 'PUT'` / PUT does nothing in a worksheet | PUT cannot run in Snowsight worksheets | Use `load_data.py`, SnowSQL/Snowflake CLI, or the Snowsight **+ Files** button on the stage |
| PUT status `SKIPPED` | File with same name and content already staged and `OVERWRITE=FALSE` | The script uses `OVERWRITE = TRUE`; for manual PUT add it |
| Folder name has spaces | Unquoted path | Wrap the path in single quotes: `PUT 'file://C:/My Projects/data/orders.csv' @...` |

---

## 6. Loading (COPY INTO)

| Symptom | Cause | Fix |
|---|---|---|
| `Number of columns in file (9) does not match that of the corresponding table (8)` | CSV edited (e.g. extra comma) or wrong file in folder | Regenerate CSVs; check `LIST @RETAIL_DB.RAW.RETAIL_STAGE/orders/` shows only `orders.csv.gz` |
| `Date '25/01/2025' is not recognized` | File saved by Excel changed the date format | Regenerate; never save the CSVs from Excel |
| `Numeric value 'abc' is not recognized` | Header row loaded as data | Check `SKIP_HEADER = 1` in `CSV_FORMAT` (re-run 03) |
| Row counts doubled (2,000 / 200 / 20,000) | Both Snowsight upload (`.csv`) and PUT (`.csv.gz`) in the same folder | `REMOVE @RETAIL_DB.RAW.RETAIL_STAGE/customers/;` (and products/, orders/), then re-run `load_data.py` |
| `Copy executed with 0 files processed` | Stage folder empty, or (in script 08) file already loaded | `LIST @RETAIL_DB.RAW.RETAIL_STAGE;` — upload first. In script 08 this is expected on the second run |
| `MISMATCH` in load_data.py summary | Usually the doubled-file case above | See doubled counts fix |

---

## 7. Running the SQL scripts

| Symptom | Cause | Fix |
|---|---|---|
| Only the first statement ran | Used **Run** instead of **Run All** | Dropdown next to Run → **Run All** (Ctrl/Cmd+Shift+Enter) |
| `This session does not have a current warehouse` | Warehouse not set in a new worksheet | Each script starts with `USE WAREHOUSE RETAIL_WH;` — run the whole script, or select the warehouse in the worksheet's context menu |
| 05: reconciliation `BALANCED = FALSE` for ORDERS | Optional script 08 inserted rows, then 06 ran — or 05 ran before RAW was loaded | Re-run `load_data.py`, then 05. (Reconciliation counts only `_load_type = 'FULL'`, so 08 alone does not break it) |
| 05: `NULL result in a non-nullable column` | RAW data changed so a required value is NULL but passed validation | Make sure you are using the generated CSVs; inspect `TRANSFORMED.STG_*_VALIDATED` for that row |
| 06: TRANSFORMED checks show FAIL | 05 failed part-way | Re-run 05 completely, then 06 |
| 07: `ALL_MATCH = FALSE` | 07 ran before the latest 05/08 | Re-run 07 (the two summary tables are snapshots) |
| 08: `RESULT_SCAN ... does not contain "number of rows inserted"` | Audit INSERT not run directly after MERGE | Use **Run All** for script 08 so the INSERT immediately follows the MERGE |
| 08: `Duplicate row detected during DML action` | Source not unique per order_id (MERGE is nondeterministic) | Keep the ROW_NUMBER step; only rows with `rejection_reason IS NULL` (unique) go to MERGE |

---

## 8. Results differ from the expected numbers

1. Compare with the output of **your own** `python scripts/validate_data.py` (Part C) — it reflects your current CSV files.
2. Check RAW counts: `SELECT COUNT(*) FROM RAW.ORDERS;` must be 10,000. If not, see §6.
3. Check you ran 05 → 06 → 07 in order, after the latest load.
4. If you ran the optional script 08, ORDERS contains 200 extra January-2026 orders (10,155 rows) and revenue includes them. Re-run 05 and 07 to return to the core numbers.

---

## 9. Git and GitHub

| Symptom | Fix |
|---|---|
| `.env` appears in `git status` | It should not — check `.gitignore` is in the project root. If already staged: `git rm --cached .env`, commit, and **change your Snowflake password** if it was ever pushed |
| `remote origin already exists` | `git remote set-url origin https://github.com/<you>/retail-sales-data-engineering.git` |
| `Authentication failed` on push | GitHub no longer accepts account passwords for Git; sign in through the browser popup (Git Credential Manager) or use a personal access token as the password |
| `failed to push some refs` | The GitHub repo was created with a README. `git pull origin main --allow-unrelated-histories`, then push |

---

## 10. Web dashboard (webapp/app.py)

| Symptom | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: No module named 'flask'` | Requirements installed before the web app was added, or venv not active | Activate the venv, `pip install -r requirements.txt` |
| `ModuleNotFoundError: No module named 'webapp'` | Started from inside the `webapp/` folder | Run from the project root: `python webapp/app.py` |
| Badge says **Demo** but you expected Snowflake | `DATA_SOURCE=demo` is still set, or the connection failed | Hover the badge to read the reason. Clear the variable (`Remove-Item Env:DATA_SOURCE` / `unset DATA_SOURCE`), check `.env`, or use `DATA_SOURCE=snowflake` to see the error |
| `Address already in use` / port 5000 busy (macOS AirPlay uses 5000) | Another program uses the port | `PORT=5050 python webapp/app.py` (PowerShell: `$env:PORT="5050"; python webapp/app.py`) |
| Red banner "Could not load data: The data source is unavailable" | Snowflake query failed (warehouse, permissions, tables missing) | Read the terminal log; make sure scripts 05–07 ran and the role in `.env` is SYSADMIN |
| Data quality tab says "No run found" | `sql/06_data_quality.sql` not run yet | Run it in a worksheet, then refresh |
| Numbers don't change after re-running the SQL | 60-second cache in live mode | Wait a minute or restart the app; set `CACHE_SECONDS=0` while developing |
| Live mode asks for MFA / fails with MFA | MFA passcodes expire too fast for a server | Use key-pair authentication (§3.4 Option B) |
| `pytest` collects 0 tests | Run from the wrong folder | Run `python -m pytest -v` from the project root |

---

## 11. Still stuck?

- Re-read the step in `PROJECT_GUIDE.md` — most issues come from skipping a step or running a script out of order.
- In Snowsight, **Monitoring → Query History** shows every statement with its full error message.
- `python scripts/load_data.py --dry-run` shows exactly what the loader will execute.
