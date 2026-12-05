
"""SQLite storage handler for the Library Management System."""

import csv
import sqlite3
import threading
from pathlib import Path


class SQLiteStorage:
    """Stores books and transactions in a local SQLite database."""

    BOOK_FIELDS = [
        "book_id", "title", "author", "isbn", "category",
        "publisher", "publication_year", "total_copies",
        "available_copies"
    ]

    TRANSACTION_FIELDS = [
        "issue_id", "book_id", "borrower_id", "borrower_name",
        "issue_date", "due_date", "return_date", "status"
    ]

    def __init__(self, data_dir):
        if data_dir is None:
            data_dir = Path(__file__).resolve().parents[1] / "data"

        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.db_path = self.data_dir / "library.db"
        self._lock = threading.RLock()
        self.last_warnings = []

        self._initialize_database()
        self._import_csv_if_empty()

    def lock(self):
        """Return a lock for safe access to the database."""
        return self._lock

    def _connect(self):
        connection = sqlite3.connect(self.db_path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize_database(self):
        with self._connect() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS books (
                    book_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    author TEXT NOT NULL,
                    isbn TEXT NOT NULL,
                    category TEXT NOT NULL,
                    publisher TEXT NOT NULL,
                    publication_year INTEGER NOT NULL,
                    total_copies INTEGER NOT NULL,
                    available_copies INTEGER NOT NULL
                )
            """)

            connection.execute("""
                CREATE TABLE IF NOT EXISTS transactions (
                    issue_id TEXT PRIMARY KEY,
                    book_id TEXT NOT NULL,
                    borrower_id TEXT NOT NULL,
                    borrower_name TEXT NOT NULL,
                    issue_date TEXT NOT NULL,
                    due_date TEXT NOT NULL,
                    return_date TEXT DEFAULT '',
                    status TEXT NOT NULL
                )
            """)

    @staticmethod
    def _convert_book(book):
        result = dict(book)
        for field in ("publication_year", "total_copies", "available_copies"):
            result[field] = int(result.get(field) or 0)
        return result

    @staticmethod
    def _convert_transaction(transaction):
        result = dict(transaction)
        for field in (
            "issue_id", "book_id", "borrower_id", "borrower_name",
            "issue_date", "due_date", "return_date", "status"
        ):
            result[field] = str(result.get(field) or "")
        return result

    def _read_csv(self, filename):
        path = self.data_dir / filename

        if not path.exists():
            return []

        with path.open("r", newline="", encoding="utf-8-sig") as file:
            return list(csv.DictReader(file))

    def _import_csv_if_empty(self):
        with self._lock:
            with self._connect() as connection:
                book_count = connection.execute(
                    "SELECT COUNT(*) FROM books"
                ).fetchone()[0]

                transaction_count = connection.execute(
                    "SELECT COUNT(*) FROM transactions"
                ).fetchone()[0]

            if book_count == 0 and transaction_count == 0:
                books = self._read_csv("books.csv")
                transactions = self._read_csv("transactions.csv")

                if books:
                    self.write_books(books)

                if transactions:
                    self.write_transactions(transactions)

    def load_consistent_state(self):
        """Load books and transactions with accurate available-copy counts."""
        with self._lock:
            with self._connect() as connection:
                books = [
                    self._convert_book(row)
                    for row in connection.execute(
                        "SELECT * FROM books ORDER BY book_id"
                    ).fetchall()
                ]

                transactions = [
                    self._convert_transaction(row)
                    for row in connection.execute(
                        "SELECT * FROM transactions ORDER BY issue_id"
                    ).fetchall()
                ]

            active_issues = {}
            for transaction in transactions:
                if transaction["status"].lower() == "issued":
                    book_id = transaction["book_id"].upper()
                    active_issues[book_id] = active_issues.get(book_id, 0) + 1

            for book in books:
                issued = active_issues.get(book["book_id"].upper(), 0)
                book["available_copies"] = max(
                    0, book["total_copies"] - issued
                )

            return books, transactions

    def write_books(self, books):
        """Replace the stored book records."""
        with self._lock:
            with self._connect() as connection:
                connection.execute("DELETE FROM books")

                for book in books:
                    item = self._convert_book(book)
                    connection.execute("""
                        INSERT INTO books (
                            book_id, title, author, isbn, category,
                            publisher, publication_year, total_copies,
                            available_copies
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, tuple(item.get(field, "") for field in self.BOOK_FIELDS))

    def write_transactions(self, transactions):
        """Replace the stored transaction records."""
        with self._lock:
            with self._connect() as connection:
                connection.execute("DELETE FROM transactions")

                for transaction in transactions:
                    item = self._convert_transaction(transaction)
                    connection.execute("""
                        INSERT INTO transactions (
                            issue_id, book_id, borrower_id, borrower_name,
                            issue_date, due_date, return_date, status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, tuple(
                        item.get(field, "")
                        for field in self.TRANSACTION_FIELDS
                    ))
