"""Pydantic schemas for multi-warehouse locations and stock transfers."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class WarehouseCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    code: str = Field(..., min_length=2, max_length=24)
    location: Optional[str] = Field(default=None, max_length=500)


class WarehouseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    location: Optional[str] = None
    is_active: bool
    total_units: int = 0
    created_at: datetime


class WarehouseAllocateRequest(BaseModel):
    warehouse_id: int = Field(..., gt=0)
    product_id: int = Field(..., gt=0)
    quantity: int = Field(..., ge=0)


class WarehouseTransferRequest(BaseModel):
    from_warehouse_id: int = Field(..., gt=0)
    to_warehouse_id: int = Field(..., gt=0)
    product_id: int = Field(..., gt=0)
    quantity: int = Field(..., gt=0)


class WarehouseStockRead(BaseModel):
    warehouse_id: int
    warehouse_name: str
    product_id: int
    product_sku: str
    product_name: str
    quantity: int
