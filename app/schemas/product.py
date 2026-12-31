"""Pydantic schemas for product catalog validation and serialized responses."""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProductBase(BaseModel):
    """Core product attributes enforcing non-negative pricing and thresholds."""

    name: str = Field(..., min_length=2, max_length=160)
    sku: str = Field(..., min_length=2, max_length=64)
    description: Optional[str] = Field(default=None, max_length=2000)
    category_id: int = Field(..., gt=0)
    supplier_id: Optional[int] = Field(default=None, gt=0)
    purchase_price: Decimal = Field(..., ge=Decimal("0.00"))
    selling_price: Decimal = Field(..., ge=Decimal("0.00"))
    min_stock_level: int = Field(default=5, ge=0)

    @field_validator("sku")
    @classmethod
    def normalize_sku(cls, value: str) -> str:
        """Trim whitespace and uppercase SKUs so lookups remain deterministic."""
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("SKU cannot be blank.")
        return cleaned


class ProductCreate(ProductBase):
    """Payload for adding a new product; initial stock writes a ledger entry."""

    initial_quantity: int = Field(default=0, ge=0)


class ProductUpdate(BaseModel):
    """Partial update payload; stock quantity is intentionally excluded here.

    Direct quantity mutation is disallowed on product updates so every stock
    change flows through ``inventory_service`` and writes a transaction record.
    """

    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    sku: Optional[str] = Field(default=None, min_length=2, max_length=64)
    description: Optional[str] = Field(default=None, max_length=2000)
    category_id: Optional[int] = Field(default=None, gt=0)
    supplier_id: Optional[int] = Field(default=None, gt=0)
    purchase_price: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))
    selling_price: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))
    min_stock_level: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None

    @field_validator("sku")
    @classmethod
    def normalize_optional_sku(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("SKU cannot be blank.")
        return cleaned


class ProductRead(BaseModel):
    """Serialized product returned by REST APIs including computed stock status."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    sku: str
    description: Optional[str] = None
    category_id: int
    category_name: Optional[str] = None
    supplier_id: Optional[int] = None
    supplier_name: Optional[str] = None
    purchase_price: Decimal
    selling_price: Decimal
    quantity_on_hand: int
    min_stock_level: int
    stock_status: str
    inventory_value: Decimal
    is_active: bool
    created_at: datetime
    updated_at: datetime
