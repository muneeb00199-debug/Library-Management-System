"""Analytics, dashboard, inventory, and report export service."""

from __future__ import annotations

import csv
import io
from datetime import date
from typing import Any, Dict, List, Tuple

from backend.services.exceptions import ValidationError
from backend.services.transaction_service import TransactionService
from backend.utils.sqlite_handler import SQLiteStorage


class AnalyticsService:
    """Computes real-time dashboard metrics, inventory summaries, and exports."""

    def __init__(self, storage: SQLiteStorage) -> None:
        self.storage = storage

    def get_most_issued_books(self, limit: int = 5) -> Dict[str, Any]:
        with self.storage.lock():
            books, transactions = self.storage.load_consistent_state()

        books_by_id = {b["book_id"].upper(): b for b in books}
        issue_counts: Dict[str, int] = {}
        active_counts: Dict[str, int] = {}

        for tx in transactions:
            bid = tx["book_id"].upper()
            issue_counts[bid] = issue_counts.get(bid, 0) + 1
            if tx["status"] == "issued":
                active_counts[bid] = active_counts.get(bid, 0) + 1

        ranked: List[Dict[str, Any]] = []
        for bid, count in issue_counts.items():
            book = books_by_id.get(bid)
            if book:
                ranked.append(
                    {
                        "book_id": book["book_id"],
                        "title": book["title"],
                        "author": book["author"],
                        "category": book["category"],
                        "isbn": book["isbn"],
                        "issue_count": count,
                        "currently_issued": active_counts.get(bid, 0),
                        "total_copies": book["total_copies"],
                        "available_copies": book["available_copies"],
                    }
                )
            else:
                ranked.append(
                    {
                        "book_id": bid,
                        "title": "Removed Book",
                        "author": "Unknown",
                        "category": "Archived",
                        "isbn": "",
                        "issue_count": count,
                        "currently_issued": active_counts.get(bid, 0),
                        "total_copies": 0,
                        "available_copies": 0,
                    }
                )

        ranked.sort(key=lambda item: (-item["issue_count"], item["title"].lower()))
        top_books = ranked[: max(1, limit)]

        category_counts: Dict[str, int] = {}
        for item in ranked:
            cat = item["category"] or "General"
            category_counts[cat] = category_counts.get(cat, 0) + item["issue_count"]

        categories = [
            {"category": cat, "issue_count": count}
            for cat, count in sorted(category_counts.items(), key=lambda pair: (-pair[1], pair[0]))
        ]

        return {
            "top_books": top_books,
            "total_transactions": len(transactions),
            "category_breakdown": categories,
        }

    def get_dashboard_stats(self) -> Dict[str, Any]:
        with self.storage.lock():
            books, transactions = self.storage.load_consistent_state()

        books_by_id = {b["book_id"].upper(): b for b in books}
        today = date.today()
        enriched_txs = [
            TransactionService._enrich_transaction(tx, books_by_id, today=today)
            for tx in transactions
        ]
        enriched_txs.sort(key=lambda tx: (tx["issue_date"], tx["issue_id"]), reverse=True)

        total_books = len(books)
        total_copies = sum(b["total_copies"] for b in books)
        available_copies = sum(b["available_copies"] for b in books)
        issued_books = sum(1 for tx in enriched_txs if tx["status"] == "issued")
        overdue_books = sum(1 for tx in enriched_txs if tx["is_overdue"])
        out_of_stock_books = sum(1 for b in books if b["available_copies"] == 0)

        most_issued = self.get_most_issued_books(limit=5)["top_books"]

        return {
            "total_books": total_books,
            "total_copies": total_copies,
            "available_copies": available_copies,
            "issued_books": issued_books,
            "overdue_books": overdue_books,
            "out_of_stock_books": out_of_stock_books,
            "recent_transactions": enriched_txs[:8],
            "most_issued_books": most_issued,
        }

    def get_inventory(self, low_stock_threshold: int = 2) -> Dict[str, Any]:
        with self.storage.lock():
            books, transactions = self.storage.load_consistent_state()

        active_counts: Dict[str, int] = {}
        for tx in transactions:
            if tx["status"] == "issued":
                bid = tx["book_id"].upper()
                active_counts[bid] = active_counts.get(bid, 0) + 1

        items: List[Dict[str, Any]] = []
        out_of_stock_count = 0
        low_stock_count = 0

        for book in sorted(books, key=lambda b: b["book_id"]):
            issued_copies = active_counts.get(book["book_id"].upper(), 0)
            total_copies = book["total_copies"]
            available_copies = max(0, total_copies - issued_copies)

            if available_copies == 0:
                stock_status = "out_of_stock"
                out_of_stock_count += 1
            elif available_copies <= low_stock_threshold:
                stock_status = "low_stock"
                low_stock_count += 1
            else:
                stock_status = "available"

            utilization_pct = round((issued_copies / total_copies) * 100, 1) if total_copies > 0 else 0.0

            items.append(
                {
                    **book,
                    "issued_copies": issued_copies,
                    "available_copies": available_copies,
                    "stock_status": stock_status,
                    "utilization_pct": utilization_pct,
                }
            )

        total_copies = sum(item["total_copies"] for item in items)
        available_copies = sum(item["available_copies"] for item in items)
        issued_copies = sum(item["issued_copies"] for item in items)

        return {
            "summary": {
                "total_books": len(items),
                "total_copies": total_copies,
                "available_copies": available_copies,
                "issued_copies": issued_copies,
                "out_of_stock_count": out_of_stock_count,
                "low_stock_count": low_stock_count,
            },
            "items": items,
        }

    def export_report(self, report_type: str = "books") -> Tuple[str, str, List[Dict[str, Any]]]:
        """Return (filename, csv_content, json_rows) for a given report type."""
        kind = (report_type or "books").strip().lower()
        today_str = date.today().isoformat()

        if kind == "books":
            with self.storage.lock():
                books, _ = self.storage.load_consistent_state()
            headers = [
                "book_id",
                "title",
                "author",
                "isbn",
                "category",
                "publisher",
                "publication_year",
                "total_copies",
                "available_copies",
            ]
            rows = books
            filename = f"library_books_{today_str}.csv"
        elif kind == "inventory":
            inv = self.get_inventory()
            headers = [
                "book_id",
                "title",
                "author",
                "category",
                "total_copies",
                "issued_copies",
                "available_copies",
                "stock_status",
                "utilization_pct",
            ]
            rows = inv["items"]
            filename = f"library_inventory_{today_str}.csv"
        elif kind == "transactions":
            tx_service = TransactionService(self.storage)
            rows = tx_service.list_transactions()
            headers = [
                "issue_id",
                "book_id",
                "book_title",
                "borrower_id",
                "borrower_name",
                "issue_date",
                "due_date",
                "return_date",
                "status",
                "effective_status",
                "overdue_days",
            ]
            filename = f"library_transactions_{today_str}.csv"
        elif kind == "overdue":
            tx_service = TransactionService(self.storage)
            rows = tx_service.list_transactions(status_filter="overdue")
            headers = [
                "issue_id",
                "book_id",
                "book_title",
                "borrower_id",
                "borrower_name",
                "issue_date",
                "due_date",
                "overdue_days",
            ]
            filename = f"library_overdue_{today_str}.csv"
        elif kind == "most_issued":
            rows = self.get_most_issued_books(limit=50)["top_books"]
            headers = [
                "book_id",
                "title",
                "author",
                "category",
                "issue_count",
                "currently_issued",
                "total_copies",
                "available_copies",
            ]
            filename = f"library_most_issued_{today_str}.csv"
        else:
            raise ValidationError(
                "Invalid report type. Allowed values: books, inventory, transactions, overdue, most_issued."
            )

        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in headers})

        return filename, buffer.getvalue(), rows
