"""Transaction service for issuing, returning, and listing book loans."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from backend.services.exceptions import ConflictError, NotFoundError, ValidationError
from backend.utils.sqlite_handler import SQLiteStorage

DEFAULT_LOAN_DAYS = 14
ISSUE_ID_PATTERN = re.compile(r"^ISS-(\d+)$", re.IGNORECASE)


def _parse_iso_date(value: Any, field_name: str) -> date:
    text = str(value or "").strip()
    if not text:
        raise ValidationError(f"{field_name} is required.")
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValidationError(f"{field_name} must be in YYYY-MM-DD format.") from exc


class TransactionService:
    """Manages book issue and return transactions with inventory sync."""

    def __init__(self, storage: SQLiteStorage) -> None:
        self.storage = storage

    @staticmethod
    def _generate_issue_id(transactions: List[Dict[str, Any]]) -> str:
        max_num = 0
        for tx in transactions:
            match = ISSUE_ID_PATTERN.match(tx.get("issue_id", ""))
            if match:
                max_num = max(max_num, int(match.group(1)))
        return f"ISS-{max_num + 1:04d}"

    @staticmethod
    def _enrich_transaction(
        tx: Dict[str, Any],
        books_by_id: Dict[str, Dict[str, Any]],
        today: Optional[date] = None,
    ) -> Dict[str, Any]:
        ref_today = today or date.today()
        book = books_by_id.get(tx["book_id"].upper())

        due_dt: Optional[date] = None
        try:
            due_dt = datetime.strptime(tx["due_date"], "%Y-%m-%d").date()
        except ValueError:
            due_dt = None

        return_dt: Optional[date] = None
        if tx["return_date"]:
            try:
                return_dt = datetime.strptime(tx["return_date"], "%Y-%m-%d").date()
            except ValueError:
                return_dt = None

        overdue_days = 0
        if due_dt is not None:
            if tx["status"] == "returned" and return_dt is not None:
                overdue_days = max(0, (return_dt - due_dt).days)
            elif tx["status"] == "issued":
                overdue_days = max(0, (ref_today - due_dt).days)

        is_overdue = tx["status"] == "issued" and overdue_days > 0
        effective_status = "overdue" if is_overdue else tx["status"]

        return {
            **tx,
            "book_title": book["title"] if book else "Removed Book",
            "book_author": book["author"] if book else "Unknown",
            "book_isbn": book["isbn"] if book else "",
            "book_category": book["category"] if book else "",
            "overdue_days": overdue_days,
            "is_overdue": is_overdue,
            "effective_status": effective_status,
        }

    def issue_book(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValidationError("Request body must be a valid JSON object.")

        errors: Dict[str, str] = {}
        book_id = str(payload.get("book_id", "")).strip()
        borrower_id = str(payload.get("borrower_id", "")).strip()
        borrower_name = str(payload.get("borrower_name", "")).strip()

        if not book_id:
            errors["book_id"] = "Please select a book."
        if not borrower_id:
            errors["borrower_id"] = "Borrower ID is required."
        elif len(borrower_id) > 60:
            errors["borrower_id"] = "Borrower ID must be 60 characters or fewer."
        if not borrower_name:
            errors["borrower_name"] = "Borrower name is required."
        elif len(borrower_name) > 120:
            errors["borrower_name"] = "Borrower name must be 120 characters or fewer."

        if errors:
            raise ValidationError(next(iter(errors.values())), errors=errors)

        today = date.today()
        issue_date_raw = payload.get("issue_date")
        issue_dt = _parse_iso_date(issue_date_raw, "Issue date") if issue_date_raw else today

        loan_days = DEFAULT_LOAN_DAYS
        if payload.get("loan_days") is not None and str(payload.get("loan_days")).strip() != "":
            try:
                loan_days = int(payload["loan_days"])
                if loan_days < 1 or loan_days > 365:
                    raise ValidationError(
                        "Loan duration must be between 1 and 365 days.",
                        errors={"loan_days": "Loan duration must be between 1 and 365 days."},
                    )
            except (TypeError, ValueError) as exc:
                raise ValidationError("Loan duration must be an integer.") from exc

        due_date_raw = payload.get("due_date")
        due_dt = (
            _parse_iso_date(due_date_raw, "Due date")
            if due_date_raw
            else issue_dt + timedelta(days=loan_days)
        )
        if due_dt < issue_dt:
            raise ValidationError(
                "Due date cannot be earlier than issue date.",
                errors={"due_date": "Due date cannot be earlier than issue date."},
            )

        with self.storage.lock():
            books, transactions = self.storage.load_consistent_state()
            book = next((b for b in books if b["book_id"].upper() == book_id.upper()), None)
            if book is None:
                raise NotFoundError(f"Book '{book_id}' was not found.")

            if book["available_copies"] <= 0:
                raise ConflictError(
                    f"Cannot issue '{book['title']}': no copies available (0 of {book['total_copies']})."
                )

            duplicate_active = any(
                tx["status"] == "issued"
                and tx["book_id"].upper() == book["book_id"].upper()
                and tx["borrower_id"].upper() == borrower_id.upper()
                for tx in transactions
            )
            if duplicate_active:
                raise ConflictError(
                    f"Borrower '{borrower_name}' ({borrower_id}) already has an active issue for '{book['title']}'."
                )

            issue_id = self._generate_issue_id(transactions)
            new_tx = {
                "issue_id": issue_id,
                "book_id": book["book_id"],
                "borrower_id": borrower_id,
                "borrower_name": borrower_name,
                "issue_date": issue_dt.isoformat(),
                "due_date": due_dt.isoformat(),
                "return_date": "",
                "status": "issued",
            }
            transactions.append(new_tx)
            book["available_copies"] = max(0, book["available_copies"] - 1)

            self.storage.write_transactions(transactions)
            self.storage.write_books(books)

            books_by_id = {b["book_id"].upper(): b for b in books}
            return self._enrich_transaction(new_tx, books_by_id, today=today)

    def return_book(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValidationError("Request body must be a valid JSON object.")

        issue_id = str(payload.get("issue_id", "")).strip()
        if not issue_id:
            raise ValidationError("Issue ID is required.", errors={"issue_id": "Issue ID is required."})

        today = date.today()
        return_date_raw = payload.get("return_date")
        return_dt = _parse_iso_date(return_date_raw, "Return date") if return_date_raw else today

        with self.storage.lock():
            books, transactions = self.storage.load_consistent_state()
            tx = next((t for t in transactions if t["issue_id"].upper() == issue_id.upper()), None)
            if tx is None:
                raise NotFoundError(f"Transaction '{issue_id}' was not found.")

            if tx["status"] == "returned":
                raise ConflictError(f"Transaction '{tx['issue_id']}' has already been returned on {tx['return_date']}.")

            issue_dt = _parse_iso_date(tx["issue_date"], "Issue date")
            if return_dt < issue_dt:
                raise ValidationError(
                    "Return date cannot be earlier than issue date.",
                    errors={"return_date": "Return date cannot be earlier than issue date."},
                )

            tx["status"] = "returned"
            tx["return_date"] = return_dt.isoformat()

            active_for_book = sum(
                1
                for item in transactions
                if item["book_id"].upper() == tx["book_id"].upper() and item["status"] == "issued"
            )
            for book in books:
                if book["book_id"].upper() == tx["book_id"].upper():
                    book["available_copies"] = max(0, book["total_copies"] - active_for_book)
                    break

            self.storage.write_transactions(transactions)
            self.storage.write_books(books)

            books_by_id = {b["book_id"].upper(): b for b in books}
            return self._enrich_transaction(tx, books_by_id, today=today)

    def list_transactions(
        self,
        status_filter: Optional[str] = None,
        query: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        with self.storage.lock():
            books, transactions = self.storage.load_consistent_state()

        books_by_id = {b["book_id"].upper(): b for b in books}
        today = date.today()
        enriched = [self._enrich_transaction(tx, books_by_id, today=today) for tx in transactions]

        if status_filter and status_filter.lower() != "all":
            target_status = status_filter.strip().lower()
            if target_status == "overdue":
                enriched = [tx for tx in enriched if tx["is_overdue"]]
            elif target_status == "issued":
                enriched = [tx for tx in enriched if tx["status"] == "issued"]
            elif target_status == "returned":
                enriched = [tx for tx in enriched if tx["status"] == "returned"]

        if query and query.strip():
            kw = query.strip().lower()
            enriched = [
                tx
                for tx in enriched
                if kw in tx["issue_id"].lower()
                or kw in tx["book_id"].lower()
                or kw in tx["book_title"].lower()
                or kw in tx["borrower_id"].lower()
                or kw in tx["borrower_name"].lower()
            ]

        enriched.sort(key=lambda tx: (tx["issue_date"], tx["issue_id"]), reverse=True)
        return enriched

    def list_active_transactions(self, query: Optional[str] = None) -> List[Dict[str, Any]]:
        return self.list_transactions(status_filter="issued", query=query)
