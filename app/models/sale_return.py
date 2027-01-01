"""Sales return header and line-item ORM models for safe refunds and restocking.

Completing a return writes matching ``stock_in`` ledger entries so returned units
immediately re-enter sellable inventory without overwriting historical sales.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, List

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.product import Product
    from app.models.sale import Sale
    from app.models.user import User


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class SaleReturn(Base):
    """Customer return event referencing an original completed sale."""

    __tablename__ = "sale_returns"
    __table_args__ = (
        CheckConstraint("refund_amount >= 0", name="ck_sale_returns_refund_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    return_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    sale_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sales.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    sale: Mapped["Sale"] = relationship(lazy="joined")
    created_by_user: Mapped["User | None"] = relationship(lazy="joined")
    items: Mapped[List["SaleReturnItem"]] = relationship(
        back_populates="sale_return",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class SaleReturnItem(Base):
    """Returned SKU quantity and refunded unit value."""

    __tablename__ = "sale_return_items"
    __table_args__ = (
        CheckConstraint("quantity_returned > 0", name="ck_return_item_qty_positive"),
        CheckConstraint("unit_price >= 0", name="ck_return_item_price_non_negative"),
        CheckConstraint("line_refund >= 0", name="ck_return_item_refund_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    sale_return_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sale_returns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    quantity_returned: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    line_refund: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    sale_return: Mapped["SaleReturn"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship(lazy="joined")
