"""Server-rendered HTML page routes powered by Jinja2, Tailwind, DaisyUI, and HTMX.

Every authenticated HTML view enforces authentication and role checks on the
backend before rendering templates—never relying solely on hidden sidebar links.
Anonymous visitors are redirected cleanly to ``/login``.
"""

import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.dependencies import optional_current_user
from app.database import get_db
from app.models.user import User, UserRole
from app.services import (
    category_service,
    dashboard_service,
    inventory_service,
    notification_service,
    product_service,
    sales_service,
    supplier_service,
)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

router = APIRouter(include_in_schema=False)


def _redirect_login() -> RedirectResponse:
    """Redirect unauthenticated browser requests to the sign-in screen."""
    return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)


def _require_admin_page(user: Optional[User]) -> Optional[RedirectResponse]:
    """Ensure only authenticated Administrators access privileged SSR pages."""
    if not user:
        return _redirect_login()
    if user.role != UserRole.ADMIN:
        return RedirectResponse(url="/dashboard", status_code=status.HTTP_303_SEE_OTHER)
    return None


@router.get("/", response_class=HTMLResponse)
def root(user: Optional[User] = Depends(optional_current_user)):
    """Route visitors to the dashboard when signed in, otherwise to login."""
    if user:
        return RedirectResponse(url="/dashboard", status_code=status.HTTP_303_SEE_OTHER)
    return _redirect_login()


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, user: Optional[User] = Depends(optional_current_user)):
    """Render the login screen or bounce signed-in users straight to the dashboard."""
    if user:
        return RedirectResponse(url="/dashboard", status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(request, "auth/login.html", {"user": None})


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request, user: Optional[User] = Depends(optional_current_user)):
    """Render the self-service registration screen."""
    if user:
        return RedirectResponse(url="/dashboard", status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(request, "auth/register.html", {"user": None})


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render the main SaaS operations dashboard hydrated with live SQL metrics."""
    if not user:
        return _redirect_login()
    summary = dashboard_service.get_dashboard_summary(db, days=30)
    return templates.TemplateResponse(
        request,
        "dashboard/index.html",
        {"user": user, "active_page": "dashboard", "summary": summary},
    )


@router.get("/partials/notification-badge", response_class=HTMLResponse)
def notification_badge_partial(
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Return an HTMX HTML snippet showing the bell icon plus unread alert count."""
    count = notification_service.get_unread_count(db) if user else 0
    badge_html = (
        f'<span class="badge badge-xs badge-error text-white absolute -top-0.5 -right-0.5">{count}</span>'
        if count > 0
        else ""
    )
    svg_html = (
        '<svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-slate-600" fill="none" '
        'viewBox="0 0 24 24" stroke="currentColor">'
        '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" '
        'd="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 '
        '2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 '
        '17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" /></svg>'
    )
    return HTMLResponse(content=f"{svg_html}{badge_html}")


@router.get("/products", response_class=HTMLResponse)
def products_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render the searchable, filterable product catalog list."""
    if not user:
        return _redirect_login()
    categories = category_service.list_categories(db)
    return templates.TemplateResponse(
        request,
        "products/list.html",
        {"user": user, "active_page": "products", "categories": categories},
    )


@router.get("/products/new", response_class=HTMLResponse)
def product_create_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render the new product form (Admin only)."""
    guard = _require_admin_page(user)
    if guard:
        return guard
    categories = category_service.list_categories(db)
    suppliers = supplier_service.list_suppliers(db, active_only=True)
    return templates.TemplateResponse(
        request,
        "products/form.html",
        {
            "user": user,
            "active_page": "products",
            "product": None,
            "categories": categories,
            "suppliers": suppliers,
        },
    )


@router.get("/products/{product_id}/edit", response_class=HTMLResponse)
def product_edit_page(
    product_id: int,
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render the edit product form pre-populated with current metadata (Admin only)."""
    guard = _require_admin_page(user)
    if guard:
        return guard
    try:
        product = product_service.get_product(db, product_id)
    except Exception:
        raise HTTPException(status_code=404, detail="Product not found.")
    categories = category_service.list_categories(db)
    suppliers = supplier_service.list_suppliers(db, active_only=False)
    return templates.TemplateResponse(
        request,
        "products/form.html",
        {
            "user": user,
            "active_page": "products",
            "product": product,
            "categories": categories,
            "suppliers": suppliers,
        },
    )


@router.get("/products/{product_id}", response_class=HTMLResponse)
def product_detail_page(
    product_id: int,
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render product specifications, stock KPIs, and recent ledger movements."""
    if not user:
        return _redirect_login()
    try:
        product = product_service.get_product(db, product_id)
    except Exception:
        raise HTTPException(status_code=404, detail="Product not found.")
    transactions = inventory_service.list_transactions(db, product_id=product_id, limit=15)
    return templates.TemplateResponse(
        request,
        "products/detail.html",
        {
            "user": user,
            "active_page": "products",
            "product": product,
            "transactions": transactions,
        },
    )


@router.get("/categories", response_class=HTMLResponse)
def categories_page(request: Request, user: Optional[User] = Depends(optional_current_user)):
    """Render the category management grid."""
    if not user:
        return _redirect_login()
    return templates.TemplateResponse(
        request,
        "categories/list.html",
        {"user": user, "active_page": "categories"},
    )


@router.get("/suppliers", response_class=HTMLResponse)
def suppliers_page(request: Request, user: Optional[User] = Depends(optional_current_user)):
    """Render the supplier directory management page."""
    if not user:
        return _redirect_login()
    return templates.TemplateResponse(
        request,
        "suppliers/list.html",
        {"user": user, "active_page": "suppliers"},
    )


@router.get("/suppliers/{supplier_id}", response_class=HTMLResponse)
def supplier_detail_page(
    supplier_id: int,
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render supplier contact details, lead time, and linked SKU inventory."""
    if not user:
        return _redirect_login()
    try:
        supplier = supplier_service.get_supplier(db, supplier_id)
    except Exception:
        raise HTTPException(status_code=404, detail="Supplier not found.")
    products = product_service.list_products(db, supplier_id=supplier_id)
    return templates.TemplateResponse(
        request,
        "suppliers/detail.html",
        {"user": user, "active_page": "suppliers", "supplier": supplier, "products": products},
    )


@router.get("/purchase-orders", response_class=HTMLResponse)
def purchase_orders_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render supplier purchase order management workbench (Admin only)."""
    guard = _require_admin_page(user)
    if guard:
        return guard
    suppliers = supplier_service.list_suppliers(db, active_only=True)
    products = product_service.list_products(db)
    return templates.TemplateResponse(
        request,
        "purchase_orders/index.html",
        {"user": user, "active_page": "purchase_orders", "suppliers": suppliers, "products": products},
    )


@router.get("/customers", response_class=HTMLResponse)
def customers_page(request: Request, user: Optional[User] = Depends(optional_current_user)):
    """Render the customer directory management view."""
    if not user:
        return _redirect_login()
    return templates.TemplateResponse(
        request,
        "customers/index.html",
        {"user": user, "active_page": "customers"},
    )


@router.get("/warehouses", response_class=HTMLResponse)
def warehouses_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render multi-warehouse stock allocations and inter-warehouse transfers."""
    if not user:
        return _redirect_login()
    products = product_service.list_products(db)
    return templates.TemplateResponse(
        request,
        "warehouses/index.html",
        {"user": user, "active_page": "warehouses", "products": products},
    )


@router.get("/audit-logs", response_class=HTMLResponse)
def audit_logs_page(request: Request, user: Optional[User] = Depends(optional_current_user)):
    """Render administrator security and operational audit trail view."""
    guard = _require_admin_page(user)
    if guard:
        return guard
    return templates.TemplateResponse(
        request,
        "audit_logs/index.html",
        {"user": user, "active_page": "audit_logs"},
    )


@router.get("/inventory", response_class=HTMLResponse)
def inventory_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render the stock-in, stock-out, and adjustment workspace."""
    if not user:
        return _redirect_login()
    products = product_service.list_products(db)
    return templates.TemplateResponse(
        request,
        "inventory/manage.html",
        {"user": user, "active_page": "inventory", "products": products},
    )


@router.get("/inventory/transactions", response_class=HTMLResponse)
def inventory_transactions_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render the full immutable stock transaction audit history."""
    if not user:
        return _redirect_login()
    products = product_service.list_products(db, include_inactive=True)
    return templates.TemplateResponse(
        request,
        "inventory/transactions.html",
        {"user": user, "active_page": "transactions", "products": products},
    )


@router.get("/sales/new", response_class=HTMLResponse)
def sale_create_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render the multi-item sales checkout builder."""
    if not user:
        return _redirect_login()
    products = product_service.list_products(db)
    products_payload = [
        {
            "id": p.id,
            "name": p.name,
            "sku": p.sku,
            "selling_price": float(p.selling_price),
            "quantity_on_hand": p.quantity_on_hand,
        }
        for p in products
    ]
    return templates.TemplateResponse(
        request,
        "sales/create.html",
        {
            "user": user,
            "active_page": "sales_new",
            "products_json": json.dumps(products_payload),
        },
    )


@router.get("/sales", response_class=HTMLResponse)
def sales_history_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render the completed sales history table."""
    if not user:
        return _redirect_login()
    sales = sales_service.list_sales(db, limit=200)
    return templates.TemplateResponse(
        request,
        "sales/history.html",
        {"user": user, "active_page": "sales", "sales": sales},
    )


@router.get("/sales/{sale_id}", response_class=HTMLResponse)
def sale_detail_page(
    sale_id: int,
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render an individual printable sale receipt."""
    if not user:
        return _redirect_login()
    try:
        sale = sales_service.get_sale(db, sale_id)
    except Exception:
        raise HTTPException(status_code=404, detail="Sale not found.")
    return templates.TemplateResponse(
        request,
        "sales/detail.html",
        {"user": user, "active_page": "sales", "sale": sale},
    )


@router.get("/forecasts", response_class=HTMLResponse)
def forecasts_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render the Scikit-learn demand forecasting workbench (Admin only)."""
    guard = _require_admin_page(user)
    if guard:
        return guard
    products = product_service.list_products(db)
    return templates.TemplateResponse(
        request,
        "forecasts/index.html",
        {"user": user, "active_page": "forecasts", "products": products},
    )


@router.get("/reports", response_class=HTMLResponse)
def reports_page(
    request: Request,
    user: Optional[User] = Depends(optional_current_user),
    db: Session = Depends(get_db),
):
    """Render the interactive analytics report viewer with CSV export (Admin only)."""
    guard = _require_admin_page(user)
    if guard:
        return guard
    categories = category_service.list_categories(db)
    products = product_service.list_products(db, include_inactive=True)
    return templates.TemplateResponse(
        request,
        "reports/index.html",
        {
            "user": user,
            "active_page": "reports",
            "categories": categories,
            "products": products,
        },
    )


@router.get("/notifications", response_class=HTMLResponse)
def notifications_page(request: Request, user: Optional[User] = Depends(optional_current_user)):
    """Render the alerts and notifications center."""
    if not user:
        return _redirect_login()
    return templates.TemplateResponse(
        request,
        "notifications/index.html",
        {"user": user, "active_page": "notifications"},
    )


@router.get("/users", response_class=HTMLResponse)
def users_page(request: Request, user: Optional[User] = Depends(optional_current_user)):
    """Render the administrator user-management console (Admin only)."""
    guard = _require_admin_page(user)
    if guard:
        return guard
    return templates.TemplateResponse(
        request,
        "users/manage.html",
        {"user": user, "active_page": "users"},
    )


@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request, user: Optional[User] = Depends(optional_current_user)):
    """Render the personal profile and password change settings screen."""
    if not user:
        return _redirect_login()
    return templates.TemplateResponse(
        request,
        "users/profile.html",
        {"user": user, "active_page": "profile"},
    )
