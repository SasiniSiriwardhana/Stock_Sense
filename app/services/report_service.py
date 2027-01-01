"""Business analytics reporting service covering all six StockSense reports plus CSV export."""

import csv
from datetime import datetime
from decimal import Decimal
import io
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ValidationError
from app.models.forecast import Forecast
from app.models.product import Product
from app.models.sale import Sale, SaleItem
from app.models.stock_transaction import StockTransaction
from app.models.supplier import Supplier
from app.schemas.report import ReportResponse


def build_report(
    db: Session,
    report_type: str,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    category_id: Optional[int] = None,
    product_id: Optional[int] = None,
) -> ReportResponse:
    """Dispatch report generation to the requested live SQL analytics builder."""
    builders = {
        "inventory": _inventory_report,
        "sales": _sales_report,
        "stock_movement": _stock_movement_report,
        "supplier": _supplier_report,
        "product_performance": _product_performance_report,
        "forecasting": _forecasting_report,
    }
    builder = builders.get(report_type)
    if not builder:
        raise ValidationError(
            f"Unsupported report type '{report_type}'. Expected one of: {', '.join(builders.keys())}."
        )
    return builder(db, date_from=date_from, date_to=date_to, category_id=category_id, product_id=product_id)


def _inventory_report(db: Session, category_id=None, product_id=None, **_kwargs) -> ReportResponse:
    """Summarize active SKU quantities, unit pricing, and cost-based inventory valuation."""
    stmt = select(Product).where(Product.is_active.is_(True)).order_by(Product.name.asc())
    # Apply optional category and product filters directly inside SQL before iteration
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    if product_id:
        stmt = stmt.where(Product.id == product_id)

    rows = []
    for p in db.execute(stmt).scalars().all():
        # Value inventory at purchase cost rather than selling price per accounting convention
        value = (Decimal(p.purchase_price) * p.quantity_on_hand).quantize(Decimal("0.01"))
        rows.append(
            {
                "SKU": p.sku,
                "Product": p.name,
                "Category": p.category.name if p.category else "Uncategorized",
                "Supplier": p.supplier.name if p.supplier else "Unassigned",
                "Quantity": p.quantity_on_hand,
                "Min Stock": p.min_stock_level,
                "Purchase Price": f"{p.purchase_price:.2f}",
                "Selling Price": f"{p.selling_price:.2f}",
                "Inventory Value": f"{value:.2f}",
                "Status": p.stock_status.replace("_", " ").title(),
            }
        )
    return ReportResponse(
        report_type="inventory",
        title="Inventory Valuation & Stock Report",
        columns=[
            "SKU", "Product", "Category", "Supplier", "Quantity",
            "Min Stock", "Purchase Price", "Selling Price", "Inventory Value", "Status",
        ],
        rows=rows,
        row_count=len(rows),
    )


def _sales_report(db: Session, date_from=None, date_to=None, **_kwargs) -> ReportResponse:
    """List completed sales orders within an optional date window, flagging demo records."""
    stmt = select(Sale).order_by(Sale.sale_date.desc())
    if date_from:
        stmt = stmt.where(Sale.sale_date >= date_from)
    if date_to:
        stmt = stmt.where(Sale.sale_date <= date_to)

    rows = [
        {
            "Receipt": sale.sale_number,
            "Date": sale.sale_date.strftime("%Y-%m-%d %H:%M"),
            "Customer": sale.customer_name or "Walk-in",
            "Line Items": len(sale.items),
            "Subtotal": f"{sale.subtotal_amount:.2f}",
            "Discount": f"{sale.discount_amount:.2f}",
            "Total": f"{sale.total_amount:.2f}",
            "Data Source": "Demo Seed" if sale.is_demo_data else "Live",
        }
        for sale in db.execute(stmt).scalars().all()
    ]
    return ReportResponse(
        report_type="sales",
        title="Sales Summary Report",
        columns=["Receipt", "Date", "Customer", "Line Items", "Subtotal", "Discount", "Total", "Data Source"],
        rows=rows,
        row_count=len(rows),
    )


def _stock_movement_report(db: Session, date_from=None, date_to=None, product_id=None, **_kwargs) -> ReportResponse:
    """Export recent immutable stock-in, stock-out, and reconciliation ledger entries."""
    # Cap export rows at 500 to keep synchronous HTTP responses responsive
    stmt = select(StockTransaction).order_by(StockTransaction.created_at.desc()).limit(500)
    if date_from:
        stmt = stmt.where(StockTransaction.created_at >= date_from)
    if date_to:
        stmt = stmt.where(StockTransaction.created_at <= date_to)
    if product_id:
        stmt = stmt.where(StockTransaction.product_id == product_id)

    rows = [
        {
            "Timestamp": tx.created_at.strftime("%Y-%m-%d %H:%M"),
            "SKU": tx.product.sku if tx.product else "—",
            "Product": tx.product.name if tx.product else "—",
            "Type": tx.transaction_type.value.replace("_", " ").title(),
            "Quantity": tx.quantity,
            "Before": tx.previous_quantity,
            "After": tx.new_quantity,
            "Reference": tx.reference or "—",
            "Reason": tx.reason or "—",
        }
        for tx in db.execute(stmt).scalars().all()
    ]
    return ReportResponse(
        report_type="stock_movement",
        title="Stock Movement Audit Report",
        columns=["Timestamp", "SKU", "Product", "Type", "Quantity", "Before", "After", "Reference", "Reason"],
        rows=rows,
        row_count=len(rows),
    )


def _supplier_report(db: Session, **_kwargs) -> ReportResponse:
    """Aggregate linked SKU counts, total stocked units, and inventory cost per vendor."""
    suppliers = db.execute(select(Supplier).order_by(Supplier.name.asc())).scalars().all()
    rows = []
    for sup in suppliers:
        products = db.execute(
            select(Product).where(Product.supplier_id == sup.id, Product.is_active.is_(True))
        ).scalars().all()
        total_units = sum(p.quantity_on_hand for p in products)
        total_value = sum(Decimal(p.purchase_price) * p.quantity_on_hand for p in products)
        rows.append(
            {
                "Supplier": sup.name,
                "Contact": sup.contact_person or "—",
                "Email": sup.email or "—",
                "Phone": sup.phone or "—",
                "Lead Time (Days)": sup.lead_time_days,
                "Linked SKUs": len(products),
                "Stocked Units": total_units,
                "Inventory Value": f"{total_value:.2f}",
            }
        )
    return ReportResponse(
        report_type="supplier",
        title="Supplier Inventory Report",
        columns=[
            "Supplier", "Contact", "Email", "Phone", "Lead Time (Days)",
            "Linked SKUs", "Stocked Units", "Inventory Value",
        ],
        rows=rows,
        row_count=len(rows),
    )


def _product_performance_report(db: Session, category_id=None, product_id=None, **_kwargs) -> ReportResponse:
    """Rank active products by gross sales revenue using an outer join so zero-sale SKUs appear."""
    stmt = (
        select(
            Product.sku,
            Product.name,
            func.coalesce(func.sum(SaleItem.quantity), 0).label("units_sold"),
            func.coalesce(func.sum(SaleItem.line_total), 0).label("revenue"),
            Product.quantity_on_hand,
        )
        .outerjoin(SaleItem, SaleItem.product_id == Product.id)
        .where(Product.is_active.is_(True))
        # Group by primary key so PostgreSQL satisfies strict GROUP BY validation rules
        .group_by(Product.id)
        .order_by(func.coalesce(func.sum(SaleItem.line_total), 0).desc())
    )
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    if product_id:
        stmt = stmt.where(Product.id == product_id)

    rows = [
        {
            "SKU": sku,
            "Product": name,
            "Units Sold": int(units_sold),
            "Gross Revenue": f"{Decimal(str(revenue)):.2f}",
            "Remaining Stock": int(on_hand),
        }
        for sku, name, units_sold, revenue, on_hand in db.execute(stmt).all()
    ]
    return ReportResponse(
        report_type="product_performance",
        title="Product Sales Performance Report",
        columns=["SKU", "Product", "Units Sold", "Gross Revenue", "Remaining Stock"],
        rows=rows,
        row_count=len(rows),
    )


def _forecasting_report(db: Session, product_id=None, **_kwargs) -> ReportResponse:
    """Export recent ML demand forecasts alongside MAE/RMSE evaluation error metrics."""
    stmt = select(Forecast).order_by(Forecast.generated_at.desc()).limit(200)
    if product_id:
        stmt = stmt.where(Forecast.product_id == product_id)

    rows = [
        {
            "SKU": f.product.sku if f.product else "—",
            "Product": f.product.name if f.product else "—",
            "Horizon (Days)": f.forecast_period_days,
            "Stock Snapshot": f.current_stock_snapshot,
            "Historical Demand": f.historical_demand_total,
            "Predicted Demand": f.predicted_demand,
            "Reorder Qty": f.recommended_reorder_qty,
            "MAE": f"{f.mae:.3f}" if f.mae is not None else "N/A",
            "RMSE": f"{f.rmse:.3f}" if f.rmse is not None else "N/A",
            "Status": f.status.replace("_", " ").title(),
        }
        for f in db.execute(stmt).scalars().all()
    ]
    return ReportResponse(
        report_type="forecasting",
        title="Demand Forecasting Report",
        columns=[
            "SKU", "Product", "Horizon (Days)", "Stock Snapshot", "Historical Demand",
            "Predicted Demand", "Reorder Qty", "MAE", "RMSE", "Status",
        ],
        rows=rows,
        row_count=len(rows),
    )


def export_report_to_csv(report: ReportResponse) -> str:
    """Serialize a structured ReportResponse into RFC-4180 CSV text for download."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=report.columns)
    writer.writeheader()
    for row in report.rows:
        writer.writerow(row)
    return buffer.getvalue()
