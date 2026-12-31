"""Pydantic schemas for Scikit-learn demand forecasting requests and results."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ForecastRunRequest(BaseModel):
    """Parameters controlling a product-level or catalog-wide forecast run."""

    product_id: Optional[int] = Field(default=None, gt=0)
    forecast_period_days: int = Field(default=30, ge=7, le=180)
    include_demo_data: bool = Field(
        default=True,
        description="Include seeded demo sales history when evaluating trends.",
    )


class ForecastRead(BaseModel):
    """Persisted forecast evaluation alongside current stock and reorder advice."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    forecast_period_days: int
    current_stock_snapshot: int
    historical_demand_total: int
    history_days_used: int
    predicted_demand: int
    recommended_reorder_qty: int
    model_name: str
    mae: Optional[float] = None
    rmse: Optional[float] = None
    status: str
    notes: Optional[str] = None
    generated_at: datetime


class ForecastBatchResponse(BaseModel):
    """Summary returned after generating forecasts for one or more products."""

    generated_count: int
    insufficient_data_count: int
    forecasts: List[ForecastRead]
