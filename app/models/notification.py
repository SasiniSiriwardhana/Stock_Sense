"""Notification and inventory alert ORM model with deduplication keys.

The ``dedup_key`` column allows the notification service to suppress duplicate
unread alerts for the exact same unchanged stock condition (for example, when
multiple reads or dashboard refreshes occur while a product stays low on stock).
"""

from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.product import Product
    from app.models.user import User


class NotificationType(str, Enum):
    """Business event categories surfaced in the notification center."""

    LOW_STOCK = "low_stock"
    OUT_OF_STOCK = "out_of_stock"
    INVENTORY_UPDATED = "inventory_updated"
    NEW_SALE = "new_sale"
    REORDER_RECOMMENDATION = "reorder_recommendation"


class NotificationSeverity(str, Enum):
    """Visual urgency level mapped directly to DaisyUI alert/badge colors."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    SUCCESS = "success"


def utc_now() -> datetime:
    """Return current UTC timestamp with timezone metadata."""
    return datetime.now(timezone.utc)


class Notification(Base):
    """Persistent alert shown to administrators and authorized staff."""

    __tablename__ = "notifications"
    __table_args__ = (
        # Speeds up deduplication lookup of unread alerts matching a condition key
        Index("ix_notifications_dedup_read", "dedup_key", "is_read"),
        Index("ix_notifications_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # Null user_id represents a broadcast alert visible to all authorized team members
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    product_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=True, index=True
    )
    notification_type: Mapped[NotificationType] = mapped_column(
        SAEnum(NotificationType, name="notification_type_enum", native_enum=False),
        nullable=False,
    )
    severity: Mapped[NotificationSeverity] = mapped_column(
        SAEnum(NotificationSeverity, name="notification_severity_enum", native_enum=False),
        nullable=False,
        default=NotificationSeverity.INFO,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    dedup_key: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    user: Mapped["User | None"] = relationship(back_populates="notifications")
    product: Mapped["Product | None"] = relationship(lazy="joined")

    def __repr__(self) -> str:
        return f"<Notification id={self.id} type={self.notification_type.value} read={self.is_read}>"
