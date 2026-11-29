"""
local_pipeline.py
=================
Demo-mode "warehouse" for the web application.

When no Snowflake account is configured, the web app still needs data. This
module reads the CSV files in data/ and applies EXACTLY the same rules as the
Snowflake SQL scripts, in Pandas:

    sql/05_transformations.sql  -> transformed customers / products / orders
                                   + rejected records
    sql/06_data_quality.sql     -> the same 27 data quality checks
    sql/07_analytics.sql        -> customer summary, product performance,
                                   monthly sales

Because the rules are identical, demo mode and live (Snowflake) mode return the
same numbers for the same CSV files - e.g. total revenue 54,748,380.00.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

VALID_STATUSES = ["Delivered", "Shipped", "Processing", "Cancelled", "Returned"]
REVENUE_STATUSES = ["Delivered", "Shipped", "Processing"]
EMAIL_PATTERN = re.compile(r"^.+@.+\..+$")      # same idea as LIKE '%_@_%._%'


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def initcap_trim(value):
    """Python equivalent of Snowflake INITCAP(TRIM(value)); '' -> None."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    text = str(value).strip()
    if not text:
        return None
    return " ".join(w.capitalize() for w in text.split(" "))


def strip_or_none(value):
    """Python equivalent of NULLIF(TRIM(value), '')."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    text = str(value).strip()
    return text or None


def to_python(value):
    """Convert NumPy / pandas scalars to plain JSON-friendly Python values."""
    if value is None:
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if np.isnan(value) else float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat()
    return value


def records(df: pd.DataFrame) -> list[dict]:
    """DataFrame -> list of dicts with plain Python values (NaN -> None)."""
    return [{k: to_python(v) for k, v in row.items()} for row in df.to_dict("records")]


def read_csv(path: Path) -> pd.DataFrame:
    # Mirrors the Snowflake file format: NULL_IF = ('') and no trimming.
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])


# --------------------------------------------------------------------------
# The local warehouse
# --------------------------------------------------------------------------
class LocalWarehouse:
    """Builds RAW -> TRANSFORMED -> ANALYTICS in memory from the CSV files."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        missing = [n for n in ("customers", "products", "orders")
                   if not (self.data_dir / f"{n}.csv").exists()]
        if missing:
            raise FileNotFoundError(
                f"Missing CSV files in {self.data_dir}: {', '.join(missing)}. "
                "Run: python scripts/generate_data.py")

        self.raw_customers = read_csv(self.data_dir / "customers.csv")
        self.raw_products = read_csv(self.data_dir / "products.csv")
        self.raw_orders = read_csv(self.data_dir / "orders.csv")
        self.loaded_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        self.rejected: list[dict] = []

        self._transform_customers()
        self._transform_products()
        self._transform_orders()
        self._build_analytics()
        self.quality_checks = self._run_quality_checks()

    # ---------------------------------------------------------------- step 05
    def _reject(self, source_table, df, key_col, source_file, content_cols):
        for row in df.to_dict("records"):
            self.rejected.append({
                "source_table": source_table,
                "record_key": to_python(row[key_col]),
                "rejection_reason": row["rejection_reason"],
                "record_content": {c: to_python(row[c]) for c in content_cols},
                "source_file": source_file,
                "load_type": "FULL",
            })

    def _transform_customers(self):
        c = self.raw_customers.copy()
        c["customer_id"] = c["customer_id"].map(strip_or_none)
        c["first_name"] = c["first_name"].map(strip_or_none)
        c["last_name"] = c["last_name"].map(strip_or_none)
        c["email"] = c["email"].map(lambda e: strip_or_none(e).lower() if strip_or_none(e) else None)
        c["city"] = c["city"].map(initcap_trim)
        c["state"] = c["state"].map(strip_or_none)
        c["row_num"] = c.groupby("customer_id", dropna=False).cumcount() + 1

        def reason(r):
            if pd.isna(r.customer_id):
                return "MISSING_CUSTOMER_ID"
            if r.row_num > 1:
                return "DUPLICATE_CUSTOMER_ID"
            if pd.isna(r.first_name) or pd.isna(r.last_name):
                return "MISSING_CUSTOMER_NAME"
            if pd.isna(r.city) or pd.isna(r.state):
                return "MISSING_LOCATION"
            if pd.isna(r.registration_date):
                return "MISSING_REGISTRATION_DATE"
            return None

        c["rejection_reason"] = c.apply(reason, axis=1)
        bad = c[c["rejection_reason"].notna()]
        self._reject("RAW.CUSTOMERS", bad, "customer_id", "customers/customers.csv",
                     ["customer_id", "first_name", "last_name", "email", "city", "state",
                      "registration_date"])

        good = c[c["rejection_reason"].isna()].copy()
        good["full_name"] = good["first_name"] + " " + good["last_name"]
        good["has_valid_email"] = good["email"].map(
            lambda e: isinstance(e, str) and bool(EMAIL_PATTERN.match(e)))
        self.customers = good.drop(columns=["row_num", "rejection_reason"]).reset_index(drop=True)

    def _transform_products(self):
        p = self.raw_products.copy()
        p["product_id"] = p["product_id"].map(strip_or_none)
        p["product_name"] = p["product_name"].map(strip_or_none)
        p["category"] = p["category"].map(strip_or_none)
        p["brand"] = p["brand"].map(lambda b: strip_or_none(b) or "Unbranded")
        p["price"] = pd.to_numeric(p["price"], errors="coerce")
        p["stock_quantity"] = pd.to_numeric(p["stock_quantity"], errors="coerce")
        p["row_num"] = p.groupby("product_id", dropna=False).cumcount() + 1

        def reason(r):
            if pd.isna(r.product_id):
                return "MISSING_PRODUCT_ID"
            if r.row_num > 1:
                return "DUPLICATE_PRODUCT_ID"
            if pd.isna(r.product_name) or pd.isna(r.category):
                return "MISSING_PRODUCT_DETAILS"
            if pd.isna(r.price) or r.price <= 0:
                return "INVALID_PRICE"
            if pd.isna(r.stock_quantity) or r.stock_quantity < 0:
                return "INVALID_STOCK_QUANTITY"
            return None

        p["rejection_reason"] = p.apply(reason, axis=1)
        self._reject("RAW.PRODUCTS", p[p["rejection_reason"].notna()], "product_id",
                     "products/products.csv",
                     ["product_id", "product_name", "category", "brand", "price", "stock_quantity"])

        good = p[p["rejection_reason"].isna()].copy()
        good["stock_quantity"] = good["stock_quantity"].astype(int)
        good["price_band"] = np.select([good["price"] < 1000, good["price"] < 10000],
                                       ["Budget", "Mid-range"], default="Premium")
        good["stock_status"] = np.select([good["stock_quantity"] == 0, good["stock_quantity"] < 50],
                                         ["Out of Stock", "Low Stock"], default="In Stock")
        self.products = good.drop(columns=["row_num", "rejection_reason"]).reset_index(drop=True)

    def _transform_orders(self):
        o = self.raw_orders.copy()
        o["order_id"] = o["order_id"].map(strip_or_none)
        o["customer_id"] = o["customer_id"].map(strip_or_none)
        o["product_id"] = o["product_id"].map(strip_or_none)
        o["quantity"] = pd.to_numeric(o["quantity"], errors="coerce")
        o["order_status"] = o["order_status"].map(initcap_trim)
        o["payment_method"] = o["payment_method"].map(strip_or_none).fillna("Unknown")
        o["total_amount"] = pd.to_numeric(o["total_amount"], errors="coerce")
        o["row_num"] = o.groupby("order_id", dropna=False).cumcount() + 1

        valid_customers = set(self.customers["customer_id"])
        prices = dict(zip(self.products["product_id"], self.products["price"]))

        def reason(r):
            if r.row_num > 1:
                return "DUPLICATE_ORDER_ID"
            if pd.isna(r.customer_id):
                return "MISSING_CUSTOMER_ID"
            if pd.isna(r.product_id):
                return "MISSING_PRODUCT_ID"
            if pd.isna(r.quantity) or r.quantity <= 0:
                return "INVALID_QUANTITY"
            if pd.isna(r.order_date):
                return "MISSING_ORDER_DATE"
            if r.order_status not in VALID_STATUSES:
                return "INVALID_ORDER_STATUS"
            if r.customer_id not in valid_customers:
                return "ORPHAN_CUSTOMER_REFERENCE"
            if r.product_id not in prices:
                return "ORPHAN_PRODUCT_REFERENCE"
            return None

        o["rejection_reason"] = o.apply(reason, axis=1)
        self._reject("RAW.ORDERS", o[o["rejection_reason"].notna()], "order_id",
                     "orders/orders.csv",
                     ["order_id", "customer_id", "product_id", "quantity", "order_date",
                      "order_status", "payment_method", "total_amount"])

        good = o[o["rejection_reason"].isna()].copy()
        good["quantity"] = good["quantity"].astype(int)
        good["unit_price"] = good["product_id"].map(prices)
        good["order_month"] = good["order_date"].str[:7] + "-01"
        good["calculated_amount"] = (good["quantity"] * good["unit_price"]).round(2)
        good["is_revenue_order"] = good["order_status"].isin(REVENUE_STATUSES)
        good["net_revenue"] = good["calculated_amount"].where(good["is_revenue_order"], 0.0)
        self.orders = good.drop(columns=["row_num", "rejection_reason"]).reset_index(drop=True)

    # ---------------------------------------------------------------- step 07
    def _build_analytics(self):
        o = self.orders
        rev = o[o["is_revenue_order"]]

        # CUSTOMER_SALES_SUMMARY
        agg = o.groupby("customer_id").agg(
            total_orders=("is_revenue_order", "sum"),
            total_spending=("net_revenue", "sum"),
            cancelled_orders=("order_status", lambda s: int((s == "Cancelled").sum())),
            returned_orders=("order_status", lambda s: int((s == "Returned").sum())),
        )
        agg["last_purchase_date"] = rev.groupby("customer_id")["order_date"].max()
        cs = self.customers.merge(agg, left_on="customer_id", right_index=True, how="left")
        for col in ("total_orders", "total_spending", "cancelled_orders", "returned_orders"):
            cs[col] = cs[col].fillna(0)
        cs["total_orders"] = cs["total_orders"].astype(int)
        cs["cancelled_orders"] = cs["cancelled_orders"].astype(int)
        cs["returned_orders"] = cs["returned_orders"].astype(int)
        cs["total_spending"] = cs["total_spending"].round(2)
        cs["average_order_value"] = (cs["total_spending"] / cs["total_orders"].replace(0, np.nan)).round(2)
        cs["customer_segment"] = np.select(
            [cs["total_spending"] >= 200000, cs["total_spending"] >= 75000,
             cs["total_spending"] >= 20000, cs["total_spending"] > 0],
            ["Platinum", "Gold", "Silver", "Bronze"], default="No Purchases")
        cs["spending_rank"] = cs["total_spending"].rank(method="min", ascending=False).astype(int)
        cs = cs.rename(columns={"full_name": "customer_name"})
        self.customer_summary = cs[[
            "customer_id", "customer_name", "email", "city", "state", "registration_date",
            "total_orders", "total_spending", "average_order_value", "last_purchase_date",
            "cancelled_orders", "returned_orders", "customer_segment", "spending_rank",
        ]].sort_values(["spending_rank", "customer_id"]).reset_index(drop=True)

        # PRODUCT_PERFORMANCE
        ps = rev.groupby("product_id").agg(order_count=("order_id", "count"),
                                           total_units_sold=("quantity", "sum"),
                                           total_revenue=("net_revenue", "sum"))
        pp = self.products.merge(ps, left_on="product_id", right_index=True, how="left")
        pp[["order_count", "total_units_sold", "total_revenue"]] = \
            pp[["order_count", "total_units_sold", "total_revenue"]].fillna(0)
        pp["order_count"] = pp["order_count"].astype(int)
        pp["total_units_sold"] = pp["total_units_sold"].astype(int)
        pp["total_revenue"] = pp["total_revenue"].round(2)
        pp["product_rank"] = pp["total_revenue"].rank(method="min", ascending=False).astype(int)
        pp["category_rank"] = pp.groupby("category")["total_revenue"] \
            .rank(method="min", ascending=False).astype(int)
        total = pp["total_revenue"].sum()
        pp["revenue_share_pct"] = (100 * pp["total_revenue"] / total).round(2) if total else 0.0
        self.product_performance = pp[[
            "product_id", "product_name", "category", "brand", "price", "price_band",
            "stock_quantity", "stock_status", "order_count", "total_units_sold",
            "total_revenue", "product_rank", "category_rank", "revenue_share_pct",
        ]].sort_values(["product_rank", "product_id"]).reset_index(drop=True)

        # MONTHLY_SALES
        ms = rev.groupby("order_month").agg(total_orders=("order_id", "count"),
                                            total_revenue=("net_revenue", "sum"),
                                            average_order_value=("net_revenue", "mean"),
                                            unique_customers=("customer_id", "nunique"))
        ms = ms.sort_index().reset_index().rename(columns={"order_month": "month"})
        ms["month_label"] = ms["month"].str[:7]
        ms["total_revenue"] = ms["total_revenue"].round(2)
        ms["average_order_value"] = ms["average_order_value"].round(2)
        prev = ms["total_revenue"].shift(1)
        ms["revenue_growth_pct"] = (100 * (ms["total_revenue"] - prev) / prev).round(2)
        self.monthly_sales = ms[["month", "month_label", "total_orders", "total_revenue",
                                 "average_order_value", "unique_customers", "revenue_growth_pct"]]

    # ---------------------------------------------------------------- step 06
    def _run_quality_checks(self) -> list[dict]:
        ro, rp, rc = self.raw_orders, self.raw_products, self.raw_customers
        qty = pd.to_numeric(ro["quantity"], errors="coerce")
        price = pd.to_numeric(rp["price"], errors="coerce")
        status_raw = ro["order_status"]
        status_norm = status_raw.map(initcap_trim)
        cust_ids = set(rc["customer_id"].map(strip_or_none).dropna())
        prod_ids = set(rp["product_id"].map(strip_or_none).dropna())
        o_cust = ro["customer_id"].map(strip_or_none)
        o_prod = ro["product_id"].map(strip_or_none)
        joined = ro.assign(q=qty, pid=o_prod).merge(
            rp.assign(price_num=price, pid=rp["product_id"]), on="pid", how="inner")
        mismatch = int(((joined["total_amount"].astype(float)
                         - joined["q"] * joined["price_num"]).abs() > 0.01).sum())
        dates = pd.to_datetime(ro["order_date"], errors="coerce")
        city_raw = rc["city"].fillna("")
        t = self.orders
        n_rej = lambda table: sum(1 for r in self.rejected if r["source_table"] == table)

        checks = [
            # layer, table, check, severity, checked, failed, action
            ("RAW", "RAW.ORDERS", "DUPLICATE_ORDER_ID", "ERROR", len(ro),
             len(ro) - ro["order_id"].nunique(), "First copy kept, extra copies rejected"),
            ("RAW", "RAW.ORDERS", "MISSING_CUSTOMER_ID", "ERROR", len(ro), int(o_cust.isna().sum()), "Rejected"),
            ("RAW", "RAW.ORDERS", "MISSING_PRODUCT_ID", "ERROR", len(ro), int(o_prod.isna().sum()), "Rejected"),
            ("RAW", "RAW.ORDERS", "INVALID_QUANTITY", "ERROR", len(ro),
             int((qty.isna() | (qty <= 0)).sum()), "Rejected"),
            ("RAW", "RAW.ORDERS", "INVALID_ORDER_STATUS", "ERROR", len(ro),
             int((~status_norm.isin(VALID_STATUSES)).sum()), "Rejected"),
            ("RAW", "RAW.ORDERS", "ORPHAN_CUSTOMER_REFERENCE", "ERROR", len(ro),
             int((o_cust.notna() & ~o_cust.isin(cust_ids)).sum()), "Rejected"),
            ("RAW", "RAW.ORDERS", "ORPHAN_PRODUCT_REFERENCE", "ERROR", len(ro),
             int((o_prod.notna() & ~o_prod.isin(prod_ids)).sum()), "Rejected"),
            ("RAW", "RAW.ORDERS", "TOTAL_AMOUNT_MISMATCH", "WARNING", len(joined), mismatch,
             "Revenue is always recalculated as quantity x price"),
            ("RAW", "RAW.ORDERS", "FUTURE_ORDER_DATE", "ERROR", len(ro),
             int((dates > pd.Timestamp.now()).sum()), "Would be rejected"),
            ("RAW", "RAW.ORDERS", "NON_STANDARD_STATUS_FORMAT", "WARNING", len(ro),
             int((status_raw.notna() & (status_raw != status_norm) & status_norm.isin(VALID_STATUSES)).sum()),
             "Cleansed with INITCAP(TRIM())"),
            ("RAW", "RAW.ORDERS", "MISSING_PAYMENT_METHOD", "WARNING", len(ro),
             int(ro["payment_method"].map(strip_or_none).isna().sum()), "Cleansed: replaced with Unknown"),
            ("RAW", "RAW.PRODUCTS", "INVALID_PRICE", "ERROR", len(rp),
             int((price.isna() | (price <= 0)).sum()), "Rejected"),
            ("RAW", "RAW.PRODUCTS", "DUPLICATE_PRODUCT_ID", "ERROR", len(rp),
             len(rp) - rp["product_id"].nunique(), "First copy kept, extra copies rejected"),
            ("RAW", "RAW.CUSTOMERS", "DUPLICATE_CUSTOMER_ID", "ERROR", len(rc),
             len(rc) - rc["customer_id"].nunique(), "First copy kept, extra copies rejected"),
            ("RAW", "RAW.CUSTOMERS", "MISSING_EMAIL", "WARNING", len(rc),
             int(rc["email"].map(strip_or_none).isna().sum()), "Kept; has_valid_email = FALSE"),
            ("RAW", "RAW.CUSTOMERS", "NON_STANDARD_CITY_FORMAT", "WARNING", len(rc),
             int((city_raw != city_raw.map(lambda v: initcap_trim(v) or "")).sum()),
             "Cleansed with INITCAP(TRIM())"),
            ("TRANSFORMED", "TRANSFORMED.ORDERS", "DUPLICATE_ORDER_ID", "ERROR", len(t),
             len(t) - t["order_id"].nunique(), "None needed"),
            ("TRANSFORMED", "TRANSFORMED.ORDERS", "ORPHAN_CUSTOMER_REFERENCE", "ERROR", len(t),
             int((~t["customer_id"].isin(self.customers["customer_id"])).sum()), "None needed"),
            ("TRANSFORMED", "TRANSFORMED.ORDERS", "ORPHAN_PRODUCT_REFERENCE", "ERROR", len(t),
             int((~t["product_id"].isin(self.products["product_id"])).sum()), "None needed"),
            ("TRANSFORMED", "TRANSFORMED.ORDERS", "INVALID_QUANTITY", "ERROR", len(t),
             int((t["quantity"] <= 0).sum()), "None needed"),
            ("TRANSFORMED", "TRANSFORMED.ORDERS", "INVALID_ORDER_STATUS", "ERROR", len(t),
             int((~t["order_status"].isin(VALID_STATUSES)).sum()), "None needed"),
            ("TRANSFORMED", "TRANSFORMED.ORDERS", "REVENUE_ON_CANCELLED_OR_RETURNED", "ERROR", len(t),
             int((t["order_status"].isin(["Cancelled", "Returned"]) & (t["net_revenue"] != 0)).sum()),
             "None needed"),
            ("TRANSFORMED", "TRANSFORMED.ORDERS", "REVENUE_CALCULATION", "ERROR", len(t),
             int(((t["calculated_amount"] - (t["quantity"] * t["unit_price"]).round(2)).abs() > 0.001).sum()),
             "None needed"),
            ("TRANSFORMED", "TRANSFORMED.PRODUCTS", "INVALID_PRICE", "ERROR", len(self.products),
             int((self.products["price"] <= 0).sum()), "None needed"),
            ("RECONCILIATION", "RAW.ORDERS", "ROW_COUNT_RECONCILIATION", "ERROR", len(ro),
             abs(len(ro) - len(t) - n_rej("RAW.ORDERS")), "None needed"),
            ("RECONCILIATION", "RAW.PRODUCTS", "ROW_COUNT_RECONCILIATION", "ERROR", len(rp),
             abs(len(rp) - len(self.products) - n_rej("RAW.PRODUCTS")), "None needed"),
            ("RECONCILIATION", "RAW.CUSTOMERS", "ROW_COUNT_RECONCILIATION", "ERROR", len(rc),
             abs(len(rc) - len(self.customers) - n_rej("RAW.CUSTOMERS")), "None needed"),
        ]
        out = []
        for layer, table, name, severity, checked, failed, action in checks:
            failed = int(failed)
            status = "PASS" if failed == 0 else ("FAIL" if severity == "ERROR" else "WARN")
            out.append({
                "layer": layer, "table_name": table, "check_name": name, "severity": severity,
                "records_checked": int(checked), "failed_records": failed,
                "failure_pct": round(100 * failed / checked, 2) if checked else None,
                "status": status, "action_taken": action,
            })
        return out
