"""Comprehensive automated test suite for the Library Management System."""

from __future__ import annotations

import csv
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import create_app  # noqa: E402
from backend.utils.csv_handler import BOOKS_HEADERS, TRANSACTIONS_HEADERS  # noqa: E402


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture()
def client(data_dir: Path):
    app = create_app(data_dir=data_dir)
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def _sample_book(**overrides):
    base = {
        "title": "Clean Code",
        "author": "Robert C. Martin",
        "isbn": "978-0-13-235088-4",
        "category": "Software Engineering",
        "publisher": "Prentice Hall",
        "publication_year": 2008,
        "total_copies": 3,
    }
    base.update(overrides)
    return base


def test_health_and_auto_csv_creation(client, data_dir: Path):
    assert (data_dir / "books.csv").exists()
    assert (data_dir / "transactions.csv").exists()

    with open(data_dir / "books.csv", "r", encoding="utf-8") as f:
        assert next(csv.reader(f)) == BOOKS_HEADERS
    with open(data_dir / "transactions.csv", "r", encoding="utf-8") as f:
        assert next(csv.reader(f)) == TRANSACTIONS_HEADERS

    res = client.get("/api/health")
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["status"] == "ok"
    assert payload["books_count"] == 0
    assert payload["transactions_count"] == 0


def test_add_edit_delete_and_validation(client):
    # 1. Create book
    res = client.post("/api/books", json=_sample_book())
    assert res.status_code == 201
    book = res.get_json()["book"]
    assert book["book_id"] == "BK-0001"
    assert book["available_copies"] == 3

    # 2. Prevent duplicate ISBN (even without hyphens)
    dup = client.post("/api/books", json=_sample_book(title="Another Title", isbn="9780132350884"))
    assert dup.status_code == 409

    # 3. Invalid inputs
    bad_year = client.post("/api/books", json=_sample_book(isbn="9780134685991", publication_year=1200))
    assert bad_year.status_code == 400
    bad_copies = client.post("/api/books", json=_sample_book(isbn="9780134685991", total_copies=-2))
    assert bad_copies.status_code == 400
    bad_isbn = client.post("/api/books", json=_sample_book(isbn="abc-123"))
    assert bad_isbn.status_code == 400
    empty_json = client.post("/api/books", data="not-json", content_type="application/json")
    assert empty_json.status_code == 400

    # 4. Edit book
    edit_res = client.put(
        "/api/books/BK-0001",
        json=_sample_book(title="Clean Code (2nd Ed)", total_copies=5),
    )
    assert edit_res.status_code == 200
    updated = edit_res.get_json()["book"]
    assert updated["title"] == "Clean Code (2nd Ed)"
    assert updated["total_copies"] == 5
    assert updated["available_copies"] == 5

    # 5. Delete eligible book
    del_res = client.delete("/api/books/BK-0001")
    assert del_res.status_code == 200
    assert client.get("/api/books/BK-0001").status_code == 404


def test_search_books_across_all_fields(client):
    client.post("/api/books", json=_sample_book())
    client.post(
        "/api/books",
        json=_sample_book(
            title="Designing Data-Intensive Applications",
            author="Martin Kleppmann",
            isbn="9781449373320",
            category="Distributed Systems",
            publisher="O'Reilly Media",
            publication_year=2017,
            total_copies=2,
        ),
    )

    assert client.get("/api/books/search?q=BK-0002").get_json()["count"] == 1
    assert client.get("/api/books/search?q=Clean").get_json()["count"] == 1
    assert client.get("/api/books/search?q=Kleppmann").get_json()["count"] == 1
    assert client.get("/api/books/search?q=9781449373320").get_json()["count"] == 1
    assert client.get("/api/books/search?q=9780132350884").get_json()["count"] == 1
    assert client.get("/api/books/search?q=Distributed").get_json()["count"] == 1


def test_issue_return_stock_overdue_and_delete_protection(client):
    client.post("/api/books", json=_sample_book(total_copies=1))

    issue_dt = date.today() - timedelta(days=20)
    due_dt = issue_dt + timedelta(days=14)
    issue_res = client.post(
        "/api/issue",
        json={
            "book_id": "BK-0001",
            "borrower_id": "MEM-101",
            "borrower_name": "Alice Johnson",
            "issue_date": issue_dt.isoformat(),
        },
    )
    assert issue_res.status_code == 201
    tx = issue_res.get_json()["transaction"]
    assert tx["issue_id"] == "ISS-0001"
    assert tx["due_date"] == due_dt.isoformat()
    assert tx["is_overdue"] is True
    assert tx["overdue_days"] == 6

    # Stock decreased to 0
    book_after_issue = client.get("/api/books/BK-0001").get_json()["book"]
    assert book_after_issue["available_copies"] == 0

    # Prevent issuing unavailable book
    unavail_res = client.post(
        "/api/issue",
        json={"book_id": "BK-0001", "borrower_id": "MEM-102", "borrower_name": "Bob Smith"},
    )
    assert unavail_res.status_code == 409

    # Prevent deleting book while issued
    del_blocked = client.delete("/api/books/BK-0001")
    assert del_blocked.status_code == 409

    # Prevent reducing total_copies below issued count
    reduce_blocked = client.put("/api/books/BK-0001", json=_sample_book(total_copies=0))
    assert reduce_blocked.status_code == 400

    # Active transactions list
    active_res = client.get("/api/transactions/active?q=Alice")
    assert active_res.status_code == 200
    assert active_res.get_json()["count"] == 1

    # Return book and verify overdue days & stock recovery
    return_dt = due_dt + timedelta(days=3)
    ret_res = client.post(
        "/api/return",
        json={"issue_id": "ISS-0001", "return_date": return_dt.isoformat()},
    )
    assert ret_res.status_code == 200
    returned_tx = ret_res.get_json()["transaction"]
    assert returned_tx["status"] == "returned"
    assert returned_tx["overdue_days"] == 3

    # Prevent duplicate return
    dup_ret = client.post("/api/return", json={"issue_id": "ISS-0001"})
    assert dup_ret.status_code == 409

    # Stock restored
    book_after_return = client.get("/api/books/BK-0001").get_json()["book"]
    assert book_after_return["available_copies"] == 1


def test_dashboard_inventory_most_issued_and_exports(client):
    # Add 6 books and issue varying counts
    for idx in range(1, 7):
        client.post(
            "/api/books",
            json=_sample_book(
                title=f"Book {idx}",
                isbn=f"978000000000{idx}",
                total_copies=5,
            ),
        )

    # Issue Book 3 four times, Book 1 three times, Book 2 twice, Book 4 once, Book 5 once
    issue_plan = [("BK-0003", 4), ("BK-0001", 3), ("BK-0002", 2), ("BK-0004", 1), ("BK-0005", 1)]
    for book_id, times in issue_plan:
        for t in range(times):
            res = client.post(
                "/api/issue",
                json={
                    "book_id": book_id,
                    "borrower_id": f"MEM-{book_id}-{t}",
                    "borrower_name": f"Reader {t}",
                },
            )
            assert res.status_code == 201
            # Return the first one for BK-0003 so we test mixed active + returned
            if book_id == "BK-0003" and t == 0:
                tx_id = res.get_json()["transaction"]["issue_id"]
                assert client.post("/api/return", json={"issue_id": tx_id}).status_code == 200

    dash = client.get("/api/dashboard/stats").get_json()
    assert dash["total_books"] == 6
    assert dash["total_copies"] == 30
    assert dash["issued_books"] == 10
    assert dash["available_copies"] == 20
    assert len(dash["most_issued_books"]) == 5
    assert dash["most_issued_books"][0]["book_id"] == "BK-0003"
    assert dash["most_issued_books"][0]["issue_count"] == 4
    assert dash["most_issued_books"][1]["book_id"] == "BK-0001"
    assert dash["most_issued_books"][1]["issue_count"] == 3

    inv = client.get("/api/inventory").get_json()
    assert inv["summary"]["total_copies"] == 30
    assert inv["summary"]["issued_copies"] == 10
    assert inv["summary"]["available_copies"] == 20

    # Export CSV & JSON reports
    csv_res = client.get("/api/reports/export?type=books&format=csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.content_type
    assert "BK-0001" in csv_res.get_data(as_text=True)

    json_res = client.get("/api/reports/export?type=most_issued&format=json")
    assert json_res.status_code == 200
    assert json_res.get_json()["records"][0]["book_id"] == "BK-0003"

    bad_export = client.get("/api/reports/export?type=unknown")
    assert bad_export.status_code == 400


def test_server_restart_persistence_and_corrupted_csv_recovery(data_dir: Path):
    # Boot 1: add book & issue
    app1 = create_app(data_dir=data_dir)
    with app1.test_client() as c1:
        c1.post("/api/books", json=_sample_book(total_copies=4))
        c1.post(
            "/api/issue",
            json={"book_id": "BK-0001", "borrower_id": "MEM-1", "borrower_name": "Jane"},
        )

    # Simulate manual corruption of available_copies in CSV
    with open(data_dir / "books.csv", "r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    rows[0]["available_copies"] = "99"
    with open(data_dir / "books.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=BOOKS_HEADERS)
        writer.writeheader()
        writer.writerows(rows)

    # Boot 2 (server restart): reconciles available_copies = 4 - 1 = 3
    app2 = create_app(data_dir=data_dir)
    with app2.test_client() as c2:
        book = c2.get("/api/books/BK-0001").get_json()["book"]
        assert book["available_copies"] == 3

    # Corrupt file completely -> should recover with backup and valid headers
    (data_dir / "books.csv").write_text("bad,header,only\n1,2,3\n", encoding="utf-8")
    app3 = create_app(data_dir=data_dir)
    with app3.test_client() as c3:
        res = c3.get("/api/books")
        assert res.status_code == 200
        assert res.get_json()["count"] == 0
        backups = list(data_dir.glob("books.corrupted.*.bak"))
        assert len(backups) == 1
