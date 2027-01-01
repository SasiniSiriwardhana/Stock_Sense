"""Multi-warehouse storage allocation and inter-warehouse stock transfer service."""

from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, InsufficientStockError, NotFoundError, ValidationError
from app.models.product import Product
from app.models.user import User
from app.models.warehouse import Warehouse, WarehouseStock
from app.schemas.warehouse import (
    WarehouseAllocateRequest,
    WarehouseCreate,
    WarehouseRead,
    WarehouseStockRead,
    WarehouseTransferRequest,
)
from app.services import audit_service


def list_warehouses(db: Session) -> List[WarehouseRead]:
    warehouses = db.execute(select(Warehouse).order_by(Warehouse.name.asc())).scalars().all()
    results = []
    for wh in warehouses:
        units = db.execute(
            select(func.coalesce(func.sum(WarehouseStock.quantity), 0)).where(
                WarehouseStock.warehouse_id == wh.id
            )
        ).scalar_one()
        results.append(
            WarehouseRead(
                id=wh.id,
                name=wh.name,
                code=wh.code,
                location=wh.location,
                is_active=wh.is_active,
                total_units=int(units),
                created_at=wh.created_at,
            )
        )
    return results


def create_warehouse(db: Session, payload: WarehouseCreate, actor: Optional[User] = None) -> WarehouseRead:
    code = payload.code.strip().upper()
    name = payload.name.strip()
    dup = db.execute(
        select(Warehouse).where((func.lower(Warehouse.name) == name.lower()) | (Warehouse.code == code))
    ).scalar_one_or_none()
    if dup:
        raise ConflictError(f"Warehouse '{name}' or code '{code}' already exists.")
    wh = Warehouse(name=name, code=code, location=payload.location.strip() if payload.location else None)
    db.add(wh)
    db.flush()
    audit_service.log_action(db, "warehouse_created", "warehouse", actor=actor, entity_id=wh.id, details=name)
    db.commit()
    db.refresh(wh)
    return WarehouseRead(
        id=wh.id, name=wh.name, code=wh.code, location=wh.location,
        is_active=wh.is_active, total_units=0, created_at=wh.created_at,
    )


def set_warehouse_stock(
    db: Session,
    payload: WarehouseAllocateRequest,
    actor: Optional[User] = None,
) -> WarehouseStockRead:
    wh = db.get(Warehouse, payload.warehouse_id)
    prod = db.get(Product, payload.product_id)
    if not wh or not prod:
        raise NotFoundError("Warehouse or product not found.")

    row = db.execute(
        select(WarehouseStock).where(
            WarehouseStock.warehouse_id == wh.id,
            WarehouseStock.product_id == prod.id,
        )
    ).scalar_one_or_none()
    if not row:
        row = WarehouseStock(warehouse_id=wh.id, product_id=prod.id, quantity=payload.quantity)
        db.add(row)
    else:
        row.quantity = payload.quantity
    audit_service.log_action(
        db,
        "warehouse_stock_set",
        "warehouse_stock",
        actor=actor,
        entity_id=f"{wh.id}:{prod.id}",
        details=f"Set {prod.sku} at {wh.code} to {payload.quantity}",
    )
    db.commit()
    return WarehouseStockRead(
        warehouse_id=wh.id, warehouse_name=wh.name, product_id=prod.id,
        product_sku=prod.sku, product_name=prod.name, quantity=row.quantity,
    )


def transfer_stock(
    db: Session,
    payload: WarehouseTransferRequest,
    actor: Optional[User] = None,
) -> WarehouseStockRead:
    """Atomically move units from one warehouse location to another."""
    if payload.from_warehouse_id == payload.to_warehouse_id:
        raise ValidationError("Source and destination warehouses must be different.")
    src_wh = db.get(Warehouse, payload.from_warehouse_id)
    dst_wh = db.get(Warehouse, payload.to_warehouse_id)
    prod = db.get(Product, payload.product_id)
    if not src_wh or not dst_wh or not prod:
        raise NotFoundError("Source warehouse, destination warehouse, or product not found.")

    src = db.execute(
        select(WarehouseStock).where(
            WarehouseStock.warehouse_id == src_wh.id,
            WarehouseStock.product_id == prod.id,
        )
    ).scalar_one_or_none()
    available = src.quantity if src else 0
    if available < payload.quantity:
        raise InsufficientStockError(
            f"Insufficient stock of {prod.sku} in {src_wh.code}: available {available}, requested {payload.quantity}."
        )

    dst = db.execute(
        select(WarehouseStock).where(
            WarehouseStock.warehouse_id == dst_wh.id,
            WarehouseStock.product_id == prod.id,
        )
    ).scalar_one_or_none()
    if not dst:
        dst = WarehouseStock(warehouse_id=dst_wh.id, product_id=prod.id, quantity=0)
        db.add(dst)

    src.quantity -= payload.quantity
    dst.quantity += payload.quantity
    audit_service.log_action(
        db,
        "warehouse_transfer",
        "warehouse_stock",
        actor=actor,
        entity_id=f"{src_wh.code}->{dst_wh.code}",
        details=f"Transferred {payload.quantity}x {prod.sku} from {src_wh.code} to {dst_wh.code}",
    )
    db.commit()
    return WarehouseStockRead(
        warehouse_id=dst_wh.id, warehouse_name=dst_wh.name, product_id=prod.id,
        product_sku=prod.sku, product_name=prod.name, quantity=dst.quantity,
    )


def list_warehouse_stock(db: Session, warehouse_id: Optional[int] = None) -> List[WarehouseStockRead]:
    stmt = select(WarehouseStock)
    if warehouse_id:
        stmt = stmt.where(WarehouseStock.warehouse_id == warehouse_id)
    rows = db.execute(stmt).scalars().all()
    return [
        WarehouseStockRead(
            warehouse_id=r.warehouse_id,
            warehouse_name=r.warehouse.name,
            product_id=r.product_id,
            product_sku=r.product.sku,
            product_name=r.product.name,
            quantity=r.quantity,
        )
        for r in rows
    ]
