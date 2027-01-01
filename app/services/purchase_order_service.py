"""Purchase order lifecycle service with atomic stock-in receiving."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationError
from app.models.product import Product
from app.models.purchase_order import (
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
)
from app.models.stock_transaction import TransactionType
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.purchase_order import (
    PurchaseOrderCreate,
    PurchaseOrderItemRead,
    PurchaseOrderRead,
)
from app.services import audit_service, inventory_service


def _generate_po_number() -> str:
    """Create a collision-resistant purchase order reference code."""
    return f"PO-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid4().hex[:5].upper()}"


def _to_po_read(po: PurchaseOrder) -> PurchaseOrderRead:
    return PurchaseOrderRead(
        id=po.id,
        po_number=po.po_number,
        supplier_id=po.supplier_id,
        supplier_name=po.supplier.name if po.supplier else None,
        status=po.status,
        expected_date=po.expected_date,
        received_at=po.received_at,
        total_amount=po.total_amount,
        notes=po.notes,
        created_by_name=po.created_by_user.full_name if po.created_by_user else None,
        items=[
            PurchaseOrderItemRead(
                id=item.id,
                product_id=item.product_id,
                product_name=item.product.name if item.product else None,
                product_sku=item.product.sku if item.product else None,
                quantity_ordered=item.quantity_ordered,
                unit_cost=item.unit_cost,
                line_total=item.line_total,
            )
            for item in po.items
        ],
        created_at=po.created_at,
        updated_at=po.updated_at,
    )


def list_purchase_orders(db: Session, status: Optional[PurchaseOrderStatus] = None) -> List[PurchaseOrderRead]:
    """List purchase orders ordered newest first with optional status filter."""
    stmt = select(PurchaseOrder).order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.id.desc())
    if status is not None:
        stmt = stmt.where(PurchaseOrder.status == status)
    return [_to_po_read(po) for po in db.execute(stmt).scalars().all()]


def get_purchase_order(db: Session, po_id: int) -> PurchaseOrderRead:
    po = db.get(PurchaseOrder, po_id)
    if not po:
        raise NotFoundError("Purchase order not found.")
    return _to_po_read(po)


def create_purchase_order(db: Session, payload: PurchaseOrderCreate, actor: Optional[User] = None) -> PurchaseOrderRead:
    """Create a draft purchase order validating supplier and product references."""
    supplier = db.get(Supplier, payload.supplier_id)
    if not supplier:
        raise NotFoundError("Selected supplier does not exist.")

    total = Decimal("0.00")
    po_items: List[PurchaseOrderItem] = []
    for line in payload.items:
        product = db.get(Product, line.product_id)
        if not product:
            raise NotFoundError(f"Product ID {line.product_id} was not found.")
        unit_cost = (line.unit_cost if line.unit_cost is not None else Decimal(product.purchase_price)).quantize(
            Decimal("0.01")
        )
        line_total = (unit_cost * line.quantity_ordered).quantize(Decimal("0.01"))
        total += line_total
        po_items.append(
            PurchaseOrderItem(
                product_id=product.id,
                quantity_ordered=line.quantity_ordered,
                unit_cost=unit_cost,
                line_total=line_total,
            )
        )

    po = PurchaseOrder(
        po_number=_generate_po_number(),
        supplier_id=supplier.id,
        status=PurchaseOrderStatus.DRAFT,
        expected_date=payload.expected_date,
        total_amount=total,
        notes=payload.notes.strip() if payload.notes else None,
        created_by_user_id=actor.id if actor else None,
        items=po_items,
    )
    db.add(po)
    db.flush()
    audit_service.log_action(
        db,
        action="purchase_order_created",
        entity_type="purchase_order",
        entity_id=po.id,
        actor=actor,
        details=f"Created {po.po_number} for {supplier.name} totaling ${total:.2f}",
    )
    db.commit()
    db.refresh(po)
    return _to_po_read(po)


def transition_purchase_order(
    db: Session,
    po_id: int,
    new_status: PurchaseOrderStatus,
    actor: Optional[User] = None,
) -> PurchaseOrderRead:
    """Advance PO status; marking RECEIVED atomically writes stock_in ledger entries."""
    po = db.get(PurchaseOrder, po_id)
    if not po:
        raise NotFoundError("Purchase order not found.")

    allowed = {
        PurchaseOrderStatus.DRAFT: {PurchaseOrderStatus.ORDERED, PurchaseOrderStatus.CANCELLED},
        PurchaseOrderStatus.ORDERED: {PurchaseOrderStatus.RECEIVED, PurchaseOrderStatus.CANCELLED},
        PurchaseOrderStatus.RECEIVED: set(),
        PurchaseOrderStatus.CANCELLED: set(),
    }
    if new_status not in allowed[po.status]:
        raise ValidationError(f"Cannot transition purchase order from '{po.status.value}' to '{new_status.value}'.")

    po.status = new_status
    if new_status == PurchaseOrderStatus.RECEIVED:
        po.received_at = datetime.now(timezone.utc)
        for item in po.items:
            inventory_service.apply_stock_change(
                db=db,
                product_id=item.product_id,
                transaction_type=TransactionType.STOCK_IN,
                quantity=item.quantity_ordered,
                actor=actor,
                reference=po.po_number,
                reason=f"Received shipment for purchase order {po.po_number}",
                commit=False,
            )

    audit_service.log_action(
        db,
        action=f"purchase_order_{new_status.value}",
        entity_type="purchase_order",
        entity_id=po.id,
        actor=actor,
        details=f"{po.po_number} marked as {new_status.value}",
    )
    db.commit()
    db.refresh(po)
    return _to_po_read(po)
