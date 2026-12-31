"""Pydantic schemas for database-driven dashboard KPIs and Chart.js series."""

from decimal import Decimal
from typing import List

from pydantic import BaseModel

from app.schemas.inventory import StockTransactionRead
from app.schemas.sale import SaleRead


class DashboardKPIs(BaseModel):
    """Headline operational counters aggregated directly from live database tables."""

    total_products: int
    total_categories: int
    total_suppliers: int
    total_inventory_value: Decimal
    low_stock_products: int
    out_of_stock_products: int
    total_sales_count: int
    total_sales_revenue: Decimal
    unread_notifications: int


class TimeSeriesPoint(BaseModel):
    """Single labeled observation consumed by Chart.js line or bar charts."""

    label: str
    value: float


class StockHealthSlice(BaseModel):
    """Stock health breakdown bucket rendered in the inventory donut chart."""

    status: str
    count: int


class LowStockItem(BaseModel):
    """Actionable summary row highlighting products below reorder thresholds."""

    id: int
    name: str
    sku: str
    category_name: str
    quantity_on_hand: int
    min_stock_level: int
    stock_status: str


class DashboardSummary(BaseModel):
    """Complete dashboard payload powering KPI cards, charts, and activity feeds."""

    kpis: DashboardKPIs
    sales_trend: List[TimeSeriesPoint]
    category_distribution: List[TimeSeriesPoint]
    stock_health: List[StockHealthSlice]
    low_stock_items: List[LowStockItem]
    recent_transactions: List[StockTransactionRead]
    recent_sales: List[SaleRead]
