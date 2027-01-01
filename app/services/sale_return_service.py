"""Sales return processing service restoring returned units via the inventory ledger."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationError
from app.models.sale import Sale
from app.models.sale_return import SaleReturn, SaleReturnItem
from app.models.stock_transaction import TransactionType
from app.models.user import User
from app.schemas.sale_return import (
    SaleReturnCreate,
    SaleReturnItemRead,
    SaleReturnRead,
)
from app.services import audit_service, inventory_service


def _to_return_read(sr: SaleReturn) -> SaleReturnRead:
    return SaleReturnRead(
        id=sr.id,
        return_number=sr.return_number,
        sale_id=sr.sale_id,
        sale_number=sr.sale.sale_number if sr.sale else None,
        refund_amount=sr.refund_amount,
        reason=sr.reason,
        created_by_name=sr.created_by_user.full_name if sr.created_by_user else None,
        items=[
            SaleReturnItemRead(
                id=item.id,
                product_id=item.product_id,
                product_name=item.product.name if item.product else None,
                product_sku=item.product.sku if item.product else None,
                quantity_returned=item.quantity_returned,
                unit_price=item.unit_price,
                line_refund=item.line_refund,
            )
            for item in sr.items
        ],
        created_at=sr.created_at,
    )


def create_sale_return(db: Session, payload: SaleReturnCreate, actor: Optional[User] = None) -> SaleReturnRead:
    """Validate returned quantities against sold minus already-returned units and restock."""
    sale = db.get(Sale, payload.sale_id)
    if not sale:
        raise NotFoundError("Original sale not found.")

    sold_by_product: Dict[int, tuple[int, Decimal]] = {
        item.product_id: (item.quantity, Decimal(item.unit_price)) for item in sale.items
    }

    already_returned_rows = db.execute(
        select(SaleReturnItem.product_id, func.coalesce(func.sum(SaleReturnItem.quantity_returned), 0))
        .join(SaleReturn, SaleReturn.id == SaleReturnItem.sale_return_id)
        .where(SaleReturn.sale_id == sale.id)
        .group_by(SaleReturnItem.product_id)
    ).all()
    already_returned = {pid: int(qty) for pid, qty in already_returned_rows}

    refund_total = Decimal("0.00")
    return_items: List[SaleReturnItem] = []

    for line in payload.items:
        if line.product_id not in sold_by_product:
            raise ValidationError(f"Product ID {line.product_id} was not part of sale {sale.sale_number}.")
        sold_qty, unit_price = sold_by_product[line.product_id]
        remaining = sold_qty - already_returned.get(line.product_id, 0)
        if line.quantity_returned > remaining:
            raise ValidationError(
                f"Cannot return {line.quantity_returned} unit(s) for product ID {line.product_id}; "
                f"only {remaining} unit(s) remain returnable."
            )
        line_refund = (unit_price * line.quantity_returned).quantize(Decimal("0.01"))
        refund_total += line_refund
        return_items.append(
            SaleReturnItem(
                product_id=line.product_id,
                quantity_returned=line.quantity_returned,
                unit_price=unit_price,
                line_refund=line_refund,
            )
        )

    return_number = f"RET-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid4().hex[:5].upper()}"
    sr = SaleReturn(
        return_number=return_number,
        sale_id=sale.id,
        refund_amount=refund_total,
        reason=payload.reason.strip() if payload.reason else None,
        created_by_user_id=actor.id if actor else None,
        items=return_items,
    )
    db.add(sr)
    db.flush()

    for item in return_items:
        inventory_service.apply_stock_change(
            db=db,
            product_id=item.product_id,
            transaction_type=TransactionType.STOCK_IN,
            quantity=item.quantity_returned,
            actor=actor,
            reference=return_number,
            reason=f"Customer return against {sale.sale_number}",
            commit=False,
        )

    audit_service.log_action(
        db,
        action="sale_return_created",
        entity_type="sale_return",
        entity_id=sr.id,
        actor=actor,
        details=f"Processed {return_number} for {sale.sale_number} (${refund_total:.2f})",
    )
    db.commit()
    db.refresh(sr)
    return _to_return_read(sr)


def list_sale_returns(db: Session, limit: int = 100) -> List[SaleReturnRead]:
    rows = (
        db.execute(select(SaleReturn).order_by(SaleReturn.created_at.desc()).limit(limit))
        .scalars()
        .all()
    )
    return [_to_return_read(r) for r in rows]
