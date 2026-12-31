"""Pydantic schemas for stock-in, stock-out, adjustment, and ledger history."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.stock_transaction import TransactionType


class StockMovementRequest(BaseModel):
    """Request payload for adding or removing stock units atomically."""

    product_id: int = Field(..., gt=0)
    quantity: int = Field(..., gt=0, description="Number of units to add or remove")
    reference: Optional[str] = Field(default=None, max_length=100)
    reason: Optional[str] = Field(default=None, max_length=500)


class StockAdjustmentRequest(BaseModel):
    """Request payload reconciling on-hand stock to a physically counted target."""

    product_id: int = Field(..., gt=0)
    new_quantity: int = Field(..., ge=0, description="Verified physical count on shelf")
    reference: Optional[str] = Field(default=None, max_length=100)
    reason: str = Field(..., min_length=3, max_length=500)


class StockTransactionRead(BaseModel):
    """Immutable stock movement entry enriched with product and actor names."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    transaction_type: TransactionType
    quantity: int
    previous_quantity: int
    new_quantity: int
    reference: Optional[str] = None
    reason: Optional[str] = None
    is_demo_data: bool = False
    created_by_name: Optional[str] = None
    created_at: datetime
