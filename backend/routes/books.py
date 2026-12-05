"""Book management REST API routes."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.services.book_service import BookService

books_bp = Blueprint("books", __name__, url_prefix="/api/books")


def _service() -> BookService:
    return current_app.extensions["book_service"]


@books_bp.get("")
def get_books():
    category = request.args.get("category")
    availability = request.args.get("availability")
    sort_by = request.args.get("sort")
    books = _service().list_books(category=category, availability=availability, sort_by=sort_by)
    return jsonify({"books": books, "count": len(books)}), 200


@books_bp.get("/search")
def search_books():
    query = request.args.get("q", "")
    field = request.args.get("field", "all")
    category = request.args.get("category")
    availability = request.args.get("availability")
    books = _service().search_books(
        query=query,
        field=field,
        category=category,
        availability=availability,
    )
    return jsonify({"books": books, "count": len(books), "query": query}), 200


@books_bp.get("/<book_id>")
def get_book(book_id: str):
    book = _service().get_book(book_id)
    return jsonify({"book": book}), 200


@books_bp.post("")
def create_book():
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid or missing JSON payload."}), 400
    book = _service().create_book(payload)
    return jsonify({"message": "Book added successfully.", "book": book}), 201


@books_bp.put("/<book_id>")
def update_book(book_id: str):
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid or missing JSON payload."}), 400
    book = _service().update_book(book_id, payload)
    return jsonify({"message": "Book updated successfully.", "book": book}), 200


@books_bp.delete("/<book_id>")
def delete_book(book_id: str):
    removed = _service().delete_book(book_id)
    return jsonify({"message": "Book deleted successfully.", "book": removed}), 200
