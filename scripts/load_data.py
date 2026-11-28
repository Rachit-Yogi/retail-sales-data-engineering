#!/usr/bin/env python3
"""
load_data.py
============
Step 3 of the Retail Sales Data Engineering Pipeline: INGESTION.

For each dataset (customers, products, orders) the script:

    1. EXTRACT  - reads the CSV with Pandas and checks columns + row count.
    2. CONNECT  - opens a Snowflake session with snowflake-connector-python,
                  using credentials from environment variables (.env file).
    3. UPLOAD   - PUT copies the local file into the internal stage
                  @RETAIL_DB.RAW.RETAIL_STAGE/<dataset>/ (gzip-compressed).
    4. LOAD     - TRUNCATE the RAW table, then COPY INTO copies every row from
                  the staged file into RAW.<TABLE>, adding the source file name
                  and load timestamp (simple data lineage).
    5. VERIFY   - SELECT COUNT(*) in Snowflake and compare with the CSV row count.

This is a FULL LOAD: RAW always holds an exact copy of the latest CSV files,
so running the script twice never creates duplicate rows.

Prerequisites (run once in a Snowflake worksheet):
    sql/01_database_setup.sql, sql/02_table_creation.sql, sql/03_stage_setup.sql

Usage (from the project root, inside your virtual environment):
    python scripts/load_data.py              # full load of all three files
    python scripts/load_data.py --dry-run    # check files, print SQL, no Snowflake
    python scripts/load_data.py --incremental
        # OPTIONAL: only uploads data/incremental/orders_incremental.csv to
        # @RETAIL_STAGE/incremental/ for sql/optional/08_incremental_load.sql
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import pandas as pd

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

try:
    import snowflake.connector
    from snowflake.connector import errors as sf_errors
except ImportError:
    snowflake = None
    sf_errors = None

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

DATABASE = "RETAIL_DB"
SCHEMA = "RAW"
STAGE = f"{DATABASE}.{SCHEMA}.RETAIL_STAGE"
FILE_FORMAT = f"{DATABASE}.{SCHEMA}.CSV_FORMAT"

# dataset -> table, CSV columns (same order as the file), expected row count
DATASETS = {
    "customers": {
        "table": "CUSTOMERS",
        "columns": ["customer_id", "first_name", "last_name", "email",
                    "city", "state", "registration_date"],
        "expected_rows": 1_000,
    },
    "products": {
        "table": "PRODUCTS",
        "columns": ["product_id", "product_name", "category", "brand",
                    "price", "stock_quantity"],
        "expected_rows": 100,
    },
    "orders": {
        "table": "ORDERS",
        "columns": ["order_id", "customer_id", "product_id", "quantity",
                    "order_date", "order_status", "payment_method", "total_amount"],
        "expected_rows": 10_000,
    },
}

REQUIRED_ENV = ["SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER"]


class LoadError(Exception):
    """Raised for any problem that should stop the pipeline with a clear message."""


# --------------------------------------------------------------------------
# 1. EXTRACT - read and check the CSV files with Pandas
# --------------------------------------------------------------------------
def read_and_check_csv(name: str, spec: dict) -> pd.DataFrame:
    path = DATA_DIR / f"{name}.csv"
    if not path.exists():
        raise LoadError(f"{path} not found. Run: python scripts/generate_data.py")
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    if list(df.columns) != spec["columns"]:
        raise LoadError(f"{name}.csv has columns {list(df.columns)}, expected {spec['columns']}")
    if len(df) != spec["expected_rows"]:
        print(f"  WARNING: {name}.csv has {len(df):,} rows, expected {spec['expected_rows']:,}")
    return df


# --------------------------------------------------------------------------
# SQL builders (kept separate so --dry-run can print them)
# --------------------------------------------------------------------------
def put_sql(local_path: Path, stage_folder: str) -> str:
    # as_posix() gives forward slashes on every OS:
    #   Linux/macOS -> file:///home/me/project/data/orders.csv
    #   Windows     -> file://C:/Users/me/project/data/orders.csv
    # The single quotes allow spaces in folder names.
    uri = local_path.resolve().as_posix()
    return (f"PUT 'file://{uri}' @{STAGE}/{stage_folder}/ "
            f"AUTO_COMPRESS = TRUE OVERWRITE = TRUE")


def copy_sql(name: str, spec: dict) -> str:
    cols = spec["columns"]
    target_cols = ", ".join(cols + ["_source_file", "_loaded_at"])
    select_cols = ", ".join(f"t.${i}" for i in range(1, len(cols) + 1))
    return (
        f"COPY INTO {DATABASE}.{SCHEMA}.{spec['table']} ({target_cols})\n"
        f"FROM (SELECT {select_cols}, METADATA$FILENAME, CURRENT_TIMESTAMP()\n"
        f"      FROM @{STAGE}/{name}/ t)\n"
        f"FILE_FORMAT = (FORMAT_NAME = '{FILE_FORMAT}')\n"
        f"ON_ERROR = 'ABORT_STATEMENT'\n"
        f"FORCE = TRUE"
    )


# --------------------------------------------------------------------------
# 2. CONNECT - Snowflake session from environment variables
# --------------------------------------------------------------------------
def build_connection_params() -> dict:
    if load_dotenv is not None:
        load_dotenv(PROJECT_ROOT / ".env")
    missing = [v for v in REQUIRED_ENV if not os.getenv(v)]
    if missing:
        raise LoadError(
            "Missing environment variables: " + ", ".join(missing)
            + "\nCopy .env.example to .env and fill in your Snowflake details."
        )
    params = {
        "account": os.environ["SNOWFLAKE_ACCOUNT"].strip(),
        "user": os.environ["SNOWFLAKE_USER"].strip(),
        "role": os.getenv("SNOWFLAKE_ROLE", "SYSADMIN"),
        "warehouse": os.getenv("SNOWFLAKE_WAREHOUSE", "RETAIL_WH"),
        "database": os.getenv("SNOWFLAKE_DATABASE", DATABASE),
        "schema": os.getenv("SNOWFLAKE_SCHEMA", SCHEMA),
        "login_timeout": 30,
        "application": "retail-sales-data-engineering",
    }

    # Authentication: password (default, works on trial accounts),
    # key-pair (if SNOWFLAKE_PRIVATE_KEY_FILE is set) or password + MFA passcode.
    key_file = os.getenv("SNOWFLAKE_PRIVATE_KEY_FILE")
    if key_file:
        if not Path(key_file).expanduser().exists():
            raise LoadError(f"SNOWFLAKE_PRIVATE_KEY_FILE not found: {key_file}")
        params["authenticator"] = "SNOWFLAKE_JWT"
        params["private_key_file"] = str(Path(key_file).expanduser())
        if os.getenv("SNOWFLAKE_PRIVATE_KEY_FILE_PWD"):
            params["private_key_file_pwd"] = os.environ["SNOWFLAKE_PRIVATE_KEY_FILE_PWD"]
        return params

    password = os.getenv("SNOWFLAKE_PASSWORD")
    if not password:
        raise LoadError("Set SNOWFLAKE_PASSWORD (or SNOWFLAKE_PRIVATE_KEY_FILE) in .env")
    params["password"] = password
    passcode = os.getenv("SNOWFLAKE_MFA_PASSCODE")
    if passcode:
        params["authenticator"] = "username_password_mfa"
        params["passcode"] = passcode
    return params


def connect(params: dict):
    if snowflake is None:
        raise LoadError("snowflake-connector-python is not installed. "
                        "Run: pip install -r requirements.txt")
    print(f"  Connecting to account '{params['account']}' as '{params['user']}' "
          f"(role {params['role']}, warehouse {params['warehouse']}) ...")
    try:
        conn = snowflake.connector.connect(**params)
    except sf_errors.DatabaseError as exc:
        # DatabaseError covers bad credentials, unknown account, locked user, MFA errors
        raise LoadError(f"Could not connect to Snowflake: {exc}\n"
                        "Check SNOWFLAKE_ACCOUNT (e.g. myorg-myaccount), user and password. "
                        "See documentation/TROUBLESHOOTING.md.") from exc
    except Exception as exc:  # network problems, DNS, proxy, timeouts
        raise LoadError(f"Network error while connecting to Snowflake: {exc}") from exc

    cur = conn.cursor()
    try:
        cur.execute("SELECT CURRENT_ACCOUNT(), CURRENT_ROLE(), CURRENT_WAREHOUSE(), CURRENT_VERSION()")
        account, role, wh, version = cur.fetchone()
        print(f"  Connected. account={account} role={role} warehouse={wh} version={version}")
        if wh is None:
            raise LoadError(f"Warehouse '{params['warehouse']}' is not available to role "
                            f"'{params['role']}'. Run sql/01_database_setup.sql first.")
    finally:
        cur.close()
    return conn


# --------------------------------------------------------------------------
# 3-5. UPLOAD, LOAD, VERIFY
# --------------------------------------------------------------------------
def run(cur, sql: str):
    """Execute one statement and turn Snowflake errors into LoadError."""
    try:
        cur.execute(sql)
        return cur
    except sf_errors.ProgrammingError as exc:
        first_line = sql.strip().splitlines()[0]
        raise LoadError(f"SQL failed: {first_line}\n  {exc}") from exc


def load_dataset(conn, name: str, spec: dict, csv_rows: int) -> dict:
    cur = conn.cursor()
    table = f"{DATABASE}.{SCHEMA}.{spec['table']}"
    started = time.time()
    try:
        # UPLOAD: local CSV -> internal stage
        run(cur, put_sql(DATA_DIR / f"{name}.csv", name))
        put_result = cur.fetchone()
        # PUT returns: source, target, source_size, target_size,
        #              source_compression, target_compression, status, message
        print(f"  PUT   {put_result[0]} -> {put_result[1]} : {put_result[6]}")

        # LOAD: full refresh of the RAW table
        run(cur, f"TRUNCATE TABLE IF EXISTS {table}")
        run(cur, copy_sql(name, spec))
        columns = [d[0].lower() for d in cur.description]
        for row in cur.fetchall():
            info = dict(zip(columns, row))
            if "rows_loaded" in info:
                print(f"  COPY  {info.get('file')} : {info.get('status')} "
                      f"(parsed {info.get('rows_parsed')}, loaded {info.get('rows_loaded')}, "
                      f"errors {info.get('errors_seen')})")
            else:
                print(f"  COPY  {info}")

        # VERIFY: Snowflake row count must equal CSV row count
        run(cur, f"SELECT COUNT(*) FROM {table}")
        sf_rows = cur.fetchone()[0]
    finally:
        cur.close()
    ok = sf_rows == csv_rows
    print(f"  CHECK {table}: CSV rows {csv_rows:,} | Snowflake rows {sf_rows:,} -> "
          f"{'OK' if ok else 'MISMATCH'}  ({time.time() - started:.1f}s)")
    return {"table": table, "csv_rows": csv_rows, "snowflake_rows": sf_rows, "ok": ok}


def stage_incremental(conn) -> None:
    path = DATA_DIR / "incremental" / "orders_incremental.csv"
    if not path.exists():
        raise LoadError(f"{path} not found. Run: python scripts/generate_data.py")
    rows = len(pd.read_csv(path, dtype=str))
    cur = conn.cursor()
    try:
        run(cur, put_sql(path, "incremental"))
        res = cur.fetchone()
        print(f"  PUT   {res[0]} -> {res[1]} : {res[6]}  ({rows} rows in file)")
    finally:
        cur.close()
    print("\n  Next: run sql/optional/08_incremental_load.sql in a Snowflake worksheet.")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description="Load retail CSV files into Snowflake RAW tables.")
    parser.add_argument("--dry-run", action="store_true",
                        help="check the CSV files and print the SQL without connecting")
    parser.add_argument("--incremental", action="store_true",
                        help="OPTIONAL: only stage data/incremental/orders_incremental.csv")
    args = parser.parse_args()

    print("=" * 64)
    print(" Retail Sales Pipeline - Load CSV files into Snowflake (RAW)")
    print("=" * 64)
    conn = None
    try:
        if args.incremental:
            if args.dry_run:
                print(put_sql(DATA_DIR / "incremental" / "orders_incremental.csv", "incremental"))
                return 0
            conn = connect(build_connection_params())
            stage_incremental(conn)
            return 0

        print("\n[1/3] Reading CSV files with Pandas")
        frames = {}
        for name, spec in DATASETS.items():
            frames[name] = read_and_check_csv(name, spec)
            print(f"  {name + '.csv':<14} {len(frames[name]):>6,} rows, "
                  f"{len(frames[name].columns)} columns")

        if args.dry_run:
            print("\n[DRY RUN] SQL that would be executed:\n")
            for name, spec in DATASETS.items():
                print(put_sql(DATA_DIR / f"{name}.csv", name) + ";")
                print(f"TRUNCATE TABLE IF EXISTS {DATABASE}.{SCHEMA}.{spec['table']};")
                print(copy_sql(name, spec) + ";\n")
            print("Dry run complete - no connection was made.")
            return 0

        print("\n[2/3] Connecting to Snowflake")
        conn = connect(build_connection_params())

        print("\n[3/3] Uploading to stage and loading RAW tables")
        results = []
        for name, spec in DATASETS.items():
            print(f"\n  --- {name} ---")
            results.append(load_dataset(conn, name, spec, len(frames[name])))

        print("\n" + "=" * 64)
        print(f" {'Table':<26}{'CSV rows':>10}{'Snowflake':>12}  Status")
        for r in results:
            print(f" {r['table']:<26}{r['csv_rows']:>10,}{r['snowflake_rows']:>12,}  "
                  f"{'OK' if r['ok'] else 'MISMATCH'}")
        print("=" * 64)
        if all(r["ok"] for r in results):
            print(" Load complete. Next: run sql/05_transformations.sql")
            return 0
        print(" Some row counts do not match - see documentation/TROUBLESHOOTING.md")
        return 2
    except LoadError as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted by user.", file=sys.stderr)
        return 130
    finally:
        if conn is not None:
            conn.close()
            print(" Connection closed.")


if __name__ == "__main__":
    sys.exit(main())
