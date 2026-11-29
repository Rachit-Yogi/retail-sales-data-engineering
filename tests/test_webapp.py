"""
Automated tests for the web application (demo mode - no Snowflake needed).

Run from the project root:
    python -m pytest -v

The expected numbers are the same ones the Snowflake SQL produces for the
shipped CSV files (see README "Sample analytical outputs"), so these tests also
prove that the demo data source applies the same business rules as the SQL.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from webapp.app import create_app                      # noqa: E402
from webapp.datasource import DemoDataSource, create_data_source  # noqa: E402


@pytest.fixture(scope="session")
def client():
    app = create_app(DemoDataSource(ROOT / "data"))
    app.config["TESTING"] = True
    return app.test_client()


# ---------------------------------------------------------------- pages / meta
def test_dashboard_page_loads(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"ShopKart Analytics" in r.data


def test_health_reports_demo_mode(client):
    body = client.get("/api/health").get_json()
    assert body["status"] == "ok"
    assert body["mode"] == "demo"


def test_factory_demo_choice_and_invalid_choice():
    assert create_data_source("demo", ROOT / "data").mode == "demo"
    with pytest.raises(ValueError):
        create_data_source("oracle", ROOT / "data")


# ---------------------------------------------------------------- business numbers
def test_kpis_match_sql_results(client):
    k = client.get("/api/kpis").get_json()
    assert k["total_orders"] == 9955            # clean orders
    assert k["completed_orders"] == 8026        # Delivered + Shipped + Processing
    assert k["cancelled_orders"] == 1154
    assert k["returned_orders"] == 775
    assert k["total_revenue"] == pytest.approx(54_748_380.00)
    assert k["average_order_value"] == pytest.approx(6821.38)
    assert k["customers"] == 1000
    assert k["products"] == 98


def test_monthly_sales_has_12_months_and_sums_to_total(client):
    months = client.get("/api/monthly-sales").get_json()
    assert len(months) == 12
    assert months[0]["month_label"] == "2025-01"
    assert months[0]["total_orders"] == 555
    assert months[0]["revenue_growth_pct"] is None          # no previous month
    assert sum(m["total_revenue"] for m in months) == pytest.approx(54_748_380.00)
    peak = max(months, key=lambda m: m["total_revenue"])
    assert peak["month_label"] == "2025-11"


def test_categories_sum_to_total_revenue(client):
    cats = client.get("/api/categories").get_json()
    assert len(cats) == 8
    assert cats[0]["category"] == "Electronics"
    assert sum(c["revenue"] for c in cats) == pytest.approx(54_748_380.00)


def test_segments(client):
    seg = {s["customer_segment"]: s["customers"] for s in client.get("/api/segments").get_json()}
    assert seg == {"Platinum": 66, "Gold": 158, "Silver": 268, "Bronze": 409, "No Purchases": 99}


# ---------------------------------------------------------------- products
def test_products_default_rank_order(client):
    rows = client.get("/api/products?limit=3").get_json()
    assert [r["product_rank"] for r in rows] == [1, 2, 3]
    assert rows[0]["product_name"] == "Dell Laptop Air"


def test_products_category_filter(client):
    rows = client.get("/api/products?category=Books").get_json()
    assert rows and all(r["category"] == "Books" for r in rows)


def test_products_rejects_bad_parameters(client):
    assert client.get("/api/products?sort=DROP TABLE").status_code == 400
    assert client.get("/api/products?category=Cars").status_code == 400
    assert client.get("/api/products?limit=0").status_code == 400
    assert client.get("/api/products?limit=abc").status_code == 400


# ---------------------------------------------------------------- customers
def test_customers_pagination(client):
    body = client.get("/api/customers?page=2&page_size=10").get_json()
    assert body["total"] == 1000
    assert len(body["items"]) == 10
    assert body["items"][0]["spending_rank"] >= 10


def test_customers_search_and_segment(client):
    body = client.get("/api/customers?search=pune&segment=Platinum").get_json()
    assert body["total"] > 0
    assert all(i["customer_segment"] == "Platinum" for i in body["items"])
    assert all("pune" in (i["city"] + i["customer_name"] + i["customer_id"]).lower() for i in body["items"])


def test_customer_detail_and_not_found(client):
    body = client.get("/api/customers/C0148").get_json()
    assert body["customer"]["customer_id"] == "C0148"
    assert len(body["recent_orders"]) <= 20
    assert client.get("/api/customers/C9999").status_code == 404


def test_customers_rejects_bad_parameters(client):
    assert client.get("/api/customers?segment=Diamond").status_code == 400
    assert client.get("/api/customers?page_size=1000").status_code == 400


# ---------------------------------------------------------------- data quality
def test_pipeline_is_balanced(client):
    rows = {r["entity"]: r for r in client.get("/api/pipeline").get_json()}
    assert rows["ORDERS"]["raw_rows"] == 10000
    assert rows["ORDERS"]["transformed_rows"] == 9955
    assert rows["ORDERS"]["rejected_rows"] == 45
    assert rows["PRODUCTS"]["rejected_rows"] == 2
    assert all(r["balanced"] for r in rows.values())


def test_data_quality_report(client):
    dq = client.get("/api/data-quality").get_json()
    assert len(dq["checks"]) == 27
    assert dq["summary"] == {"pass": 15, "warn": 4, "fail": 8}
    clean_layer = [c for c in dq["checks"] if c["layer"] in ("TRANSFORMED", "RECONCILIATION")]
    assert all(c["status"] == "PASS" for c in clean_layer)        # the quality gate
    dup = next(c for c in dq["checks"] if c["layer"] == "RAW" and c["check_name"] == "DUPLICATE_ORDER_ID")
    assert dup["failed_records"] == 15


def test_rejected_records(client):
    body = client.get("/api/rejected-records").get_json()
    assert body["total"] == 47
    reasons = {r["rejection_reason"]: r["count"] for r in body["reasons"]}
    assert reasons["DUPLICATE_ORDER_ID"] == 15
    assert reasons["INVALID_PRICE"] == 2
    one = client.get("/api/rejected-records?reason=INVALID_PRICE").get_json()
    assert {i["record_key"] for i in one["items"]} == {"P0099", "P0100"}
    assert client.get("/api/rejected-records?reason=bad;reason").status_code == 400


def test_unknown_api_endpoint_returns_json_404(client):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404
    assert r.get_json()["error"]
