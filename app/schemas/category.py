"""Pydantic schemas for category CRUD operations and product counts."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class CategoryBase(BaseModel):
    """Shared validation fields for creating or updating product categories."""

    name: str = Field(..., min_length=2, max_length=100)
    description: Optional[str] = Field(default=None, max_length=1000)


class CategoryCreate(CategoryBase):
    """Request schema to register a new inventory category."""


class CategoryUpdate(BaseModel):
    """Partial update payload for editing an existing category."""

    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    description: Optional[str] = Field(default=None, max_length=1000)


class CategoryRead(CategoryBase):
    """Response schema returning category metadata and linked product count."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    product_count: int = 0
    created_at: datetime
    updated_at: datetime
