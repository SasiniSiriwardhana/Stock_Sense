"""Pydantic schemas for multi-item sales creation and historical inspection."""

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class SaleItemCreate(BaseModel):
    """Single product line submitted inside a checkout request."""

    product_id: int = Field(..., gt=0)
    quantity: int = Field(..., gt=0)
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))


class SaleCreate(BaseModel):
    """Complete sales order payload validated atomically before stock deduction."""

    customer_name: Optional[str] = Field(default=None, max_length=150)
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    notes: Optional[str] = Field(default=None, max_length=1000)
    sale_date: Optional[datetime] = None
    items: List[SaleItemCreate] = Field(..., min_length=1)


class SaleItemRead(BaseModel):
    """Serialized line item carrying snapshot pricing captured at checkout."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    quantity: int
    unit_price: Decimal
    discount_amount: Decimal
    line_total: Decimal


class SaleRead(BaseModel):
    """Full sales receipt returned by history and detail API endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    sale_number: str
    customer_name: Optional[str] = None
    subtotal_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    notes: Optional[str] = None
    sale_date: datetime
    is_demo_data: bool = False
    created_by_name: Optional[str] = None
    items: List[SaleItemRead] = []
    created_at: datetime
