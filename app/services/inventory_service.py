"""Transactional inventory ledger service enforcing atomic stock movements.

Strict business rule:
    ``Product.quantity_on_hand`` is NEVER mutated without simultaneously writing
    an immutable ``StockTransaction`` record inside the exact same DB transaction.

Concurrency protection:
    On PostgreSQL, rows are locked with ``SELECT ... FOR UPDATE`` before reading
    and decrementing stock so simultaneous checkouts cannot oversell inventory.
"""

from datetime import datetime
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import InsufficientStockError, NotFoundError, ValidationError
from app.models.product import Product
from app.models.stock_transaction import StockTransaction, TransactionType
from app.models.user import User
from app.schemas.inventory import (
    StockAdjustmentRequest,
    StockMovementRequest,
    StockTransactionRead,
)
from app.services import notification_service


def _lock_product(db: Session, product_id: int) -> Product:
    """Load a product row using row-level locking when supported by the dialect."""
    stmt = select(Product).where(Product.id == product_id)
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        # Acquire pessimistic row lock to serialize concurrent stock mutations
        stmt = stmt.with_for_update()

    product = db.execute(stmt).scalar_one_or_none()
    if not product:
        raise NotFoundError(f"Product with ID {product_id} was not found.")
    return product


def _to_transaction_read(tx: StockTransaction) -> StockTransactionRead:
    """Flatten ORM relationships into an API-friendly transaction summary."""
    return StockTransactionRead(
        id=tx.id,
        product_id=tx.product_id,
        product_name=tx.product.name if tx.product else None,
        product_sku=tx.product.sku if tx.product else None,
        transaction_type=tx.transaction_type,
        quantity=tx.quantity,
        previous_quantity=tx.previous_quantity,
        new_quantity=tx.new_quantity,
        reference=tx.reference,
        reason=tx.reason,
        is_demo_data=tx.is_demo_data,
        created_by_name=tx.created_by_user.full_name if tx.created_by_user else None,
        created_at=tx.created_at,
    )


def apply_stock_change(
    db: Session,
    product_id: int,
    transaction_type: TransactionType,
    quantity: int,
    actor: Optional[User] = None,
    reference: Optional[str] = None,
    reason: Optional[str] = None,
    is_demo_data: bool = False,
    commit: bool = True,
    created_at: Optional[datetime] = None,
) -> StockTransaction:
    """Core atomic helper shared by stock-in, stock-out, and sales checkout.

    Setting ``commit=False`` lets multi-step services (such as ``sales_service``)
    compose multiple stock deductions inside one outer atomic transaction.
    """
    if quantity <= 0:
        raise ValidationError("Movement quantity must be greater than zero.")

    product = _lock_product(db, product_id)
    previous_qty = product.quantity_on_hand

    if transaction_type == TransactionType.STOCK_IN:
        # Replenishments monotonically increase available on-hand count
        new_qty = previous_qty + quantity
    elif transaction_type == TransactionType.STOCK_OUT:
        # Enforce non-negative stock invariant before mutating product state
        if previous_qty < quantity:
            raise InsufficientStockError(
                f"Insufficient stock for '{product.name}' ({product.sku}): "
                f"available {previous_qty}, requested {quantity}."
            )
        new_qty = previous_qty - quantity
    else:
        raise ValidationError("Use adjust_stock() for physical stock reconciliations.")

    product.quantity_on_hand = new_qty
    # Store before/after snapshots on the ledger row for complete audit traceability
    tx_kwargs = {
        "product_id": product.id,
        "transaction_type": transaction_type,
        "quantity": quantity,
        "previous_quantity": previous_qty,
        "new_quantity": new_qty,
        "reference": reference.strip() if reference else None,
        "reason": reason.strip() if reason else None,
        "is_demo_data": is_demo_data,
        "created_by_user_id": actor.id if actor else None,
    }
    if created_at is not None:
        # Preserve original historical timestamps when importing or seeding demo sales
        tx_kwargs["created_at"] = created_at

    tx = StockTransaction(**tx_kwargs)
    db.add(tx)

    # Evaluate deduplicated low/out-of-stock alerts inside the same transaction
    if not is_demo_data:
        notification_service.evaluate_product_stock_alert(db, product, commit=False)

    if commit:
        db.commit()
        db.refresh(tx)
    else:
        # Flush writes SQL inside the caller's outer transaction so rollback stays atomic
        db.flush()

    return tx


def record_stock_in(db: Session, payload: StockMovementRequest, actor: Optional[User] = None) -> StockTransactionRead:
    """Increase product stock and record a STOCK_IN ledger entry."""
    tx = apply_stock_change(
        db=db,
        product_id=payload.product_id,
        transaction_type=TransactionType.STOCK_IN,
        quantity=payload.quantity,
        actor=actor,
        reference=payload.reference,
        reason=payload.reason or "Inventory replenishment",
        commit=True,
    )
    return _to_transaction_read(tx)


def record_stock_out(db: Session, payload: StockMovementRequest, actor: Optional[User] = None) -> StockTransactionRead:
    """Decrease product stock safely after verifying sufficient on-hand units."""
    tx = apply_stock_change(
        db=db,
        product_id=payload.product_id,
        transaction_type=TransactionType.STOCK_OUT,
        quantity=payload.quantity,
        actor=actor,
        reference=payload.reference,
        reason=payload.reason or "Manual stock dispatch",
        commit=True,
    )
    return _to_transaction_read(tx)


def adjust_stock(db: Session, payload: StockAdjustmentRequest, actor: Optional[User] = None) -> StockTransactionRead:
    """Reconcile product stock to an exact verified physical count."""
    product = _lock_product(db, payload.product_id)
    previous_qty = product.quantity_on_hand
    delta = abs(payload.new_quantity - previous_qty)

    if delta == 0:
        raise ValidationError(
            f"Physical count matches current system quantity ({previous_qty}); no adjustment needed."
        )

    product.quantity_on_hand = payload.new_quantity
    tx = StockTransaction(
        product_id=product.id,
        transaction_type=TransactionType.ADJUSTMENT,
        quantity=delta,
        previous_quantity=previous_qty,
        new_quantity=payload.new_quantity,
        reference=payload.reference.strip() if payload.reference else "MANUAL-COUNT",
        reason=payload.reason.strip(),
        created_by_user_id=actor.id if actor else None,
    )
    db.add(tx)
    notification_service.evaluate_product_stock_alert(db, product, commit=False)
    db.commit()
    db.refresh(tx)
    return _to_transaction_read(tx)


def list_transactions(
    db: Session,
    product_id: Optional[int] = None,
    transaction_type: Optional[TransactionType] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    limit: int = 200,
) -> List[StockTransactionRead]:
    """Retrieve stock movement ledger rows filtered by product, type, or date range."""
    stmt = select(StockTransaction).order_by(StockTransaction.created_at.desc(), StockTransaction.id.desc())
    if product_id is not None:
        stmt = stmt.where(StockTransaction.product_id == product_id)
    if transaction_type is not None:
        stmt = stmt.where(StockTransaction.transaction_type == transaction_type)
    if date_from is not None:
        stmt = stmt.where(StockTransaction.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(StockTransaction.created_at <= date_to)

    stmt = stmt.limit(min(max(limit, 1), 1000))
    rows = db.execute(stmt).scalars().all()
    return [_to_transaction_read(tx) for tx in rows]
