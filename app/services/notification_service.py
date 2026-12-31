"""Notification and stock-alert service with deduplication against unchanged conditions.

Stock alerts (``low_stock`` and ``out_of_stock``) use a deterministic ``dedup_key``
incorporating product ID and alert type. If an unread alert already exists for
that unchanged condition, no duplicate row is inserted. Once stock recovers
above the minimum threshold, prior unread threshold alerts are auto-resolved.
"""

from typing import List, Optional

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.notification import Notification, NotificationSeverity, NotificationType
from app.models.product import Product
from app.schemas.notification import NotificationRead


def _to_notification_read(row: Notification) -> NotificationRead:
    """Serialize a Notification ORM object with optional product display name."""
    return NotificationRead(
        id=row.id,
        product_id=row.product_id,
        product_name=row.product.name if row.product else None,
        notification_type=row.notification_type,
        severity=row.severity,
        title=row.title,
        message=row.message,
        is_read=row.is_read,
        created_at=row.created_at,
    )


def _create_if_not_duplicate(
    db: Session,
    notification_type: NotificationType,
    severity: NotificationSeverity,
    title: str,
    message: str,
    product_id: Optional[int] = None,
    dedup_key: Optional[str] = None,
) -> Optional[Notification]:
    """Insert a broadcast alert unless an identical unread dedup_key already exists."""
    if dedup_key:
        existing = db.execute(
            select(Notification.id).where(
                Notification.dedup_key == dedup_key,
                Notification.is_read.is_(False),
            )
        ).scalar_one_or_none()
        if existing is not None:
            return None

    alert = Notification(
        user_id=None,
        product_id=product_id,
        notification_type=notification_type,
        severity=severity,
        title=title,
        message=message,
        dedup_key=dedup_key,
        is_read=False,
    )
    db.add(alert)
    return alert


def evaluate_product_stock_alert(db: Session, product: Product, commit: bool = False) -> None:
    """Check a product's stock level and emit or resolve threshold alerts cleanly."""
    if product.quantity_on_hand == 0:
        # Resolve lower-severity low_stock alert if the item escalated to out_of_stock
        db.execute(
            update(Notification)
            .where(
                Notification.dedup_key == f"low_stock:{product.id}",
                Notification.is_read.is_(False),
            )
            .values(is_read=True)
        )
        _create_if_not_duplicate(
            db=db,
            notification_type=NotificationType.OUT_OF_STOCK,
            severity=NotificationSeverity.ERROR,
            title=f"Out of stock: {product.name}",
            message=f"SKU {product.sku} has reached 0 units on hand. Immediate replenishment is recommended.",
            product_id=product.id,
            dedup_key=f"out_of_stock:{product.id}",
        )
    elif product.quantity_on_hand <= product.min_stock_level:
        # Mark any prior out_of_stock alert read once partial restocking restores units above zero
        db.execute(
            update(Notification)
            .where(
                Notification.dedup_key == f"out_of_stock:{product.id}",
                Notification.is_read.is_(False),
            )
            .values(is_read=True)
        )
        # Emit a single unread low-stock alert keyed to this product ID
        _create_if_not_duplicate(
            db=db,
            notification_type=NotificationType.LOW_STOCK,
            severity=NotificationSeverity.WARNING,
            title=f"Low stock: {product.name}",
            message=(
                f"SKU {product.sku} has {product.quantity_on_hand} unit(s) remaining "
                f"(minimum threshold: {product.min_stock_level})."
            ),
            product_id=product.id,
            dedup_key=f"low_stock:{product.id}",
        )
    else:
        # Auto-resolve threshold alerts once stock returns above minimum buffer
        db.execute(
            update(Notification)
            .where(
                Notification.dedup_key.in_([f"low_stock:{product.id}", f"out_of_stock:{product.id}"]),
                Notification.is_read.is_(False),
            )
            .values(is_read=True)
        )

    if commit:
        db.commit()


def emit_sale_notification(db: Session, sale_number: str, total_amount: str, commit: bool = False) -> None:
    """Create a broadcast informational alert confirming a completed sale."""
    _create_if_not_duplicate(
        db=db,
        notification_type=NotificationType.NEW_SALE,
        severity=NotificationSeverity.SUCCESS,
        title=f"New sale completed: {sale_number}",
        message=f"Order {sale_number} totaled ${total_amount} and stock levels were updated.",
        dedup_key=f"new_sale:{sale_number}",
    )
    if commit:
        db.commit()


def emit_reorder_recommendation(
    db: Session,
    product: Product,
    reorder_qty: int,
    horizon_days: int,
    commit: bool = False,
) -> None:
    """Surface an actionable reorder recommendation generated by forecasting."""
    if reorder_qty <= 0:
        return
    _create_if_not_duplicate(
        db=db,
        notification_type=NotificationType.REORDER_RECOMMENDATION,
        severity=NotificationSeverity.WARNING,
        title=f"Reorder suggested: {product.name}",
        message=(
            f"Forecast recommends ordering {reorder_qty} unit(s) of {product.sku} "
            f"for the next {horizon_days} days."
        ),
        product_id=product.id,
        dedup_key=f"reorder:{product.id}:{horizon_days}",
    )
    if commit:
        db.commit()


def list_notifications(db: Session, unread_only: bool = False, limit: int = 100) -> List[NotificationRead]:
    """Return alerts ordered newest first with optional unread filtering."""
    stmt = select(Notification).order_by(Notification.created_at.desc(), Notification.id.desc())
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    rows = db.execute(stmt.limit(min(max(limit, 1), 300))).scalars().all()
    return [_to_notification_read(row) for row in rows]


def get_unread_count(db: Session) -> int:
    """Return total unread notification count for top-bar badge rendering."""
    count = db.execute(select(func.count(Notification.id)).where(Notification.is_read.is_(False))).scalar_one()
    return int(count)


def mark_read(db: Session, notification_id: int) -> NotificationRead:
    """Mark a single notification as read or raise NotFoundError."""
    row = db.get(Notification, notification_id)
    if not row:
        raise NotFoundError("Notification not found.")
    row.is_read = True
    db.commit()
    db.refresh(row)
    return _to_notification_read(row)


def mark_all_read(db: Session) -> int:
    """Mark every currently unread notification as read and return affected count."""
    result = db.execute(
        update(Notification).where(Notification.is_read.is_(False)).values(is_read=True)
    )
    db.commit()
    return int(result.rowcount or 0)
