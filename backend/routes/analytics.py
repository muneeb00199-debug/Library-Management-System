"""Dashboard, analytics, inventory, and report export REST API routes."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, Response, current_app, jsonify, request

from backend.services.analytics_service import AnalyticsService
from backend.utils.sqlite_handler import SQLiteStorage

analytics_bp = Blueprint("analytics", __name__, url_prefix="/api")


def _service() -> AnalyticsService:
    return current_app.extensions["analytics_service"]


def _storage() -> SQLiteStorage:
    return current_app.extensions["storage"]


@analytics_bp.get("/dashboard/stats")
def dashboard_stats():
    stats = _service().get_dashboard_stats()
    return jsonify(stats), 200


@analytics_bp.get("/analytics/most-issued")
def most_issued():
    limit_raw = request.args.get("limit", "5")
    try:
        limit = max(1, min(50, int(limit_raw)))
    except ValueError:
        limit = 5
    data = _service().get_most_issued_books(limit=limit)
    return jsonify(data), 200


@analytics_bp.get("/inventory")
def inventory():
    threshold_raw = request.args.get("low_stock_threshold", "2")
    try:
        threshold = max(1, min(100, int(threshold_raw)))
    except ValueError:
        threshold = 2
    data = _service().get_inventory(low_stock_threshold=threshold)
    return jsonify(data), 200


@analytics_bp.get("/health")
def health():
    storage = _storage()
    with storage.lock():
        books, transactions = storage.load_consistent_state()
    return jsonify(
        {
            "status": "ok",
            "service": "Library Management System API",
            "storage": "sqlite",
            "books_count": len(books),
            "transactions_count": len(transactions),
            "warnings": storage.last_warnings[-5:],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    ), 200


@analytics_bp.get("/reports/export")
def export_report():
    report_type = request.args.get("type", "books")
    export_format = request.args.get("format", "csv").strip().lower()
    filename, csv_content, json_rows = _service().export_report(report_type)

    if export_format == "json":
        return jsonify({"type": report_type, "count": len(json_rows), "records": json_rows}), 200

    return Response(
        csv_content,
        status=200,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
