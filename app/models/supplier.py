"""Supplier directory ORM model tracking vendor contacts and product sources."""

from datetime import datetime, timezone
from typing import TYPE_CHECKING, List

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.product import Product


def utc_now() -> datetime:
    """Return current UTC timestamp with timezone metadata."""
    return datetime.now(timezone.utc)


class Supplier(Base):
    """External vendor supplying one or more SKUs in the inventory catalog."""

    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False, index=True)
    contact_person: Mapped[str | None] = mapped_column(String(120), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Typical delivery lead time in days, helpful when evaluating reorder urgency
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    # Suppliers linked to products cannot be hard-deleted without reassigning products first
    products: Mapped[List["Product"]] = relationship(
        back_populates="supplier",
        passive_deletes="all",
    )

    def __repr__(self) -> str:
        return f"<Supplier id={self.id} name={self.name!r}>"
