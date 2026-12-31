"""REST API endpoints for product category management."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin, require_staff_or_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.category import CategoryCreate, CategoryRead, CategoryUpdate
from app.services import category_service

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.get("", response_model=List[CategoryRead])
def list_categories(
    search: Optional[str] = Query(default=None, max_length=100),
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> List[CategoryRead]:
    """List all categories with active product counts."""
    return category_service.list_categories(db, search=search)


@router.get("/{category_id}", response_model=CategoryRead)
def get_category(
    category_id: int,
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> CategoryRead:
    """Retrieve a single category by ID."""
    try:
        return category_service.get_category(db, category_id)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("", response_model=CategoryRead, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CategoryRead:
    """Create a new category (Admin only)."""
    try:
        return category_service.create_category(db, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.patch("/{category_id}", response_model=CategoryRead)
def update_category(
    category_id: int,
    payload: CategoryUpdate,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CategoryRead:
    """Rename or update a category description (Admin only)."""
    try:
        return category_service.update_category(db, category_id, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.delete("/{category_id}")
def delete_category(
    category_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Safely delete an unused category (Admin only)."""
    try:
        category_service.delete_category(db, category_id)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return {"message": "Category deleted successfully."}
