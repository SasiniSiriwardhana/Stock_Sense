"""Pydantic schemas for supplier purchase order creation and lifecycle updates."""

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.purchase_order import PurchaseOrderStatus


class PurchaseOrderItemCreate(BaseModel):
    """Single SKU line ordered from a supplier."""

    product_id: int = Field(..., gt=0)
    quantity_ordered: int = Field(..., gt=0)
    unit_cost: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))


class PurchaseOrderCreate(BaseModel):
    """Payload to create a draft purchase order for one supplier."""

    supplier_id: int = Field(..., gt=0)
    expected_date: Optional[datetime] = None
    notes: Optional[str] = Field(default=None, max_length=1000)
    items: List[PurchaseOrderItemCreate] = Field(..., min_length=1)


class PurchaseOrderItemRead(BaseModel):
    """Serialized purchase order line item with product metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    quantity_ordered: int
    unit_cost: Decimal
    line_total: Decimal


class PurchaseOrderRead(BaseModel):
    """Full purchase order representation including lifecycle status and items."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    po_number: str
    supplier_id: int
    supplier_name: Optional[str] = None
    status: PurchaseOrderStatus
    expected_date: Optional[datetime] = None
    received_at: Optional[datetime] = None
    total_amount: Decimal
    notes: Optional[str] = None
    created_by_name: Optional[str] = None
    items: List[PurchaseOrderItemRead] = []
    created_at: datetime
    updated_at: datetime
