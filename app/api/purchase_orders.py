"""REST API endpoints for supplier purchase orders and shipment receiving."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.purchase_order import PurchaseOrderStatus
from app.models.user import User
from app.schemas.purchase_order import PurchaseOrderCreate, PurchaseOrderRead
from app.services import purchase_order_service

router = APIRouter(prefix="/purchase-orders", tags=["Purchase Orders"])


@router.get("", response_model=List[PurchaseOrderRead])
def list_orders(
    status_filter: Optional[PurchaseOrderStatus] = Query(default=None, alias="status"),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> List[PurchaseOrderRead]:
    """List supplier purchase orders optionally filtered by status."""
    return purchase_order_service.list_purchase_orders(db, status=status_filter)


@router.get("/{po_id}", response_model=PurchaseOrderRead)
def get_order(
    po_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PurchaseOrderRead:
    """Retrieve full details for a single purchase order."""
    try:
        return purchase_order_service.get_purchase_order(db, po_id)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("", response_model=PurchaseOrderRead, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: PurchaseOrderCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PurchaseOrderRead:
    """Create a draft supplier purchase order (Admin only)."""
    try:
        return purchase_order_service.create_purchase_order(db, payload, actor=admin)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/{po_id}/status/{new_status}", response_model=PurchaseOrderRead)
def update_order_status(
    po_id: int,
    new_status: PurchaseOrderStatus,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PurchaseOrderRead:
    """Transition PO lifecycle state; receiving automatically adds stock to inventory."""
    try:
        return purchase_order_service.transition_purchase_order(db, po_id, new_status, actor=admin)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
