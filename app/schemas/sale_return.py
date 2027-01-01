"""Pydantic schemas for processing partial or full sales returns."""

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class SaleReturnItemCreate(BaseModel):
    product_id: int = Field(..., gt=0)
    quantity_returned: int = Field(..., gt=0)


class SaleReturnCreate(BaseModel):
    sale_id: int = Field(..., gt=0)
    reason: Optional[str] = Field(default=None, max_length=500)
    items: List[SaleReturnItemCreate] = Field(..., min_length=1)


class SaleReturnItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    quantity_returned: int
    unit_price: Decimal
    line_refund: Decimal


class SaleReturnRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    return_number: str
    sale_id: int
    sale_number: Optional[str] = None
    refund_amount: Decimal
    reason: Optional[str] = None
    created_by_name: Optional[str] = None
    items: List[SaleReturnItemRead] = []
    created_at: datetime
