"""Demand forecast persistence ORM model storing Scikit-learn predictions and metrics."""

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.product import Product


def utc_now() -> datetime:
    """Return current UTC timestamp with timezone metadata."""
    return datetime.now(timezone.utc)


class Forecast(Base):
    """Saved product-level demand forecast along with evaluation error metrics."""

    __tablename__ = "forecasts"
    __table_args__ = (
        CheckConstraint("forecast_period_days > 0", name="ck_forecasts_period_positive"),
        CheckConstraint("predicted_demand >= 0", name="ck_forecasts_predicted_non_negative"),
        CheckConstraint("recommended_reorder_qty >= 0", name="ck_forecasts_reorder_non_negative"),
        Index("ix_forecasts_product_generated", "product_id", "generated_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    forecast_period_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    # Snapshotting current stock lets analysts compare historical reorder advice over time
    current_stock_snapshot: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    historical_demand_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    history_days_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    predicted_demand: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recommended_reorder_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False, default="RandomForestRegressor")
    # Nullable metrics distinguish full ML evaluations from insufficient-data records
    mae: Mapped[float | None] = mapped_column(Float, nullable=True)
    rmse: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    product: Mapped["Product"] = relationship(back_populates="forecasts", lazy="joined")

    def __repr__(self) -> str:
        return (
            f"<Forecast id={self.id} product_id={self.product_id} "
            f"period={self.forecast_period_days}d predicted={self.predicted_demand}>"
        )
