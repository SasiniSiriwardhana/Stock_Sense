"""REST API endpoints for supplier management and product-source lookup."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin, require_staff_or_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.supplier import SupplierCreate, SupplierRead, SupplierUpdate
from app.services import supplier_service

router = APIRouter(prefix="/suppliers", tags=["Suppliers"])


@router.get("", response_model=List[SupplierRead])
def list_suppliers(
    search: Optional[str] = Query(default=None, max_length=100),
    active_only: bool = Query(default=False),
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> List[SupplierRead]:
    """List suppliers with linked SKU counts and total stocked units."""
    return supplier_service.list_suppliers(db, search=search, active_only=active_only)


@router.get("/{supplier_id}", response_model=SupplierRead)
def get_supplier(
    supplier_id: int,
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> SupplierRead:
    """Fetch a single supplier record by ID."""
    try:
        return supplier_service.get_supplier(db, supplier_id)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("", response_model=SupplierRead, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreate,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SupplierRead:
    """Register a new vendor (Admin only)."""
    try:
        return supplier_service.create_supplier(db, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.patch("/{supplier_id}", response_model=SupplierRead)
def update_supplier(
    supplier_id: int,
    payload: SupplierUpdate,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SupplierRead:
    """Edit supplier contact details or active flag (Admin only)."""
    try:
        return supplier_service.update_supplier(db, supplier_id, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.delete("/{supplier_id}")
def delete_supplier(
    supplier_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Safely delete an unreferenced supplier (Admin only)."""
    try:
        supplier_service.delete_supplier(db, supplier_id)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return {"message": "Supplier deleted successfully."}
