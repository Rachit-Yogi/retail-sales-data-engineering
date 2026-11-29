"""
datasource.py
=============
The web app never talks to Snowflake or Pandas directly - it talks to a
"data source" object. Two implementations share the same methods and return
the same JSON shapes:

    SnowflakeDataSource  live mode: SQL queries against RETAIL_DB
                         (ANALYTICS and TRANSFORMED schemas built by sql/05-07)
    DemoDataSource       demo mode: the same rules applied to data/*.csv in
                         Pandas (see local_pipeline.py) - no account needed

Which one is used is decided by the DATA_SOURCE environment variable:
    auto (default)  Snowflake if credentials are configured and the
                    connection works, otherwise demo mode
    snowflake       always Snowflake (fail if it cannot connect)
    demo            always demo mode

This is the "adapter" / "repository" pattern: the API layer does not care
where data comes from, which makes it easy to test and to swap databases.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd

from .local_pipeline import LocalWarehouse, records, to_python

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DB = os.getenv("SNOWFLAKE_DATABASE", "RETAIL_DB")

# Sort options are whitelisted - user input is never pasted into SQL.
PRODUCT_SORTS = {
    "rank": ("product_rank", True),
    "revenue": ("total_revenue", False),
    "units": ("total_units_sold", False),
    "price": ("price", False),
    "name": ("product_name", True),
}
SEGMENTS = ["Platinum", "Gold", "Silver", "Bronze", "No Purchases"]


class DataSourceError(Exception):
    """Raised when the data source cannot answer (e.g. Snowflake is down)."""


def _clean(value):
    """Make Snowflake values JSON-friendly."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return to_python(value)


# ==========================================================================
# DEMO MODE
# ==========================================================================
class DemoDataSource:
    mode = "demo"

    def __init__(self, data_dir: Path = DATA_DIR, reason: str | None = None):
        self.wh = LocalWarehouse(data_dir)
        self.reason = reason or "DATA_SOURCE=demo"

    def health(self) -> dict:
        return {"status": "ok", "mode": self.mode, "reason": self.reason,
                "data_as_of": self.wh.loaded_at,
                "source": "Local CSV files in data/ processed with the same rules as the SQL"}

    def kpis(self) -> dict:
        o = self.wh.orders
        completed = int(o["is_revenue_order"].sum())
        revenue = round(float(o["net_revenue"].sum()), 2)
        return {
            "total_orders": len(o),
            "completed_orders": completed,
            "cancelled_orders": int((o["order_status"] == "Cancelled").sum()),
            "returned_orders": int((o["order_status"] == "Returned").sum()),
            "total_revenue": revenue,
            "average_order_value": round(revenue / completed, 2) if completed else None,
            "cancellation_rate_pct": round(100 * float((o["order_status"] == "Cancelled").mean()), 2),
            "customers": len(self.wh.customers),
            "buying_customers": int(o.loc[o["is_revenue_order"], "customer_id"].nunique()),
            "products": len(self.wh.products),
        }

    def monthly_sales(self) -> list[dict]:
        return records(self.wh.monthly_sales)

    def products(self, category=None, sort="rank", limit=100) -> list[dict]:
        df = self.wh.product_performance
        if category:
            df = df[df["category"] == category]
        col, asc = PRODUCT_SORTS[sort]
        return records(df.sort_values([col, "product_id"], ascending=[asc, True]).head(limit))

    def categories(self) -> list[dict]:
        o = self.wh.orders.merge(self.wh.products[["product_id", "category"]], on="product_id")
        g = o.groupby("category").agg(
            all_orders=("order_id", "count"),
            completed_orders=("is_revenue_order", "sum"),
            units_sold=("quantity", lambda q: int(q[o.loc[q.index, "is_revenue_order"]].sum())),
            revenue=("net_revenue", "sum"),
            lost=("is_revenue_order", lambda s: int((~s).sum())),
        ).reset_index()
        g["revenue"] = g["revenue"].round(2)
        g["lost_order_pct"] = (100 * g["lost"] / g["all_orders"]).round(2)
        g = g.drop(columns="lost").sort_values("revenue", ascending=False)
        return records(g)

    def customers(self, search=None, segment=None, page=1, page_size=25) -> dict:
        df = self.wh.customer_summary
        if segment:
            df = df[df["customer_segment"] == segment]
        if search:
            s = search.lower()
            df = df[df["customer_id"].str.lower().str.contains(s, regex=False)
                    | df["customer_name"].str.lower().str.contains(s, regex=False)
                    | df["city"].str.lower().str.contains(s, regex=False)]
        total = len(df)
        start = (page - 1) * page_size
        items = df.iloc[start:start + page_size].drop(columns=["email", "registration_date"])
        return {"total": total, "page": page, "page_size": page_size, "items": records(items)}

    def customer_detail(self, customer_id: str) -> dict | None:
        cs = self.wh.customer_summary
        row = cs[cs["customer_id"] == customer_id]
        if row.empty:
            return None
        orders = self.wh.orders[self.wh.orders["customer_id"] == customer_id] \
            .merge(self.wh.products[["product_id", "product_name", "category"]], on="product_id") \
            .sort_values(["order_date", "order_id"], ascending=False).head(20)
        return {"customer": records(row)[0],
                "recent_orders": records(orders[["order_id", "order_date", "product_name", "category",
                                                 "quantity", "order_status", "payment_method",
                                                 "net_revenue"]])}

    def segments(self) -> list[dict]:
        cs = self.wh.customer_summary
        g = cs.groupby("customer_segment").agg(customers=("customer_id", "count"),
                                               segment_revenue=("total_spending", "sum"))
        g = g.reindex(SEGMENTS).dropna().reset_index()
        total = g["segment_revenue"].sum()
        g["segment_revenue"] = g["segment_revenue"].round(2)
        g["pct_of_revenue"] = (100 * g["segment_revenue"] / total).round(2)
        g["customers"] = g["customers"].astype(int)
        return records(g)

    def payment_methods(self) -> list[dict]:
        rev = self.wh.orders[self.wh.orders["is_revenue_order"]]
        g = rev.groupby("payment_method").agg(orders=("order_id", "count"),
                                              revenue=("net_revenue", "sum")).reset_index()
        g["pct_of_orders"] = (100 * g["orders"] / g["orders"].sum()).round(2)
        g["revenue"] = g["revenue"].round(2)
        return records(g.sort_values("orders", ascending=False))

    def cities(self, limit=10) -> list[dict]:
        rev = self.wh.orders[self.wh.orders["is_revenue_order"]] \
            .merge(self.wh.customers[["customer_id", "city", "state"]], on="customer_id")
        g = rev.groupby(["city", "state"]).agg(buying_customers=("customer_id", "nunique"),
                                               revenue=("net_revenue", "sum")).reset_index()
        g["revenue"] = g["revenue"].round(2)
        return records(g.sort_values("revenue", ascending=False).head(limit))

    def data_quality(self) -> dict:
        checks = self.wh.quality_checks
        return {"run_timestamp": self.wh.loaded_at, "checks": checks,
                "summary": {s.lower(): sum(c["status"] == s for c in checks)
                            for s in ("PASS", "WARN", "FAIL")}}

    def rejected(self, reason=None, limit=100) -> dict:
        rows = self.wh.rejected
        reasons = pd.Series([r["rejection_reason"] for r in rows]).value_counts()
        if reason:
            rows = [r for r in rows if r["rejection_reason"] == reason]
        return {"total": len(rows), "items": rows[:limit],
                "reasons": [{"rejection_reason": k, "count": int(v)} for k, v in reasons.sort_index().items()]}

    def pipeline(self) -> list[dict]:
        out = []
        for entity, raw, clean in (("CUSTOMERS", self.wh.raw_customers, self.wh.customers),
                                   ("PRODUCTS", self.wh.raw_products, self.wh.products),
                                   ("ORDERS", self.wh.raw_orders, self.wh.orders)):
            rej = sum(1 for r in self.wh.rejected if r["source_table"] == f"RAW.{entity}")
            out.append({"entity": entity, "raw_rows": len(raw), "transformed_rows": len(clean),
                        "rejected_rows": rej, "balanced": len(raw) == len(clean) + rej})
        return out

    def filters(self) -> dict:
        return {"categories": sorted(self.wh.products["category"].unique().tolist()),
                "segments": SEGMENTS,
                "product_sorts": list(PRODUCT_SORTS)}


# ==========================================================================
# LIVE MODE (Snowflake)
# ==========================================================================
class SnowflakeDataSource:
    mode = "snowflake"
    CACHE_SECONDS = int(os.getenv("CACHE_SECONDS", "60"))

    def __init__(self):
        try:
            import snowflake.connector  # noqa: F401
        except ImportError as exc:
            raise DataSourceError("snowflake-connector-python is not installed") from exc
        self._lock = threading.Lock()
        self._cache: dict = {}
        self._conn = None
        self._connect()

    # ---- connection -------------------------------------------------------
    @staticmethod
    def _params() -> dict:
        try:
            from dotenv import load_dotenv
            load_dotenv(PROJECT_ROOT / ".env")
        except ImportError:
            pass
        account, user = os.getenv("SNOWFLAKE_ACCOUNT"), os.getenv("SNOWFLAKE_USER")
        if not account or not user:
            raise DataSourceError("SNOWFLAKE_ACCOUNT / SNOWFLAKE_USER not set in .env")
        params = {"account": account.strip(), "user": user.strip(),
                  "role": os.getenv("SNOWFLAKE_ROLE", "SYSADMIN"),
                  "warehouse": os.getenv("SNOWFLAKE_WAREHOUSE", "RETAIL_WH"),
                  "database": DB, "login_timeout": 20,
                  "client_session_keep_alive": True,
                  "application": "retail-sales-dashboard"}
        key_file = os.getenv("SNOWFLAKE_PRIVATE_KEY_FILE")
        if key_file:
            params.update(authenticator="SNOWFLAKE_JWT", private_key_file=key_file)
            if os.getenv("SNOWFLAKE_PRIVATE_KEY_FILE_PWD"):
                params["private_key_file_pwd"] = os.environ["SNOWFLAKE_PRIVATE_KEY_FILE_PWD"]
        elif os.getenv("SNOWFLAKE_PASSWORD"):
            params["password"] = os.environ["SNOWFLAKE_PASSWORD"]
        else:
            raise DataSourceError("Set SNOWFLAKE_PASSWORD or SNOWFLAKE_PRIVATE_KEY_FILE in .env "
                                  "(an MFA passcode expires too quickly for a web server)")
        return params

    def _connect(self):
        import snowflake.connector
        try:
            self._conn = snowflake.connector.connect(**self._params())
        except snowflake.connector.errors.Error as exc:
            raise DataSourceError(f"Could not connect to Snowflake: {exc}") from exc

    def _query(self, sql: str, params: dict | None = None) -> list[dict]:
        """Run a parameterised query; results are cached for CACHE_SECONDS."""
        import snowflake.connector
        key = (sql, tuple(sorted((params or {}).items())))
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < self.CACHE_SECONDS:
            return hit[1]
        with self._lock:
            for attempt in (1, 2):                      # reconnect once if the session expired
                try:
                    if self._conn is None or self._conn.is_closed():
                        self._connect()
                    cur = self._conn.cursor(snowflake.connector.DictCursor)
                    try:
                        cur.execute(sql, params or {})
                        rows = [{k.lower(): _clean(v) for k, v in r.items()} for r in cur.fetchall()]
                    finally:
                        cur.close()
                    break
                except snowflake.connector.errors.ProgrammingError as exc:
                    raise DataSourceError(f"Query failed: {exc.msg}") from exc
                except snowflake.connector.errors.Error as exc:
                    self._conn = None
                    if attempt == 2:
                        raise DataSourceError(f"Snowflake error: {exc}") from exc
        self._cache[key] = (time.time(), rows)
        return rows

    # ---- API methods (same shapes as DemoDataSource) ----------------------
    def health(self) -> dict:
        r = self._query(f"SELECT MAX(_transformed_at) AS data_as_of, CURRENT_ACCOUNT() AS account "
                        f"FROM {DB}.TRANSFORMED.ORDERS")[0]
        return {"status": "ok", "mode": self.mode, "reason": "Connected to Snowflake",
                "data_as_of": r["data_as_of"], "source": f"Snowflake {DB} (account {r['account']})"}

    def kpis(self) -> dict:
        return self._query(f"""
            SELECT COUNT(*)                                   AS total_orders,
                   COUNT_IF(is_revenue_order)                 AS completed_orders,
                   COUNT_IF(order_status = 'Cancelled')       AS cancelled_orders,
                   COUNT_IF(order_status = 'Returned')        AS returned_orders,
                   SUM(net_revenue)                           AS total_revenue,
                   ROUND(SUM(net_revenue) / NULLIF(COUNT_IF(is_revenue_order), 0), 2) AS average_order_value,
                   ROUND(100 * COUNT_IF(order_status = 'Cancelled') / COUNT(*), 2)     AS cancellation_rate_pct,
                   (SELECT COUNT(*) FROM {DB}.TRANSFORMED.CUSTOMERS)                   AS customers,
                   COUNT(DISTINCT IFF(is_revenue_order, customer_id, NULL))           AS buying_customers,
                   (SELECT COUNT(*) FROM {DB}.TRANSFORMED.PRODUCTS)                    AS products
            FROM {DB}.TRANSFORMED.ORDERS""")[0]

    def monthly_sales(self) -> list[dict]:
        return self._query(f"""
            SELECT month, month_label, total_orders, total_revenue, average_order_value,
                   unique_customers, revenue_growth_pct
            FROM {DB}.ANALYTICS.MONTHLY_SALES ORDER BY month""")

    def products(self, category=None, sort="rank", limit=100) -> list[dict]:
        col, asc = PRODUCT_SORTS[sort]                  # whitelisted column name
        return self._query(f"""
            SELECT p.product_id, p.product_name, p.category, p.brand, p.price, p.price_band,
                   t.stock_quantity, t.stock_status, p.order_count, p.total_units_sold,
                   p.total_revenue, p.product_rank, p.category_rank, p.revenue_share_pct
            FROM {DB}.ANALYTICS.PRODUCT_PERFORMANCE p
            JOIN {DB}.TRANSFORMED.PRODUCTS t ON p.product_id = t.product_id
            WHERE (%(category)s IS NULL OR p.category = %(category)s)
            ORDER BY p.{col} {'ASC' if asc else 'DESC'}, p.product_id
            LIMIT %(limit)s""", {"category": category, "limit": int(limit)})

    def categories(self) -> list[dict]:
        return self._query(f"""
            SELECT p.category,
                   COUNT(*)                                           AS all_orders,
                   COUNT_IF(o.is_revenue_order)                       AS completed_orders,
                   SUM(IFF(o.is_revenue_order, o.quantity, 0))        AS units_sold,
                   SUM(o.net_revenue)                                 AS revenue,
                   ROUND(100 * COUNT_IF(NOT o.is_revenue_order) / COUNT(*), 2) AS lost_order_pct
            FROM {DB}.TRANSFORMED.ORDERS o
            JOIN {DB}.TRANSFORMED.PRODUCTS p ON o.product_id = p.product_id
            GROUP BY p.category ORDER BY revenue DESC""")

    def customers(self, search=None, segment=None, page=1, page_size=25) -> dict:
        where = """WHERE (%(segment)s IS NULL OR customer_segment = %(segment)s)
                     AND (%(search)s IS NULL OR customer_id ILIKE %(like)s
                          OR customer_name ILIKE %(like)s OR city ILIKE %(like)s)"""
        params = {"segment": segment, "search": search,
                  "like": f"%{search}%" if search else None}
        total = self._query(f"SELECT COUNT(*) AS n FROM {DB}.ANALYTICS.CUSTOMER_SALES_SUMMARY {where}",
                            params)[0]["n"]
        items = self._query(f"""
            SELECT customer_id, customer_name, city, state, total_orders, total_spending,
                   average_order_value, last_purchase_date, cancelled_orders, returned_orders,
                   customer_segment, spending_rank
            FROM {DB}.ANALYTICS.CUSTOMER_SALES_SUMMARY {where}
            ORDER BY spending_rank, customer_id
            LIMIT %(limit)s OFFSET %(offset)s""",
            {**params, "limit": int(page_size), "offset": int((page - 1) * page_size)})
        return {"total": total, "page": page, "page_size": page_size, "items": items}

    def customer_detail(self, customer_id: str) -> dict | None:
        rows = self._query(f"""
            SELECT s.customer_id, s.customer_name, c.email, s.city, s.state, c.registration_date,
                   s.total_orders, s.total_spending, s.average_order_value, s.last_purchase_date,
                   s.cancelled_orders, s.returned_orders, s.customer_segment, s.spending_rank
            FROM {DB}.ANALYTICS.CUSTOMER_SALES_SUMMARY s
            JOIN {DB}.TRANSFORMED.CUSTOMERS c ON s.customer_id = c.customer_id
            WHERE s.customer_id = %(id)s""", {"id": customer_id})
        if not rows:
            return None
        orders = self._query(f"""
            SELECT o.order_id, o.order_date, p.product_name, p.category, o.quantity,
                   o.order_status, o.payment_method, o.net_revenue
            FROM {DB}.TRANSFORMED.ORDERS o
            JOIN {DB}.TRANSFORMED.PRODUCTS p ON o.product_id = p.product_id
            WHERE o.customer_id = %(id)s
            ORDER BY o.order_date DESC, o.order_id DESC LIMIT 20""", {"id": customer_id})
        return {"customer": rows[0], "recent_orders": orders}

    def segments(self) -> list[dict]:
        rows = self._query(f"""
            SELECT customer_segment, COUNT(*) AS customers, SUM(total_spending) AS segment_revenue,
                   ROUND(100 * SUM(total_spending) / SUM(SUM(total_spending)) OVER (), 2) AS pct_of_revenue
            FROM {DB}.ANALYTICS.CUSTOMER_SALES_SUMMARY GROUP BY customer_segment""")
        order = {s: i for i, s in enumerate(SEGMENTS)}
        return sorted(rows, key=lambda r: order.get(r["customer_segment"], 99))

    def payment_methods(self) -> list[dict]:
        return self._query(f"""
            SELECT payment_method, COUNT(*) AS orders, SUM(net_revenue) AS revenue,
                   ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_orders
            FROM {DB}.TRANSFORMED.ORDERS WHERE is_revenue_order
            GROUP BY payment_method ORDER BY orders DESC""")

    def cities(self, limit=10) -> list[dict]:
        return self._query(f"""
            SELECT c.city, c.state, COUNT(DISTINCT o.customer_id) AS buying_customers,
                   SUM(o.net_revenue) AS revenue
            FROM {DB}.TRANSFORMED.ORDERS o
            JOIN {DB}.TRANSFORMED.CUSTOMERS c ON o.customer_id = c.customer_id
            WHERE o.is_revenue_order
            GROUP BY c.city, c.state ORDER BY revenue DESC LIMIT %(limit)s""", {"limit": int(limit)})

    def data_quality(self) -> dict:
        checks = self._query(f"""
            SELECT run_timestamp, layer, table_name, check_name, severity, records_checked,
                   failed_records, failure_pct, status, action_taken
            FROM {DB}.TRANSFORMED.DATA_QUALITY_REPORT
            WHERE run_timestamp = (SELECT MAX(run_timestamp) FROM {DB}.TRANSFORMED.DATA_QUALITY_REPORT)
            ORDER BY CASE layer WHEN 'RAW' THEN 1 WHEN 'TRANSFORMED' THEN 2 ELSE 3 END, check_id""")
        run_ts = checks[0].pop("run_timestamp") if checks else None
        for c in checks:
            c.pop("run_timestamp", None)
        return {"run_timestamp": run_ts, "checks": checks,
                "summary": {s.lower(): sum(c["status"] == s for c in checks)
                            for s in ("PASS", "WARN", "FAIL")}}

    def rejected(self, reason=None, limit=100) -> dict:
        import json
        items = self._query(f"""
            SELECT source_table, record_key, rejection_reason, TO_JSON(record_content) AS record_content,
                   source_file, load_type
            FROM {DB}.TRANSFORMED.REJECTED_RECORDS
            WHERE (%(reason)s IS NULL OR rejection_reason = %(reason)s)
            ORDER BY source_table, rejection_reason, record_key
            LIMIT %(limit)s""", {"reason": reason, "limit": int(limit)})
        for i in items:
            i["record_content"] = json.loads(i["record_content"]) if i["record_content"] else None
        total = self._query(f"""SELECT COUNT(*) AS n FROM {DB}.TRANSFORMED.REJECTED_RECORDS
                                WHERE (%(reason)s IS NULL OR rejection_reason = %(reason)s)""",
                            {"reason": reason})[0]["n"]
        reasons = self._query(f"""SELECT rejection_reason, COUNT(*) AS count
                                  FROM {DB}.TRANSFORMED.REJECTED_RECORDS
                                  GROUP BY rejection_reason ORDER BY rejection_reason""")
        return {"total": total, "items": items, "reasons": reasons}

    def pipeline(self) -> list[dict]:
        rows = []
        for entity in ("CUSTOMERS", "PRODUCTS", "ORDERS"):
            extra = " WHERE _load_type = 'FULL'" if entity == "ORDERS" else ""
            r = self._query(f"""
                SELECT (SELECT COUNT(*) FROM {DB}.RAW.{entity})             AS raw_rows,
                       (SELECT COUNT(*) FROM {DB}.TRANSFORMED.{entity}{extra}) AS transformed_rows,
                       (SELECT COUNT(*) FROM {DB}.TRANSFORMED.REJECTED_RECORDS
                         WHERE source_table = 'RAW.{entity}' AND load_type = 'FULL') AS rejected_rows""")[0]
            r["entity"] = entity
            r["balanced"] = r["raw_rows"] == r["transformed_rows"] + r["rejected_rows"]
            rows.append({"entity": entity, **{k: r[k] for k in
                         ("raw_rows", "transformed_rows", "rejected_rows", "balanced")}})
        return rows

    def filters(self) -> dict:
        cats = self._query(f"SELECT DISTINCT category FROM {DB}.TRANSFORMED.PRODUCTS ORDER BY category")
        return {"categories": [c["category"] for c in cats], "segments": SEGMENTS,
                "product_sorts": list(PRODUCT_SORTS)}


# ==========================================================================
# Factory
# ==========================================================================
def create_data_source(choice: str | None = None, data_dir: Path = DATA_DIR):
    """Pick the data source according to DATA_SOURCE (auto | snowflake | demo)."""
    try:                                   # read .env first so DATA_SOURCE/PORT there are honoured
        from dotenv import load_dotenv     # (real environment variables still win)
        load_dotenv(PROJECT_ROOT / ".env")
    except ImportError:
        pass
    choice = (choice or os.getenv("DATA_SOURCE", "auto")).strip().lower()
    if choice not in {"auto", "snowflake", "demo"}:
        raise ValueError(f"DATA_SOURCE must be auto, snowflake or demo (got '{choice}')")
    if choice == "demo":
        return DemoDataSource(data_dir)
    try:
        return SnowflakeDataSource()
    except DataSourceError as exc:
        if choice == "snowflake":
            raise
        return DemoDataSource(data_dir, reason=f"Snowflake unavailable, using demo mode: {exc}")
