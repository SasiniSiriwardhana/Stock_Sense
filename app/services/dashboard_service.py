"""Dashboard analytics aggregation service backed strictly by live SQL queries.

No hardcoded or synthetic KPI numbers are returned here. When a database starts
empty, every metric cleanly evaluates to zero and chart arrays remain empty so
the UI can render honest empty states.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.notification import Notification
from app.models.product import Product
from app.models.sale import Sale
from app.models.supplier import Supplier
from app.schemas.dashboard import (
    DashboardKPIs,
    DashboardSummary,
    LowStockItem,
    StockHealthSlice,
    TimeSeriesPoint,
)
from app.services import inventory_service, sales_service


def get_dashboard_summary(db: Session, days: int = 30) -> DashboardSummary:
    """Compute KPI metrics, chart datasets, and recent activity feeds in one call."""
    active_products = db.execute(select(Product).where(Product.is_active.is_(True))).scalars().all()

    total_products = len(active_products)
    total_categories = db.execute(select(func.count(Category.id))).scalar_one()
    total_suppliers = db.execute(select(func.count(Supplier.id)).where(Supplier.is_active.is_(True))).scalar_one()
    unread_notifications = db.execute(
        select(func.count(Notification.id)).where(Notification.is_read.is_(False))
    ).scalar_one()

    total_inventory_value = Decimal("0.00")
    low_stock_count = 0
    out_of_stock_count = 0
    in_stock_count = 0
    category_units: dict[str, int] = defaultdict(int)
    low_stock_items: List[LowStockItem] = []

    for product in active_products:
        total_inventory_value += Decimal(product.purchase_price) * product.quantity_on_hand
        cat_name = product.category.name if product.category else "Uncategorized"
        category_units[cat_name] += product.quantity_on_hand

        if product.quantity_on_hand == 0:
            out_of_stock_count += 1
            low_stock_items.append(
                LowStockItem(
                    id=product.id,
                    name=product.name,
                    sku=product.sku,
                    category_name=cat_name,
                    quantity_on_hand=product.quantity_on_hand,
                    min_stock_level=product.min_stock_level,
                    stock_status="out_of_stock",
                )
            )
        elif product.quantity_on_hand <= product.min_stock_level:
            low_stock_count += 1
            low_stock_items.append(
                LowStockItem(
                    id=product.id,
                    name=product.name,
                    sku=product.sku,
                    category_name=cat_name,
                    quantity_on_hand=product.quantity_on_hand,
                    min_stock_level=product.min_stock_level,
                    stock_status="low_stock",
                )
            )
        else:
            in_stock_count += 1

    # Prioritize out-of-stock SKUs first, then smallest remaining buffers
    low_stock_items.sort(key=lambda item: (0 if item.quantity_on_hand == 0 else 1, item.quantity_on_hand))

    sales_totals = db.execute(
        select(func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0))
    ).one()

    kpis = DashboardKPIs(
        total_products=total_products,
        total_categories=int(total_categories),
        total_suppliers=int(total_suppliers),
        total_inventory_value=total_inventory_value.quantize(Decimal("0.01")),
        low_stock_products=low_stock_count,
        out_of_stock_products=out_of_stock_count,
        total_sales_count=int(sales_totals[0]),
        total_sales_revenue=Decimal(str(sales_totals[1])).quantize(Decimal("0.01")),
        unread_notifications=int(unread_notifications),
    )

    # Aggregate daily revenue over the requested trailing window in Python for dialect parity
    window_days = max(7, min(days, 180))
    start_dt = datetime.now(timezone.utc) - timedelta(days=window_days - 1)
    recent_window_sales = db.execute(
        select(Sale.sale_date, Sale.total_amount).where(Sale.sale_date >= start_dt)
    ).all()

    # Map ISO date strings (YYYY-MM-DD) to summed revenue across multiple receipts per day
    daily_revenue: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for sale_date, amount in recent_window_sales:
        day_key = sale_date.strftime("%Y-%m-%d")
        daily_revenue[day_key] += Decimal(str(amount))

    # Leave sales_trend empty when zero sales exist so UI renders an honest empty state
    sales_trend: List[TimeSeriesPoint] = []
    if recent_window_sales:
        for offset in range(window_days):
            day = (start_dt + timedelta(days=offset)).strftime("%Y-%m-%d")
            # Display compact MM-DD axis labels on Chart.js while retaining full-day ordering
            sales_trend.append(TimeSeriesPoint(label=day[5:], value=float(daily_revenue[day])))

    # Sort categories descending by stocked units so top inventory buckets lead the bar chart
    category_distribution = [
        TimeSeriesPoint(label=label, value=float(units))
        for label, units in sorted(category_units.items(), key=lambda pair: pair[1], reverse=True)
    ]

    # Order slices consistently to match emerald/amber/red status palette in Chart.js
    stock_health = [
        StockHealthSlice(status="In Stock", count=in_stock_count),
        StockHealthSlice(status="Low Stock", count=low_stock_count),
        StockHealthSlice(status="Out of Stock", count=out_of_stock_count),
    ]

    return DashboardSummary(
        kpis=kpis,
        sales_trend=sales_trend,
        category_distribution=category_distribution,
        stock_health=stock_health,
        low_stock_items=low_stock_items[:8],
        recent_transactions=inventory_service.list_transactions(db, limit=6),
        recent_sales=sales_service.list_sales(db, limit=6),
    )
