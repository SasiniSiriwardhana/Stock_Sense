"""User account and role-based access control (RBAC) ORM model.

Passwords are stored exclusively as salted Argon2 hashes. Account deactivation
via ``is_active`` preserves historical audit trails on sales and stock movements
without breaking foreign-key integrity.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING, List

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.notification import Notification
    from app.models.sale import Sale
    from app.models.stock_transaction import StockTransaction


class UserRole(str, Enum):
    """Authorization roles enforced on both backend API routes and UI navigation."""

    ADMIN = "admin"
    STAFF = "staff"


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp compatible with PostgreSQL TIMESTAMPTZ."""
    return datetime.now(timezone.utc)


class User(Base):
    """Authenticated platform account linked to inventory and sales audit records."""

    __tablename__ = "users"
    __table_args__ = (
        # Index email lookups since authentication queries by normalized email on every login
        Index("ix_users_email_active", "email", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="user_role_enum", native_enum=False),
        nullable=False,
        default=UserRole.STAFF,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    # One-to-many audit relationships; deleting users is blocked/avoided in favor of deactivation
    stock_transactions: Mapped[List["StockTransaction"]] = relationship(
        back_populates="created_by_user",
        lazy="selectin",
    )
    sales: Mapped[List["Sale"]] = relationship(
        back_populates="created_by_user",
        lazy="selectin",
    )
    notifications: Mapped[List["Notification"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email!r} role={self.role.value}>"
