"""Pydantic schemas for supplier registration, editing, and inventory links."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SupplierBase(BaseModel):
    """Shared supplier contact and lead-time validation rules."""

    name: str = Field(..., min_length=2, max_length=150)
    contact_person: Optional[str] = Field(default=None, max_length=120)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=40)
    address: Optional[str] = Field(default=None, max_length=1000)
    lead_time_days: int = Field(default=7, ge=0, le=365)
    is_active: bool = True


class SupplierCreate(SupplierBase):
    """Request schema for adding a new external vendor."""


class SupplierUpdate(BaseModel):
    """Partial update payload for modifying supplier records."""

    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    contact_person: Optional[str] = Field(default=None, max_length=120)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=40)
    address: Optional[str] = Field(default=None, max_length=1000)
    lead_time_days: Optional[int] = Field(default=None, ge=0, le=365)
    is_active: Optional[bool] = None


class SupplierRead(SupplierBase):
    """Response schema enriched with aggregate product count and stock value."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    product_count: int = 0
    total_units_stocked: int = 0
    created_at: datetime
    updated_at: datetime
