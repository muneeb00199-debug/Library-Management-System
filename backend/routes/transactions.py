"""Book issue and return transaction REST API routes."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.services.transaction_service import TransactionService

transactions_bp = Blueprint("transactions", __name__, url_prefix="/api")


def _service() -> TransactionService:
    return current_app.extensions["transaction_service"]


@transactions_bp.post("/issue")
def issue_book():
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid or missing JSON payload."}), 400
    transaction = _service().issue_book(payload)
    return jsonify({"message": "Book issued successfully.", "transaction": transaction}), 201


@transactions_bp.post("/return")
def return_book():
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid or missing JSON payload."}), 400
    transaction = _service().return_book(payload)
    return jsonify({"message": "Book returned successfully.", "transaction": transaction}), 200


@transactions_bp.get("/transactions")
def get_transactions():
    status = request.args.get("status")
    query = request.args.get("q")
    transactions = _service().list_transactions(status_filter=status, query=query)
    return jsonify({"transactions": transactions, "count": len(transactions)}), 200


@transactions_bp.get("/transactions/active")
def get_active_transactions():
    query = request.args.get("q")
    transactions = _service().list_active_transactions(query=query)
    return jsonify({"transactions": transactions, "count": len(transactions)}), 200
