# StockSense — Smart Inventory & Demand Forecasting Platform

StockSense is a full-stack inventory management, sales tracking, analytics, and machine-learning demand forecasting platform built for small and medium-sized businesses (SMEs).

## Problem Statement

SMEs frequently rely on disconnected spreadsheets to track stock levels, supplier deliveries, and daily sales. This leads to:

- Unnoticed low-stock or out-of-stock SKUs causing lost revenue.
- Unaudited manual quantity edits that break inventory valuation accuracy.
- Over-ordering slow-moving items due to guesswork instead of historical demand analysis.

## Proposed Solution

StockSense replaces ad-hoc spreadsheets with a single PostgreSQL-backed platform featuring:

- **Strict ledger-backed inventory:** every stock change writes an immutable `stock_transactions` entry inside the same database transaction.
- **Transactional multi-item sales:** availability is validated atomically with PostgreSQL row-level locking (`SELECT ... FOR UPDATE`), rolling back cleanly on insufficient stock.
- **Leak-free demand forecasting:** a Scikit-learn `RandomForestRegressor` pipeline trained with backward-looking lag/rolling features and evaluated via chronological 80/20 holdout splits.
- **Role-based security:** Argon2id password hashing, JWT access/refresh tokens, HttpOnly browser cookies, and backend RBAC (`admin` and `staff`).

## Key Features

- User registration (first user auto-promoted to Admin), login, logout, token refresh, profile settings, and Admin user management.
- Product catalog CRUD with SKU normalization, search, multi-filter, allow-listed sorting, safe archiving, and minimum stock thresholds.
- Category and supplier directories with contact info, lead times, linked SKU counts, and safe deletion checks.
- Stock-in, stock-out, physical count adjustments, and filterable immutable transaction history.
- Multi-item sales checkout with line-item and order-level discounts, printable receipts, and sales history.
- SaaS dashboard with live KPI cards, 30-day revenue trend, stock health doughnut, category distribution bar chart, and recent activity tables (Chart.js).
- Demand forecasting workbench with MAE/RMSE evaluation metrics, insufficient-data protection, and optional clearly labeled demo seed data.
- Deduplicated notification center (low stock, out of stock, completed sale, reorder recommendation) with periodic HTMX badge polling.
- Six live business analytics reports (`inventory`, `sales`, `stock_movement`, `supplier`, `product_performance`, `forecasting`) with UTF-8 CSV export.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | HTML5, Tailwind CSS, DaisyUI, Alpine.js, HTMX, Chart.js, JavaScript |
| Backend | Python 3.11+, FastAPI, Pydantic v2, Jinja2 |
| Database | PostgreSQL 16 (SQLite supported for isolated automated tests) |
| ORM & Migrations | SQLAlchemy 2.0, Alembic |
| Security | JWT (`python-jose`), Argon2id (`argon2-cffi`), backend RBAC |
| Analytics & ML | Pandas, NumPy, Scikit-learn (`RandomForestRegressor`) |
| Testing | Pytest, HTTPX / FastAPI `TestClient` |

## System Architecture

```text
app/
├── api/            # Versioned REST routers (/api/v1/*)
├── core/           # Security (Argon2id + JWT), RBAC dependencies, exceptions
├── models/         # Normalized SQLAlchemy 2.0 ORM models (9 tables)
├── schemas/        # Pydantic v2 validation and serialization schemas
├── services/       # Domain logic (inventory ledger, sales, forecasting, reports, alerts)
├── static/         # Custom CSS design tokens, API client, Chart.js helpers
├── templates/      # Responsive DaisyUI + Alpine.js + HTMX Jinja2 templates (18 views)
├── config.py       # Environment-backed Pydantic Settings
├── database.py     # Engine, pooling, and request-scoped session dependency
├── web.py          # Server-rendered HTML routes with backend auth guards
└── main.py         # FastAPI application factory and middleware wiring
alembic/            # Database schema migration scripts
scripts/            # Optional demo seeder and comment-audit utilities
tests/              # Automated backend and integration tests
```

## Database Design (PostgreSQL)

Nine normalized relational tables managed via Alembic (`alembic/versions/0001_initial_schema.py`):

1. `users` — account credentials, Argon2id hashes, RBAC role (`admin`/`staff`), active status.
2. `categories` — unique product classifications with safe deletion checks.
3. `suppliers` — vendor contact details, lead times, active status.
4. `products` — unique uppercase SKU, `NUMERIC(12,2)` pricing, check constraints preventing negative stock/prices, threshold indexes.
5. `stock_transactions` — immutable ledger (`stock_in`, `stock_out`, `adjustment`) tracking before/after quantities and optional `is_demo_data` flag.
6. `sales` — receipt headers with subtotal, discount, total, timestamp, and `is_demo_data` flag.
7. `sale_items` — immutable checkout unit prices and line totals (`ON DELETE RESTRICT` on `product_id`).
8. `forecasts` — saved predictions, reorder recommendations, history window, MAE/RMSE metrics, and status.
9. `notifications` — persisted alerts with `dedup_key` index to suppress duplicate unread alerts for unchanged stock conditions.

## Installation & Setup (VS Code)

### 1. Clone and create a virtual environment

```powershell
git clone https://github.com/SasiniSiriwardhana/Stock_Sense.git
cd Stock_Sense
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy `.env.example` to `.env` and set a strong random `SECRET_KEY` and your PostgreSQL `DATABASE_URL`:

```powershell
Copy-Item .env.example .env
```

### 3. Start PostgreSQL and run Alembic migrations

Using Docker Compose (included):

```powershell
docker compose up -d
alembic upgrade head
```

Or point `DATABASE_URL` in `.env` at an existing PostgreSQL 14+ instance and run `alembic upgrade head`.

### 4. (Optional) Load clearly flagged demo data for forecasting exploration

```powershell
python -m scripts.seed_demo_data
```

All seeded sales and stock entries carry `is_demo_data = true` so they remain distinguishable from real business records.

### 5. Run the development server

```powershell
uvicorn app.main:app --reload
```

Open:
- Application UI: `http://127.0.0.1:8000`
- Interactive OpenAPI Docs (Swagger): `http://127.0.0.1:8000/api/docs`
- Health check: `http://127.0.0.1:8000/health`

The **first account** registered on an empty database automatically receives the `admin` role. Subsequent public registrations receive the `staff` role.

## Running Automated Tests

Tests run against an isolated temporary SQLite database per test function with foreign keys enabled so your PostgreSQL database is never touched:

```powershell
python -m pytest -v
```

## Demand Forecasting Methodology

- Aggregates daily unit sales per product into a contiguous calendar time series (missing days filled with `0`).
- Engineers strictly backward-looking features (`lag_1`, `lag_7`, `rolling_7`, `rolling_14`, calendar seasonality, and trend index) using `shift(1)` to avoid target leakage.
- Splits chronologically (80% train / 20% holdout) — never shuffled — to report honest MAE and RMSE metrics.
- Refits on the full available series to forecast the requested horizon (14, 30, 60, or 90 days) and computes `recommended_reorder_qty = max(0, ceil(predicted_demand * safety_factor) - current_stock)`.
- Products with fewer than `FORECAST_MIN_HISTORY_POINTS` daily observations (default `14`) are clearly marked `insufficient_data` rather than outputting fabricated numbers.

## Project Screenshots

Add screenshots of your running local instance inside `docs/screenshots/` after launching the server:

- Operations Dashboard (`dashboard.png`)
- Product Catalog & Detail (`products.png`)
- Multi-item Sales Checkout (`sales.png`)
- Demand Forecasting Workbench (`forecasting.png`)
- Reports & CSV Export (`reports.png`)

## Git Branch Structure

All work was developed on separate feature branches without modifying or pushing to `main`:

1. `feature/project-setup`
2. `feature/authentication`
3. `feature/inventory-management`
4. `feature/dashboard-analytics`
5. `feature/demand-forecasting`
6. `feature/reports-notifications`
7. `feature/testing-ui-polish`
8. `feature/documentation`

## Future Improvements

- Purchase order workflow linked directly to reorder recommendations.
- Multi-warehouse stock locations and inter-warehouse transfers.
- Scheduled background retraining (Celery/APScheduler) and email/Slack alert digests.
- Automated Playwright end-to-end browser verification in GitHub Actions CI.
