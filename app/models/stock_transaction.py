"""Immutable stock movement ledger ORM model.

Every change to ``Product.quantity_on_hand`` MUST write a corresponding row in
``stock_transactions`` within the same database transaction so inventory audits
can reconstruct historical stock levels at any point in time.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.product import Product
    from app.models.user import User


class TransactionType(str, Enum):
    """Supported stock ledger directions."""

    STOCK_IN = "stock_in"
    STOCK_OUT = "stock_out"
    ADJUSTMENT = "adjustment"


def utc_now() -> datetime:
    """Return current UTC timestamp with timezone metadata."""
    return datetime.now(timezone.utc)


class StockTransaction(Base):
    """Audit record documenting every inventory addition, deduction, or reconciliation."""

    __tablename__ = "stock_transactions"
    __table_args__ = (
        # Transaction quantity is always positive; direction is determined by transaction_type
        CheckConstraint("quantity > 0", name="ck_stock_tx_quantity_positive"),
        CheckConstraint("previous_quantity >= 0", name="ck_stock_tx_prev_non_negative"),
        CheckConstraint("new_quantity >= 0", name="ck_stock_tx_new_non_negative"),
        # Composite indexes accelerate product history timelines and date-range reports
        Index("ix_stock_tx_product_created", "product_id", "created_at"),
        Index("ix_stock_tx_type_created", "transaction_type", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_type: Mapped[TransactionType] = mapped_column(
        SAEnum(TransactionType, name="transaction_type_enum", native_enum=False),
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    new_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    # Optional reference connects movements to purchase orders, sale numbers, or recount sheets
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Distinguishes optional demo seed movements from real business transactions
    is_demo_data: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    product: Mapped["Product"] = relationship(back_populates="stock_transactions")
    created_by_user: Mapped["User | None"] = relationship(back_populates="stock_transactions")

    def __repr__(self) -> str:
        return (
            f"<StockTransaction id={self.id} product_id={self.product_id} "
            f"type={self.transaction_type.value} qty={self.quantity}>"
        )
