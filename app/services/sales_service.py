"""Atomic multi-item sales checkout service using fixed-precision Decimal arithmetic.

A sale either succeeds completely (sale header + line items + inventory decrements
+ stock-out ledger records) or rolls back cleanly if any single item fails
availability or discount validation.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import InsufficientStockError, NotFoundError, ValidationError
from app.models.product import Product
from app.models.sale import Sale, SaleItem
from app.models.stock_transaction import TransactionType
from app.models.user import User
from app.schemas.sale import SaleCreate, SaleItemRead, SaleRead
from app.services import notification_service
from app.services.inventory_service import apply_stock_change


def _generate_sale_number(sale_date: datetime) -> str:
    """Create a collision-resistant human-readable receipt identifier."""
    suffix = uuid4().hex[:6].upper()
    return f"SS-{sale_date.strftime('%Y%m%d')}-{suffix}"


def _to_sale_read(sale: Sale) -> SaleRead:
    """Convert a Sale ORM object and its line items into an API response schema."""
    return SaleRead(
        id=sale.id,
        sale_number=sale.sale_number,
        customer_name=sale.customer_name,
        subtotal_amount=sale.subtotal_amount,
        discount_amount=sale.discount_amount,
        total_amount=sale.total_amount,
        notes=sale.notes,
        sale_date=sale.sale_date,
        is_demo_data=sale.is_demo_data,
        created_by_name=sale.created_by_user.full_name if sale.created_by_user else None,
        items=[
            SaleItemRead(
                id=item.id,
                product_id=item.product_id,
                product_name=item.product.name if item.product else None,
                product_sku=item.product.sku if item.product else None,
                quantity=item.quantity,
                unit_price=item.unit_price,
                discount_amount=item.discount_amount,
                line_total=item.line_total,
            )
            for item in sale.items
        ],
        created_at=sale.created_at,
    )


def create_sale(
    db: Session,
    payload: SaleCreate,
    actor: Optional[User] = None,
    is_demo_data: bool = False,
) -> SaleRead:
    """Validate availability, record the sale, deduct stock, and write ledger entries."""
    if not payload.items:
        raise ValidationError("A sale must contain at least one product line item.")

    sale_date = payload.sale_date or datetime.now(timezone.utc)
    sale_number = _generate_sale_number(sale_date)

    # Aggregate requested quantities per product so duplicate rows cannot bypass stock checks
    requested_by_product: Dict[int, int] = {}
    for line in payload.items:
        requested_by_product[line.product_id] = requested_by_product.get(line.product_id, 0) + line.quantity

    # Pre-validate every SKU before writing any header or line-item rows
    products_by_id: Dict[int, Product] = {}
    for product_id, total_qty in requested_by_product.items():
        product = db.get(Product, product_id)
        if not product or not product.is_active:
            raise NotFoundError(f"Product ID {product_id} does not exist or is inactive.")
        if product.quantity_on_hand < total_qty:
            raise InsufficientStockError(
                f"Insufficient stock for '{product.name}' ({product.sku}): "
                f"available {product.quantity_on_hand}, requested {total_qty}."
            )
        products_by_id[product_id] = product

    try:
        subtotal = Decimal("0.00")
        sale_items: List[SaleItem] = []

        for line in payload.items:
            product = products_by_id[line.product_id]
            # Snapshot selling price at checkout time so future price edits preserve past receipts
            unit_price = Decimal(product.selling_price)
            # Round to 2 decimal places with Decimal to prevent binary floating-point drift
            gross_line = (unit_price * line.quantity).quantize(Decimal("0.01"))
            line_discount = Decimal(line.discount_amount).quantize(Decimal("0.01"))

            # Reject negative line totals caused by discounts larger than the gross line price
            if line_discount > gross_line:
                raise ValidationError(
                    f"Discount for '{product.name}' cannot exceed line subtotal ({gross_line})."
                )

            line_total = (gross_line - line_discount).quantize(Decimal("0.01"))
            subtotal += line_total

            sale_items.append(
                SaleItem(
                    product_id=product.id,
                    quantity=line.quantity,
                    unit_price=unit_price,
                    discount_amount=line_discount,
                    line_total=line_total,
                )
            )

        # Ensure order-level discounts also cannot push final receipt total below zero
        order_discount = Decimal(payload.discount_amount).quantize(Decimal("0.01"))
        if order_discount > subtotal:
            raise ValidationError(f"Order discount ({order_discount}) cannot exceed subtotal ({subtotal}).")

        total_amount = (subtotal - order_discount).quantize(Decimal("0.01"))

        sale = Sale(
            sale_number=sale_number,
            customer_name=payload.customer_name.strip() if payload.customer_name else None,
            subtotal_amount=subtotal,
            discount_amount=order_discount,
            total_amount=total_amount,
            notes=payload.notes.strip() if payload.notes else None,
            sale_date=sale_date,
            is_demo_data=is_demo_data,
            created_by_user_id=actor.id if actor else None,
            items=sale_items,
        )
        db.add(sale)
        # Flush assigns sale.id before dependent stock-out entries commit
        db.flush()

        # Deduct stock and emit stock-out ledger records inside the same uncommitted transaction
        for product_id, total_qty in requested_by_product.items():
            apply_stock_change(
                db=db,
                product_id=product_id,
                transaction_type=TransactionType.STOCK_OUT,
                quantity=total_qty,
                actor=actor,
                reference=sale_number,
                reason=f"Sold in order {sale_number}",
                is_demo_data=is_demo_data,
                commit=False,
                created_at=sale_date,
            )

        # Skip live alert feed noise when seeding historical demonstration sales
        if not is_demo_data:
            notification_service.emit_sale_notification(
                db=db,
                sale_number=sale_number,
                total_amount=f"{total_amount:.2f}",
                commit=False,
            )

        db.commit()
        db.refresh(sale)
        return _to_sale_read(sale)
    except Exception:
        # Roll back the entire unit of work on any error so stock and sales stay consistent
        db.rollback()
        raise


def list_sales(
    db: Session,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    limit: int = 200,
) -> List[SaleRead]:
    """Return sales history ordered from most recent to oldest."""
    stmt = select(Sale).order_by(Sale.sale_date.desc(), Sale.id.desc())
    if date_from is not None:
        stmt = stmt.where(Sale.sale_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Sale.sale_date <= date_to)

    sales = db.execute(stmt.limit(min(max(limit, 1), 1000))).scalars().all()
    return [_to_sale_read(sale) for sale in sales]


def get_sale(db: Session, sale_id: int) -> SaleRead:
    """Return full receipt details for a single sale or raise NotFoundError."""
    sale = db.get(Sale, sale_id)
    if not sale:
        raise NotFoundError("Sale record not found.")
    return _to_sale_read(sale)
