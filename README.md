<<<<<<< HEAD
# LibraCore — Library Management System

A full-stack, responsive **Library Management System** built with **Vanilla HTML5, CSS3, and JavaScript** on the frontend, **Python Flask** on the backend, and persistent **SQLite database storage**.

---

## Table of Contents

- [Project Overview](#project-overview)
- [Features](#features)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Installation & Python Environment Setup (Windows / VS Code)](#installation--python-environment-setup-windows--vs-code)
- [Running the Application](#running-the-application)
- [API Documentation](#api-documentation)
- [CSV File Structure](#csv-file-structure)
- [Testing Instructions](#testing-instructions)

---

## Project Overview

LibraCore provides a modern SaaS-style library administration interface backed by a modular Flask REST API and thread-safe SQLite storage. Every dashboard metric, inventory count, circulation transaction, and analytics chart is computed dynamically from persistent SQLite records (`backend/data/library.db`) with automatic inventory reconciliation.

---

## Features

- **Real-Time Dashboard**: Displays Total Books, Total Copies, Available Copies, Issued Books, Overdue Books, Recent Transactions, and a Top 5 Most-Issued Books chart.
- **Book Catalog Management**: Add, edit, and delete books with automatic `BK-XXXX` ID generation, ISBN-10/ISBN-13 validation, duplicate ISBN prevention, and protection against deleting books with active loans.
- **Dynamic Book Search & Filtering**: Instant search across Book ID, Title, Author, ISBN, and Category, plus availability and sort controls without page reloads.
- **Book Issue Workflow**: Automatic `ISS-XXXX` ID generation, 14-day default due date calculation, stock decrement, out-of-stock prevention, and duplicate active loan checks.
- **Book Return Workflow**: Search active loans, inspect borrower and due-date details, calculate overdue days automatically, restore available stock, and block duplicate returns.
- **Inventory Synchronization**: Tracks total, issued, available, low-stock, and out-of-stock titles using `Available Copies = Total Copies - Currently Issued Copies`.
- **Most-Issued Books Analytics**: Custom SVG bar chart and category breakdown ranking top circulated titles in descending order.
- **Transaction History & Reports**: Filterable ledger (`issued`, `overdue`, `returned`), live report previews, print support, and one-click CSV exports.
- **SQLite Storage**: Automatically creates `library.db`, stores books and transactions in database tables, imports existing CSV records once on first startup, and preserves data across server restarts.
- **Modern Responsive UI**: Collapsible sidebar, mobile navigation drawer, light/dark theme toggle, accessible modals, confirmation dialogs, toast notifications, and offline connection handling.

---

## Technology Stack

- **Frontend**: HTML5, CSS3, Vanilla JavaScript (ES6+), Fetch API, inline SVG charts
- **Backend**: Python 3, Flask, Flask-CORS (optional; built-in CORS header fallback included)
- **Storage**: SQLite via Python's built-in `sqlite3` module

---

## Project Structure

```text
Library_Management_System/
├── frontend/
│   ├── index.html
│   ├── css/
│   │   └── style.css
│   ├── js/
│   │   ├── app.js
│   │   ├── books.js
│   │   ├── transactions.js
│   │   └── dashboard.js
│   └── assets/
│       └── logo.svg
├── backend/
│   ├── app.py
│   ├── routes/
│   │   ├── books.py
│   │   ├── transactions.py
│   │   └── analytics.py
│   ├── services/
│   │   ├── exceptions.py
│   │   ├── book_service.py
│   │   ├── transaction_service.py
│   │   └── analytics_service.py
│   ├── utils/
│   │   ├── csv_handler.py  (legacy CSV import support)
│   │   └── sqlite_handler.py
│   └── data/
│       └── library.db  (created automatically)
├── tests/
│   └── test_library_system.py
├── requirements.txt
└── README.md
```

---

## Installation & Python Environment Setup (Windows / VS Code)

1. **Open the project folder** in VS Code (`File > Open Folder...`).
2. **Open the integrated terminal** (`Ctrl + ~`) and create a virtual environment:

   ```powershell
   python -m venv .venv
   ```

3. **Activate the virtual environment**:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   *(If PowerShell blocks script execution, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first, or use Command Prompt with `.venv\Scripts\activate.bat`.)*

4. **Install dependencies**:

   ```powershell
   python -m pip install -r requirements.txt
   ```

### Dependencies

Defined in `requirements.txt`:
- `Flask>=3.0.0`
- `Flask-CORS>=4.0.0`

---

## Running the Application

### 1. Start the Flask Backend

From the project root directory:

```powershell
python backend/app.py
```

The server starts on `http://127.0.0.1:5000` and automatically initializes `backend/data/library.db` and its `books` and `transactions` tables. Existing CSV files are imported on first startup when the SQLite database is empty.

### 2. Open the Frontend

- **Recommended**: Open your browser to `http://127.0.0.1:5000` (Flask serves `frontend/index.html` and static assets directly).
- **Alternative (VS Code Live Server)**: Open `frontend/index.html` with Live Server (`http://127.0.0.1:5500/frontend/`). The frontend automatically routes API calls to `http://127.0.0.1:5000` (configurable under **Settings > Backend API Base URL**).

---

## API Documentation

All endpoints return JSON (except CSV downloads) with standard HTTP status codes (`200`, `201`, `400`, `404`, `405`, `409`, `500`).

### Books

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/books` | List all books (supports `?category=`, `?availability=available\|out_of_stock`, `?sort=book_id\|title\|author\|year_desc\|available_desc`) |
| `GET` | `/api/books/<book_id>` | Retrieve a single book by Book ID |
| `POST` | `/api/books` | Create a new book (auto-generates `book_id`; validates all fields and ISBN uniqueness) |
| `PUT` | `/api/books/<book_id>` | Update an existing book (syncs `available_copies` with active issues) |
| `DELETE` | `/api/books/<book_id>` | Delete a book (returns `409 Conflict` if copies are currently issued) |
| `GET` | `/api/books/search?q=keyword` | Search books by `book_id`, `title`, `author`, `isbn`, or `category` (supports `&field=`) |

**Example `POST /api/books` Body:**
```json
{
  "title": "Clean Code",
  "author": "Robert C. Martin",
  "isbn": "978-0-13-235088-4",
  "category": "Software Engineering",
  "publisher": "Prentice Hall",
  "publication_year": 2008,
  "total_copies": 4
}
```

### Transactions

| Method | Endpoint | Description |
| --- | --- | --- |
| `POST` | `/api/issue` | Issue a book copy (`book_id`, `borrower_id`, `borrower_name`, optional `issue_date`, `due_date`, `loan_days`) |
| `POST` | `/api/return` | Return an issued book (`issue_id`, optional `return_date`); calculates `overdue_days` and restores stock |
| `GET` | `/api/transactions` | List all transactions (supports `?status=all\|issued\|overdue\|returned` and `?q=`) |
| `GET` | `/api/transactions/active` | List currently active unreturned loans (supports `?q=`) |

### Dashboard, Inventory & Analytics

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/dashboard/stats` | Returns total books, total copies, available copies, issued books, overdue books, recent transactions, and top 5 most-issued books |
| `GET` | `/api/analytics/most-issued` | Returns top most-issued books sorted descending (`?limit=5`) and category circulation breakdown |
| `GET` | `/api/inventory` | Returns inventory summary totals and per-book stock status (`?low_stock_threshold=2`) |

### System & Reports

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Health check returning API status, storage mode, and record counts |
| `GET` | `/api/reports/export` | Export reports (`?type=books\|inventory\|transactions\|overdue\|most_issued` and `&format=csv\|json`) |

---

## Database Structure

### `books` table in `backend/data/library.db`

```csv
book_id,title,author,isbn,category,publisher,publication_year,total_copies,available_copies
```

### `transactions` table in `backend/data/library.db`

```csv
issue_id,book_id,borrower_id,borrower_name,issue_date,due_date,return_date,status
```

---

## Testing Instructions

Run the automated test suite with `pytest` from the project root:

```powershell
python -m pytest -v tests/test_library_system.py
```

The test suite verifies:
1. Automatic SQLite initialization and `/api/health` diagnostics
2. Book creation, editing, deletion, input validation, and duplicate ISBN prevention
3. Search across Book ID, Title, Author, ISBN, and Category
4. Issuing books, 14-day due date defaults, out-of-stock guards, and active-loan delete protection
5. Returning books, overdue day calculations, duplicate return prevention, and stock restoration
6. Dashboard KPIs, inventory formula consistency, most-issued rankings, and CSV/JSON exports
7. Persistence across server restarts using SQLite
=======
# Library-Management-System
>>>>>>> f14f13047b7688fef78e784fc237f6ad754cf3b7
