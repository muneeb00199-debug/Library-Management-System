"""Flask application factory and entrypoint for the Library Management System."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from flask import Flask, jsonify, request, send_from_directory

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.routes.analytics import analytics_bp  # noqa: E402
from backend.routes.books import books_bp  # noqa: E402
from backend.routes.transactions import transactions_bp  # noqa: E402
from backend.services.analytics_service import AnalyticsService  # noqa: E402
from backend.services.book_service import BookService  # noqa: E402
from backend.services.exceptions import ServiceError  # noqa: E402
from backend.services.transaction_service import TransactionService  # noqa: E402
from backend.utils.sqlite_handler import SQLiteStorage  # noqa: E402

FRONTEND_DIR = PROJECT_ROOT / "frontend"


def create_app(data_dir: Optional[Path | str] = None) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")

    storage = SQLiteStorage(data_dir=data_dir)
    storage.load_consistent_state()

    app.extensions["storage"] = storage
    app.extensions["book_service"] = BookService(storage)
    app.extensions["transaction_service"] = TransactionService(storage)
    app.extensions["analytics_service"] = AnalyticsService(storage)

    try:
        from flask_cors import CORS

        CORS(app, resources={r"/api/*": {"origins": "*"}})
    except ImportError:
        @app.after_request
        def add_cors_headers(response):
            if request.path.startswith("/api/"):
                response.headers["Access-Control-Allow-Origin"] = "*"
                response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
                response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
            return response

    app.register_blueprint(books_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(analytics_bp)

    @app.errorhandler(ServiceError)
    def handle_service_error(exc: ServiceError):
        payload = {"error": exc.message}
        if exc.errors:
            payload["errors"] = exc.errors
        return jsonify(payload), exc.status_code

    @app.errorhandler(404)
    def handle_not_found(_exc):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Requested API endpoint was not found."}), 404
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.errorhandler(405)
    def handle_method_not_allowed(_exc):
        return jsonify({"error": "HTTP method not allowed for this endpoint."}), 405

    @app.errorhandler(500)
    def handle_internal_error(_exc):
        return jsonify({"error": "An unexpected internal server error occurred."}), 500

    @app.get("/")
    def serve_index():
        return send_from_directory(FRONTEND_DIR, "index.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
