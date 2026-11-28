#!/usr/bin/env python3
"""
validate_data.py
================
Step 2 of the Retail Sales Data Engineering Pipeline (runs locally, no Snowflake).

What it does
------------
PART A - File and schema checks (these must PASS before loading to Snowflake)
    * the three CSV files exist
    * each file has exactly the expected columns, in the expected order
    * each file has the expected number of rows (1,000 / 100 / 10,000)
    * customer_id and product_id are unique in their master files

PART B - Data-quality profile (these find the intentionally injected issues)
    The same checks that sql/06_data_quality.sql runs inside Snowflake.

PART C - Expected Snowflake results
    Re-implements the cleansing / rejection / revenue rules from
    sql/05_transformations.sql and sql/07_analytics.sql in Pandas, so you can
    compare the numbers Snowflake gives you with the numbers printed here.
    If both agree, your SQL is correct (this is called reconciliation).

Exit code: 0 when PART A passes, 1 otherwise. Data-quality findings in PART B
are expected (they were injected on purpose) and do not fail the script.

Usage (from the project root):
    python scripts/validate_data.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

EXPECTED = {
    "customers": {
        "rows": 1_000,
        "columns": ["customer_id", "first_name", "last_name", "email",
                    "city", "state", "registration_date"],
    },
    "products": {
        "rows": 100,
        "columns": ["product_id", "product_name", "category", "brand",
                    "price", "stock_quantity"],
    },
    "orders": {
        "rows": 10_000,
        "columns": ["order_id", "customer_id", "product_id", "quantity",
                    "order_date", "order_status", "payment_method", "total_amount"],
    },
}
VALID_STATUSES = {"Delivered", "Shipped", "Processing", "Cancelled", "Returned"}
REVENUE_STATUSES = {"Delivered", "Shipped", "Processing"}   # not Cancelled / Returned

failures: list[str] = []


def check(condition: bool, label: str, detail: str = "") -> None:
    """Print a PASS/FAIL line and remember failures."""
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {label}" + (f"  ({detail})" if detail else ""))
    if not condition:
        failures.append(label)


def finding(label: str, count: int, expected_note: str) -> None:
    """Print a data-quality finding (not a script failure)."""
    tag = "OK  " if count == 0 else "FOUND"
    print(f"  [{tag}] {label:<42} {count:>5}   {expected_note}")


def initcap_trim(value) -> str | None:
    """Python equivalent of Snowflake INITCAP(TRIM(value))."""
    if pd.isna(value):
        return None
    return " ".join(w.capitalize() for w in str(value).strip().split(" "))


def load_csv(name: str) -> pd.DataFrame | None:
    path = DATA_DIR / f"{name}.csv"
    if not path.exists():
        check(False, f"{name}.csv exists", f"missing: {path}")
        return None
    # keep_default_na=False + na_values=[""] mirrors Snowflake NULL_IF=('')
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    check(True, f"{name}.csv exists")
    return df


def part_a() -> dict[str, pd.DataFrame]:
    print("\nPART A - File and schema checks")
    print("-" * 64)
    frames = {}
    for name, spec in EXPECTED.items():
        df = load_csv(name)
        if df is None:
            continue
        check(list(df.columns) == spec["columns"], f"{name}: columns match schema",
              ", ".join(df.columns))
        check(len(df) == spec["rows"], f"{name}: row count = {spec['rows']:,}", f"found {len(df):,}")
        frames[name] = df
    if "customers" in frames:
        c = frames["customers"]
        check(c["customer_id"].is_unique, "customers: customer_id is unique")
    if "products" in frames:
        p = frames["products"]
        check(p["product_id"].is_unique, "products: product_id is unique")
    return frames


def part_b(c: pd.DataFrame, p: pd.DataFrame, o: pd.DataFrame) -> None:
    print("\nPART B - Data-quality profile (same checks as sql/06_data_quality.sql)")
    print("-" * 64)
    print(f"  {'':7}{'Check':<42} {'Rows':>5}   Expected")
    qty = pd.to_numeric(o["quantity"], errors="coerce")
    price = pd.to_numeric(p["price"], errors="coerce")
    norm_status = o["order_status"].map(initcap_trim)

    finding("Duplicate order IDs (extra copies)", len(o) - o["order_id"].nunique(), "15 injected")
    finding("Missing customer_id in orders", int(o["customer_id"].isna().sum()), "5 injected")
    finding("Missing product_id in orders", int(o["product_id"].isna().sum()), "5 injected")
    finding("Zero or negative quantity", int((qty <= 0).sum()), "5 injected")
    finding("Invalid product price (<= 0 or NULL)", int((price.isna() | (price <= 0)).sum()),
            "2 injected (P0099, P0100)")
    finding("Invalid order status (after INITCAP/TRIM)",
            int((~norm_status.isin(VALID_STATUSES) & norm_status.notna()).sum()), "5 injected")
    finding("Orphan customer reference",
            int((o["customer_id"].notna() & ~o["customer_id"].isin(c["customer_id"])).sum()),
            "5 injected (C9001-C9005)")
    finding("Orphan product reference",
            int((o["product_id"].notna() & ~o["product_id"].isin(p["product_id"])).sum()),
            "5 injected (P9001-P9005)")
    finding("Non-standard status text (fixable)",
            int((o["order_status"].notna() & ~o["order_status"].isin(VALID_STATUSES)
                 & norm_status.isin(VALID_STATUSES)).sum()), "~30 injected -> cleansed")
    finding("Missing payment_method (fixable)", int(o["payment_method"].isna().sum()),
            "~25 injected -> 'Unknown'")
    finding("Missing customer email (warning)", int(c["email"].isna().sum()), "8 injected")
    finding("Messy city text (fixable)",
            int((c["city"] != c["city"].map(initcap_trim)).sum()), "12 injected -> cleansed")

    # total_amount must equal quantity x unit price (for rows with a known product)
    merged = o.merge(p[["product_id", "price"]], on="product_id", how="inner")
    calc = (pd.to_numeric(merged["quantity"]) * pd.to_numeric(merged["price"])).round(2)
    mismatch = (calc - pd.to_numeric(merged["total_amount"])).abs() > 0.01
    finding("total_amount <> quantity x price", int(mismatch.sum()), "0 expected")


def part_c(c: pd.DataFrame, p: pd.DataFrame, o: pd.DataFrame) -> None:
    print("\nPART C - Expected Snowflake results (compare after running the SQL)")
    print("-" * 64)

    # ---- products: reject invalid prices ----------------------------------
    p = p.copy()
    p["price"] = pd.to_numeric(p["price"])
    p_valid = p[p["product_id"].notna() & (p["price"] > 0)]
    p_rejected = len(p) - len(p_valid)

    # ---- customers: reject missing id / duplicates (none expected) --------
    c_valid = c[c["customer_id"].notna()].drop_duplicates("customer_id")
    c_rejected = len(c) - len(c_valid)

    # ---- orders: cleanse, deduplicate, validate (same order as the SQL CASE)
    o = o.copy()
    o["order_status"] = o["order_status"].map(initcap_trim)
    o["quantity"] = pd.to_numeric(o["quantity"])
    o["rn"] = o.groupby("order_id").cumcount() + 1
    valid_c, valid_p = set(c_valid["customer_id"]), set(p_valid["product_id"])

    def reason(r) -> str | None:
        if r.rn > 1:
            return "DUPLICATE_ORDER_ID"
        if pd.isna(r.customer_id):
            return "MISSING_CUSTOMER_ID"
        if pd.isna(r.product_id):
            return "MISSING_PRODUCT_ID"
        if pd.isna(r.quantity) or r.quantity <= 0:
            return "INVALID_QUANTITY"
        if r.order_status not in VALID_STATUSES:
            return "INVALID_ORDER_STATUS"
        if r.customer_id not in valid_c:
            return "ORPHAN_CUSTOMER_REFERENCE"
        if r.product_id not in valid_p:
            return "ORPHAN_PRODUCT_REFERENCE"
        return None

    o["rejection_reason"] = o.apply(reason, axis=1)
    good = o[o["rejection_reason"].isna()].merge(p_valid[["product_id", "product_name", "category", "price"]],
                                                 on="product_id")
    good["revenue"] = (good["quantity"] * good["price"]).round(2)

    print(f"  TRANSFORMED.CUSTOMERS rows ........ {len(c_valid):>8,}")
    print(f"  TRANSFORMED.PRODUCTS rows ......... {len(p_valid):>8,}")
    print(f"  TRANSFORMED.ORDERS rows ........... {len(good):>8,}")
    print(f"  REJECTED_RECORDS (customers) ...... {c_rejected:>8,}")
    print(f"  REJECTED_RECORDS (products) ....... {p_rejected:>8,}")
    print(f"  REJECTED_RECORDS (orders) ......... {o['rejection_reason'].notna().sum():>8,}")
    for r, n in o["rejection_reason"].value_counts().sort_index().items():
        print(f"      {r:<30} {n:>5}")

    print("\n  Order status mix in TRANSFORMED.ORDERS:")
    for s, n in good["order_status"].value_counts().items():
        print(f"      {s:<12} {n:>6,}")

    rev = good[good["order_status"].isin(REVENUE_STATUSES)]
    print(f"\n  Revenue orders (excl. Cancelled/Returned) {len(rev):>8,}")
    print(f"  Total revenue (INR) ...................... {rev['revenue'].sum():>16,.2f}")
    print(f"  Average order value (INR) ................ {rev['revenue'].mean():>16,.2f}")
    cancelled = good[good["order_status"] == "Cancelled"]
    print(f"  Cancelled orders excluded ................ {len(cancelled):>8,}"
          f"  (value {cancelled['revenue'].sum():,.2f})")

    print("\n  MONTHLY_SALES")
    rev = rev.assign(month=rev["order_date"].str[:7])
    monthly = rev.groupby("month").agg(total_orders=("order_id", "count"),
                                       total_revenue=("revenue", "sum"))
    monthly["avg_order_value"] = monthly["total_revenue"] / monthly["total_orders"]
    print(f"      {'month':<9}{'orders':>8}{'revenue':>18}{'AOV':>12}")
    for m, r in monthly.iterrows():
        print(f"      {m:<9}{int(r.total_orders):>8,}{r.total_revenue:>18,.2f}{r.avg_order_value:>12,.2f}")

    print("\n  PRODUCT_PERFORMANCE - top 5 by revenue")
    prod = rev.groupby(["product_id", "product_name", "category"]).agg(
        units=("quantity", "sum"), revenue=("revenue", "sum")).sort_values("revenue", ascending=False)
    for i, ((pid, name, cat), r) in enumerate(prod.head(5).iterrows(), start=1):
        print(f"      {i}. {pid} {name:<36} {cat:<14} units {int(r.units):>5,}  INR {r.revenue:>14,.2f}")

    print("\n  CUSTOMER_SALES_SUMMARY - top 5 by spending")
    cust = rev.groupby("customer_id").agg(orders=("order_id", "count"), spend=("revenue", "sum"),
                                          last=("order_date", "max")).sort_values("spend", ascending=False)
    names = c_valid.set_index("customer_id")
    for cid, r in cust.head(5).iterrows():
        nm = f"{names.loc[cid, 'first_name']} {names.loc[cid, 'last_name']}"
        print(f"      {cid} {nm:<22} orders {int(r.orders):>3}  INR {r.spend:>12,.2f}  last {r.last}")
    no_orders = len(set(c_valid["customer_id"]) - set(good["customer_id"]))
    print(f"\n  Customers with no orders at all (LEFT JOIN demo) {no_orders:>5}")

    print("\n  Revenue by category")
    for cat, v in rev.groupby("category")["revenue"].sum().sort_values(ascending=False).items():
        print(f"      {cat:<24} INR {v:>16,.2f}")


def main() -> int:
    print("=" * 64)
    print(" Retail Sales Pipeline - Local Data Validation")
    print("=" * 64)
    frames = part_a()
    if len(frames) == 3 and not failures:
        part_b(frames["customers"], frames["products"], frames["orders"])
        part_c(frames["customers"], frames["products"], frames["orders"])
    print("\n" + "=" * 64)
    if failures:
        print(f" RESULT: {len(failures)} structural check(s) FAILED - fix before loading.")
        for f in failures:
            print(f"   - {f}")
        print(" Hint: run  python scripts/generate_data.py  to recreate the files.")
        return 1
    print(" RESULT: files are ready to load into Snowflake.")
    print(" Data-quality findings above are intentional and are handled in SQL.")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    sys.exit(main())
