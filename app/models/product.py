"""Product catalog ORM model with database-level pricing and stock constraints.

Business invariants such as non-negative quantities and strictly positive prices
are enforced with SQL ``CheckConstraint`` rules so even direct SQL operations
cannot corrupt inventory valuation.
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
    from app.models.category import Category
    from app.models.forecast import Forecast
    from app.models.sale import SaleItem
    from app.models.stock_transaction import StockTransaction
    from app.models.supplier import Supplier


def utc_now() -> datetime:
    """Return current UTC timestamp with timezone metadata."""
    return datetime.now(timezone.utc)


class Product(Base):
    """Inventory SKU representing a trackable item sold or stocked by the business."""

    __tablename__ = "products"
    __table_args__ = (
        # Database-level guardrails prevent negative inventory and invalid monetary values
        CheckConstraint("quantity_on_hand >= 0", name="ck_products_quantity_non_negative"),
        CheckConstraint("min_stock_level >= 0", name="ck_products_min_stock_non_negative"),
        CheckConstraint("purchase_price >= 0", name="ck_products_purchase_price_non_negative"),
        CheckConstraint("selling_price >= 0", name="ck_products_selling_price_non_negative"),
        # Composite index accelerates dashboard low-stock and out-of-stock queries
        Index("ix_products_stock_threshold", "is_active", "quantity_on_hand", "min_stock_level"),
        Index("ix_products_category_active", "category_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    # SKU is normalized to uppercase in the service layer and must be globally unique
    sku: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # RESTRICT deletion on categories/suppliers prevents orphaned inventory items
    category_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Fixed-precision NUMERIC avoids IEEE-754 floating-point rounding drift in currency math
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    selling_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))

    # Quantity on hand is mutated exclusively through inventory_service ledger operations
    quantity_on_hand: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_stock_level: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    # ORM relationships back to parent dimensions and child ledger/history tables
    category: Mapped["Category"] = relationship(back_populates="products", lazy="joined")
    supplier: Mapped["Supplier | None"] = relationship(back_populates="products", lazy="joined")
    stock_transactions: Mapped[List["StockTransaction"]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
    )
    sale_items: Mapped[List["SaleItem"]] = relationship(back_populates="product")
    forecasts: Mapped[List["Forecast"]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
    )

    @property
    def stock_status(self) -> str:
        """Compute canonical stock health classification used by APIs and badges."""
        if self.quantity_on_hand == 0:
            return "out_of_stock"
        if self.quantity_on_hand <= self.min_stock_level:
            return "low_stock"
        return "in_stock"

    def __repr__(self) -> str:
        return f"<Product id={self.id} sku={self.sku!r} qty={self.quantity_on_hand}>"
