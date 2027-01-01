"""REST API endpoints for customer directory management."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin, require_staff_or_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.customer import CustomerCreate, CustomerRead, CustomerUpdate
from app.services import customer_service

router = APIRouter(prefix="/customers", tags=["Customers"])


@router.get("", response_model=List[CustomerRead])
def list_customers(
    search: Optional[str] = Query(default=None, max_length=120),
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> List[CustomerRead]:
    """Search and list registered customers with order counts."""
    return customer_service.list_customers(db, search=search)


@router.post("", response_model=CustomerRead, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> CustomerRead:
    """Register a new customer profile."""
    try:
        return customer_service.create_customer(db, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.patch("/{customer_id}", response_model=CustomerRead)
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CustomerRead:
    """Update customer profile information (Admin only)."""
    try:
        return customer_service.update_customer(db, customer_id, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.delete("/{customer_id}")
def delete_customer(
    customer_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Remove a customer record (Admin only)."""
    try:
        customer_service.delete_customer(db, customer_id)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return {"message": "Customer deleted successfully."}
