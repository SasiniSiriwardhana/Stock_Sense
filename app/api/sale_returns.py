"""REST API endpoints for customer sales returns and refunds."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_staff_or_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.sale_return import SaleReturnCreate, SaleReturnRead
from app.services import sale_return_service

router = APIRouter(prefix="/sale-returns", tags=["Sales Returns"])


@router.get("", response_model=List[SaleReturnRead])
def list_returns(
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> List[SaleReturnRead]:
    return sale_return_service.list_sale_returns(db)


@router.post("", response_model=SaleReturnRead, status_code=status.HTTP_201_CREATED)
def create_return(
    payload: SaleReturnCreate,
    user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> SaleReturnRead:
    try:
        return sale_return_service.create_sale_return(db, payload, actor=user)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
