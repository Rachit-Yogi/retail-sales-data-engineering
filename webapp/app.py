"""
app.py - Retail Sales Dashboard (Flask)
=======================================
Full-stack layer on top of the data pipeline.

    Browser (HTML/CSS/JS dashboard)
        |  fetch('/api/...')  JSON
        v
    Flask REST API  (this file)       validates input, returns JSON
        |
        v
    Data source  (datasource.py)      Snowflake (live) or local CSVs (demo)
        |
        v
    RETAIL_DB.ANALYTICS / TRANSFORMED  (built by sql/05-07)

Run (from the project root, venv active):
    python webapp/app.py                       -> http://127.0.0.1:5000
    DATA_SOURCE=demo python webapp/app.py      force demo mode (no Snowflake)
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from flask.json.provider import DefaultJSONProvider

# Allow "python webapp/app.py" as well as "python -m webapp.app"
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from webapp.datasource import (PRODUCT_SORTS, SEGMENTS, DataSourceError,  # noqa: E402
                                   create_data_source)
else:
    from .datasource import PRODUCT_SORTS, SEGMENTS, DataSourceError, create_data_source

log = logging.getLogger("retail-dashboard")


class ApiJSONProvider(DefaultJSONProvider):
    """JSON encoder that understands Decimal and dates the way the UI expects."""
    sort_keys = False

    @staticmethod
    def default(o):
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, (date, datetime)):
            return o.isoformat()
        return DefaultJSONProvider.default(o)


class BadRequest(ValueError):
    """Invalid query-string parameter (returned as HTTP 400)."""


def int_arg(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = request.args.get(name, default)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise BadRequest(f"'{name}' must be a whole number")
    if not minimum <= value <= maximum:
        raise BadRequest(f"'{name}' must be between {minimum} and {maximum}")
    return value


def choice_arg(name: str, allowed, default=None):
    value = request.args.get(name) or default
    if value is not None and value not in allowed:
        raise BadRequest(f"'{name}' must be one of: {', '.join(allowed)}")
    return value


def create_app(data_source=None) -> Flask:
    """Application factory - tests pass in their own data source."""
    app = Flask(__name__)
    app.json = ApiJSONProvider(app)
    source = data_source or create_data_source()
    app.config["DATA_SOURCE"] = source
    log.info("Data source: %s", source.mode)

    # ------------------------------------------------------------------ pages
    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/favicon.ico")
    def favicon():
        return "", 204          # the page uses an inline SVG icon

    # -------------------------------------------------------------- API: meta
    @app.get("/api/health")
    def health():
        return jsonify(source.health())

    @app.get("/api/filters")
    def filters():
        return jsonify(source.filters())

    # --------------------------------------------------------- API: analytics
    @app.get("/api/kpis")
    def kpis():
        return jsonify(source.kpis())

    @app.get("/api/monthly-sales")
    def monthly_sales():
        return jsonify(source.monthly_sales())

    @app.get("/api/categories")
    def categories():
        return jsonify(source.categories())

    @app.get("/api/products")
    def products():
        category = request.args.get("category") or None
        if category is not None:
            valid = source.filters()["categories"]
            if category not in valid:
                raise BadRequest(f"Unknown category '{category}'")
        sort = choice_arg("sort", list(PRODUCT_SORTS), "rank")
        limit = int_arg("limit", 100, 1, 500)
        return jsonify(source.products(category=category, sort=sort, limit=limit))

    @app.get("/api/customers")
    def customers():
        search = (request.args.get("search") or "").strip() or None
        if search and len(search) > 50:
            raise BadRequest("'search' must be 50 characters or fewer")
        segment = choice_arg("segment", SEGMENTS)
        page = int_arg("page", 1, 1, 10_000)
        page_size = int_arg("page_size", 25, 1, 100)
        return jsonify(source.customers(search=search, segment=segment, page=page, page_size=page_size))

    @app.get("/api/customers/<customer_id>")
    def customer_detail(customer_id: str):
        if len(customer_id) > 10:
            raise BadRequest("customer_id is too long")
        detail = source.customer_detail(customer_id)
        if detail is None:
            return jsonify({"error": f"Customer '{customer_id}' not found"}), 404
        return jsonify(detail)

    @app.get("/api/segments")
    def segments():
        return jsonify(source.segments())

    @app.get("/api/payment-methods")
    def payment_methods():
        return jsonify(source.payment_methods())

    @app.get("/api/cities")
    def cities():
        return jsonify(source.cities(limit=int_arg("limit", 10, 1, 50)))

    # ------------------------------------------------------ API: data quality
    @app.get("/api/data-quality")
    def data_quality():
        return jsonify(source.data_quality())

    @app.get("/api/rejected-records")
    def rejected_records():
        reason = (request.args.get("reason") or "").strip() or None
        if reason and (len(reason) > 50 or not reason.replace("_", "").isalnum()):
            raise BadRequest("'reason' must be a rejection code such as DUPLICATE_ORDER_ID")
        return jsonify(source.rejected(reason=reason, limit=int_arg("limit", 100, 1, 500)))

    @app.get("/api/pipeline")
    def pipeline():
        return jsonify(source.pipeline())

    # --------------------------------------------------------- error handlers
    @app.errorhandler(BadRequest)
    def bad_request(exc):
        return jsonify({"error": str(exc)}), 400

    @app.errorhandler(DataSourceError)
    def data_source_error(exc):
        log.error("Data source error: %s", exc)
        return jsonify({"error": "The data source is unavailable. See server log."}), 503

    @app.errorhandler(404)
    def not_found(_exc):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Unknown API endpoint"}), 404
        return render_template("index.html"), 404

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        application = create_app()
    except (DataSourceError, FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    mode = application.config["DATA_SOURCE"].health()
    print(f"\n  Data source : {mode['mode'].upper()}  ({mode['reason']})")
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    print(f"  Dashboard   : http://{host}:{port}\n")
    application.run(host=host, port=port, debug=os.getenv("FLASK_DEBUG") == "1")
