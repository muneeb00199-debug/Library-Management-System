"""Book management service with validation, search, and CSV persistence."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from backend.services.exceptions import ConflictError, NotFoundError, ValidationError
from backend.utils.sqlite_handler import SQLiteStorage

ISBN_PATTERN = re.compile(r"^(\d{9}[\dX]|\d{13})$")
BOOK_ID_PATTERN = re.compile(r"^BK-(\d+)$", re.IGNORECASE)


def normalize_isbn(isbn: str) -> str:
    """Strip whitespace and hyphens and uppercase ISBN characters."""
    return re.sub(r"[\s-]+", "", str(isbn or "")).upper()


def _parse_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer")
    if isinstance(value, int):
        return value
    text = str(value if value is not None else "").strip()
    if not text:
        raise ValueError(f"{field_name} is required")
    return int(text)


class BookService:
    """Handles CRUD and search operations for library books."""

    def __init__(self, storage: SQLiteStorage) -> None:
        self.storage = storage

    @staticmethod
    def _generate_book_id(books: List[Dict[str, Any]]) -> str:
        max_num = 0
        for book in books:
            match = BOOK_ID_PATTERN.match(book.get("book_id", ""))
            if match:
                max_num = max(max_num, int(match.group(1)))
        return f"BK-{max_num + 1:04d}"

    @staticmethod
    def _validate_book_fields(
        payload: Dict[str, Any],
        existing_books: List[Dict[str, Any]],
        is_update: bool = False,
        current_book_id: Optional[str] = None,
        active_issued_count: int = 0,
    ) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValidationError("Request body must be a valid JSON object.")

        errors: Dict[str, str] = {}
        current_year = datetime.now().year

        title = str(payload.get("title", "")).strip()
        author = str(payload.get("author", "")).strip()
        isbn_raw = str(payload.get("isbn", "")).strip()
        category = str(payload.get("category", "")).strip()
        publisher = str(payload.get("publisher", "")).strip()

        if not title:
            errors["title"] = "Title is required."
        elif len(title) > 200:
            errors["title"] = "Title must be 200 characters or fewer."

        if not author:
            errors["author"] = "Author is required."
        elif len(author) > 150:
            errors["author"] = "Author must be 150 characters or fewer."

        norm_isbn = normalize_isbn(isbn_raw)
        if not isbn_raw:
            errors["isbn"] = "ISBN is required."
        elif not ISBN_PATTERN.match(norm_isbn):
            errors["isbn"] = "ISBN must be a valid 10 or 13 digit ISBN (hyphens allowed)."

        if not category:
            errors["category"] = "Category is required."
        elif len(category) > 80:
            errors["category"] = "Category must be 80 characters or fewer."

        if not publisher:
            errors["publisher"] = "Publisher is required."
        elif len(publisher) > 150:
            errors["publisher"] = "Publisher must be 150 characters or fewer."

        pub_year = 0
        try:
            pub_year = _parse_int(payload.get("publication_year"), "Publication year")
            if pub_year < 1450 or pub_year > current_year + 1:
                errors["publication_year"] = f"Publication year must be between 1450 and {current_year + 1}."
        except ValueError:
            errors["publication_year"] = "Publication year must be a valid integer."

        total_copies = 0
        try:
            total_copies = _parse_int(payload.get("total_copies"), "Total copies")
            min_allowed = active_issued_count if is_update else 1
            if total_copies < 0:
                errors["total_copies"] = "Total copies cannot be negative."
            elif not is_update and total_copies < 1:
                errors["total_copies"] = "Total copies must be at least 1."
            elif is_update and total_copies < min_allowed:
                errors["total_copies"] = (
                    f"Total copies cannot be less than currently issued copies ({active_issued_count})."
                )
        except ValueError:
            errors["total_copies"] = "Total copies must be a valid integer."

        if errors:
            first_msg = next(iter(errors.values()))
            raise ValidationError(first_msg, errors=errors)

        for book in existing_books:
            if current_book_id and book["book_id"].upper() == current_book_id.upper():
                continue
            if normalize_isbn(book["isbn"]) == norm_isbn:
                raise ConflictError(
                    f"A book with ISBN '{isbn_raw}' already exists ({book['book_id']}).",
                    errors={"isbn": "Duplicate ISBN is not allowed."},
                )

        available_copies = total_copies - active_issued_count if is_update else total_copies
        return {
            "title": title,
            "author": author,
            "isbn": isbn_raw,
            "category": category,
            "publisher": publisher,
            "publication_year": pub_year,
            "total_copies": total_copies,
            "available_copies": max(0, available_copies),
        }

    def list_books(
        self,
        category: Optional[str] = None,
        availability: Optional[str] = None,
        sort_by: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        with self.storage.lock():
            books, _ = self.storage.load_consistent_state()

        filtered = books
        if category and category.lower() != "all":
            cat_lower = category.strip().lower()
            filtered = [b for b in filtered if b["category"].lower() == cat_lower]

        if availability == "available":
            filtered = [b for b in filtered if b["available_copies"] > 0]
        elif availability == "out_of_stock":
            filtered = [b for b in filtered if b["available_copies"] == 0]

        sort_key = (sort_by or "book_id").lower()
        if sort_key == "title":
            filtered.sort(key=lambda b: b["title"].lower())
        elif sort_key == "author":
            filtered.sort(key=lambda b: b["author"].lower())
        elif sort_key == "year_desc":
            filtered.sort(key=lambda b: (-b["publication_year"], b["title"].lower()))
        elif sort_key == "available_desc":
            filtered.sort(key=lambda b: (-b["available_copies"], b["title"].lower()))
        else:
            filtered.sort(key=lambda b: b["book_id"])

        return filtered

    def get_book(self, book_id: str) -> Dict[str, Any]:
        target_id = str(book_id or "").strip().upper()
        with self.storage.lock():
            books, transactions = self.storage.load_consistent_state()

        for book in books:
            if book["book_id"].upper() == target_id:
                active_issues = sum(
                    1
                    for tx in transactions
                    if tx["book_id"].upper() == target_id and tx["status"] == "issued"
                )
                return {**book, "issued_copies": active_issues}
        raise NotFoundError(f"Book '{book_id}' was not found.")

    def search_books(
        self,
        query: str = "",
        field: str = "all",
        category: Optional[str] = None,
        availability: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        books = self.list_books(category=category, availability=availability)
        keyword = str(query or "").strip().lower()
        if not keyword:
            return books

        norm_kw = normalize_isbn(keyword).lower()
        search_field = (field or "all").strip().lower()

        def matches(book: Dict[str, Any]) -> bool:
            if search_field == "book_id":
                return keyword in book["book_id"].lower()
            if search_field == "title":
                return keyword in book["title"].lower()
            if search_field == "author":
                return keyword in book["author"].lower()
            if search_field == "isbn":
                return keyword in book["isbn"].lower() or (
                    bool(norm_kw) and norm_kw in normalize_isbn(book["isbn"]).lower()
                )
            if search_field == "category":
                return keyword in book["category"].lower()

            return (
                keyword in book["book_id"].lower()
                or keyword in book["title"].lower()
                or keyword in book["author"].lower()
                or keyword in book["isbn"].lower()
                or (bool(norm_kw) and norm_kw in normalize_isbn(book["isbn"]).lower())
                or keyword in book["category"].lower()
            )

        return [book for book in books if matches(book)]

    def create_book(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self.storage.lock():
            books, _ = self.storage.load_consistent_state()
            validated = self._validate_book_fields(payload, existing_books=books, is_update=False)
            book_id = self._generate_book_id(books)
            new_book = {"book_id": book_id, **validated}
            books.append(new_book)
            self.storage.write_books(books)
            return {**new_book, "issued_copies": 0}

    def update_book(self, book_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        target_id = str(book_id or "").strip().upper()
        with self.storage.lock():
            books, transactions = self.storage.load_consistent_state()
            idx = next(
                (i for i, b in enumerate(books) if b["book_id"].upper() == target_id),
                None,
            )
            if idx is None:
                raise NotFoundError(f"Book '{book_id}' was not found.")

            canonical_id = books[idx]["book_id"]
            active_issued = sum(
                1
                for tx in transactions
                if tx["book_id"].upper() == canonical_id.upper() and tx["status"] == "issued"
            )
            validated = self._validate_book_fields(
                payload,
                existing_books=books,
                is_update=True,
                current_book_id=canonical_id,
                active_issued_count=active_issued,
            )
            updated_book = {"book_id": canonical_id, **validated}
            books[idx] = updated_book
            self.storage.write_books(books)
            return {**updated_book, "issued_copies": active_issued}

    def delete_book(self, book_id: str) -> Dict[str, Any]:
        target_id = str(book_id or "").strip().upper()
        with self.storage.lock():
            books, transactions = self.storage.load_consistent_state()
            idx = next(
                (i for i, b in enumerate(books) if b["book_id"].upper() == target_id),
                None,
            )
            if idx is None:
                raise NotFoundError(f"Book '{book_id}' was not found.")

            canonical_id = books[idx]["book_id"]
            active_issued = sum(
                1
                for tx in transactions
                if tx["book_id"].upper() == canonical_id.upper() and tx["status"] == "issued"
            )
            if active_issued > 0:
                raise ConflictError(
                    f"Cannot delete '{books[idx]['title']}': {active_issued} "
                    f"{'copy is' if active_issued == 1 else 'copies are'} currently issued."
                )

            removed = books.pop(idx)
            self.storage.write_books(books)
            return removed
