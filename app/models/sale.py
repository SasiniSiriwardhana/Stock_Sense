"""Sales header and line-item ORM models for transactional checkout and analytics.

Each completed ``Sale`` stores immutable unit prices captured at the time of
checkout so later catalog price edits never rewrite historical revenue totals.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, List

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.product import Product
    from app.models.user import User


def utc_now() -> datetime:
    """Return current UTC timestamp with timezone metadata."""
    return datetime.now(timezone.utc)


class Sale(Base):
    """Customer sales order header summarizing totals, discounts, and cashier metadata."""

    __tablename__ = "sales"
    __table_args__ = (
        CheckConstraint("subtotal_amount >= 0", name="ck_sales_subtotal_non_negative"),
        CheckConstraint("discount_amount >= 0", name="ck_sales_discount_non_negative"),
        CheckConstraint("total_amount >= 0", name="ck_sales_total_non_negative"),
        Index("ix_sales_date_demo", "sale_date", "is_demo_data"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    sale_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    customer_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    sale_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    # Explicitly marks seeded demonstration history so users never confuse it with live sales
    is_demo_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    items: Mapped[List["SaleItem"]] = relationship(
        back_populates="sale",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    created_by_user: Mapped["User | None"] = relationship(back_populates="sales")

    def __repr__(self) -> str:
        return f"<Sale id={self.id} number={self.sale_number!r} total={self.total_amount}>"


class SaleItem(Base):
    """Individual product line item inside a completed sale transaction."""

    __tablename__ = "sale_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_sale_items_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="ck_sale_items_unit_price_non_negative"),
        CheckConstraint("discount_amount >= 0", name="ck_sale_items_discount_non_negative"),
        CheckConstraint("line_total >= 0", name="ck_sale_items_line_total_non_negative"),
        Index("ix_sale_items_product_sale", "product_id", "sale_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    sale_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # RESTRICT prevents deleting a product that already appears in financial sales records
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    sale: Mapped["Sale"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship(back_populates="sale_items", lazy="joined")

    def __repr__(self) -> str:
        return f"<SaleItem id={self.id} sale_id={self.sale_id} product_id={self.product_id} qty={self.quantity}>"
