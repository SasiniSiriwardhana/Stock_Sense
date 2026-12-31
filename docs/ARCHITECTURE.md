# StockSense Architecture & API Reference

## Layered Architecture

StockSense follows a strict separation of concerns so business invariants remain testable independently of HTTP or HTML templates:

1. **Presentation Layer (`app/templates/`, `app/static/`, `app/web.py`)**
   - Server-rendered Jinja2 views styled with Tailwind CSS + DaisyUI.
   - Alpine.js manages interactive client state (forms, modals, live filtering, sales cart).
   - HTMX refreshes partial UI fragments (such as the unread notification bell badge).
   - Chart.js renders live revenue, stock health, category distribution, and forecast comparison visualizations.
2. **Transport Layer (`app/api/`)**
   - Versioned FastAPI routers under `/api/v1` with Pydantic v2 validation.
   - Enforces authentication and RBAC dependencies (`require_admin`, `require_staff_or_admin`) on every protected endpoint.
3. **Domain Service Layer (`app/services/`)**
   - Encapsulates atomic stock ledger updates, transactional multi-item sales checkout, leak-free Random Forest demand forecasting, alert deduplication, and CSV report generation.
4. **Persistence Layer (`app/models/`, `app/database.py`, `alembic/`)**
   - SQLAlchemy 2.0 declarative models targeting PostgreSQL 14+ with `CheckConstraint`, unique constraints, foreign-key deletion policies (`RESTRICT` / `SET NULL` / `CASCADE`), and composite indexes.

## Key REST API Groups

All protected endpoints accept either an `Authorization: Bearer <token>` header or an `HttpOnly` `access_token` cookie.

- `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/refresh`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`
- `GET/PATCH /api/v1/users/me`, `POST /api/v1/users/me/change-password`, `GET/POST /api/v1/users`, `PATCH /api/v1/users/{id}`
- `GET/POST /api/v1/categories`, `GET/PATCH/DELETE /api/v1/categories/{id}`
- `GET/POST /api/v1/suppliers`, `GET/PATCH/DELETE /api/v1/suppliers/{id}`
- `GET/POST /api/v1/products`, `GET/PATCH/DELETE /api/v1/products/{id}`
- `POST /api/v1/inventory/stock-in`, `POST /api/v1/inventory/stock-out`, `POST /api/v1/inventory/adjust`, `GET /api/v1/inventory/transactions`
- `GET/POST /api/v1/sales`, `GET /api/v1/sales/{id}`
- `GET /api/v1/dashboard/summary`
- `GET /api/v1/forecasts`, `POST /api/v1/forecasts/run`, `POST /api/v1/forecasts/seed-demo`
- `GET /api/v1/notifications`, `GET /api/v1/notifications/unread-count`, `POST /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/mark-all-read`
- `GET /api/v1/reports/{report_type}`, `GET /api/v1/reports/{report_type}/export`

Full interactive OpenAPI documentation is available at `/api/docs` when the server is running.
