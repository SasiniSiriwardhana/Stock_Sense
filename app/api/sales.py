"""REST API endpoints for creating sales orders and inspecting sales history."""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_staff_or_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.sale import SaleCreate, SaleRead
from app.services import sales_service

router = APIRouter(prefix="/sales", tags=["Sales"])


@router.post("", response_model=SaleRead, status_code=status.HTTP_201_CREATED)
def create_sale(
    payload: SaleCreate,
    user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> SaleRead:
    """Complete a multi-item sale and deduct product stock atomically."""
    try:
        return sales_service.create_sale(db, payload, actor=user)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("", response_model=List[SaleRead])
def list_sales(
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> List[SaleRead]:
    """List completed sales orders within an optional date window."""
    return sales_service.list_sales(db=db, date_from=date_from, date_to=date_to, limit=limit)


@router.get("/{sale_id}", response_model=SaleRead)
def get_sale(
    sale_id: int,
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> SaleRead:
    """Retrieve line-item details for a single completed sale."""
    try:
        return sales_service.get_sale(db, sale_id)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
