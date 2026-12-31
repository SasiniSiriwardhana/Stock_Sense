"""REST API endpoints for stock-in, stock-out, adjustments, and transaction history."""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin, require_staff_or_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.stock_transaction import TransactionType
from app.models.user import User
from app.schemas.inventory import (
    StockAdjustmentRequest,
    StockMovementRequest,
    StockTransactionRead,
)
from app.services import inventory_service

router = APIRouter(prefix="/inventory", tags=["Inventory"])


@router.post("/stock-in", response_model=StockTransactionRead, status_code=status.HTTP_201_CREATED)
def stock_in(
    payload: StockMovementRequest,
    user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> StockTransactionRead:
    """Receive incoming stock units and append a ledger entry."""
    try:
        return inventory_service.record_stock_in(db, payload, actor=user)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/stock-out", response_model=StockTransactionRead, status_code=status.HTTP_201_CREATED)
def stock_out(
    payload: StockMovementRequest,
    user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> StockTransactionRead:
    """Dispatch stock units while rejecting quantities that would go negative."""
    try:
        return inventory_service.record_stock_out(db, payload, actor=user)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/adjust", response_model=StockTransactionRead, status_code=status.HTTP_201_CREATED)
def adjust_stock(
    payload: StockAdjustmentRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> StockTransactionRead:
    """Reconcile inventory to a verified physical count (Admin only)."""
    try:
        return inventory_service.adjust_stock(db, payload, actor=admin)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/transactions", response_model=List[StockTransactionRead])
def list_transactions(
    product_id: Optional[int] = Query(default=None, gt=0),
    transaction_type: Optional[TransactionType] = Query(default=None),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> List[StockTransactionRead]:
    """Query the immutable inventory movement ledger."""
    return inventory_service.list_transactions(
        db=db,
        product_id=product_id,
        transaction_type=transaction_type,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
