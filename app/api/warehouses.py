"""REST API endpoints for multi-warehouse locations and stock transfers."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin, require_staff_or_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.warehouse import (
    WarehouseAllocateRequest,
    WarehouseCreate,
    WarehouseRead,
    WarehouseStockRead,
    WarehouseTransferRequest,
)
from app.services import warehouse_service

router = APIRouter(prefix="/warehouses", tags=["Warehouses"])


@router.get("", response_model=List[WarehouseRead])
def list_warehouses(
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> List[WarehouseRead]:
    return warehouse_service.list_warehouses(db)


@router.post("", response_model=WarehouseRead, status_code=status.HTTP_201_CREATED)
def create_warehouse(
    payload: WarehouseCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> WarehouseRead:
    try:
        return warehouse_service.create_warehouse(db, payload, actor=admin)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/stock", response_model=List[WarehouseStockRead])
def list_stock(
    warehouse_id: Optional[int] = Query(default=None, gt=0),
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> List[WarehouseStockRead]:
    return warehouse_service.list_warehouse_stock(db, warehouse_id=warehouse_id)


@router.post("/allocate", response_model=WarehouseStockRead)
def allocate_stock(
    payload: WarehouseAllocateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> WarehouseStockRead:
    try:
        return warehouse_service.set_warehouse_stock(db, payload, actor=admin)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/transfer", response_model=WarehouseStockRead)
def transfer_stock(
    payload: WarehouseTransferRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> WarehouseStockRead:
    try:
        return warehouse_service.transfer_stock(db, payload, actor=admin)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
