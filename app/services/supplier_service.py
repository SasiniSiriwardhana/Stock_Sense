"""Business logic for supplier records and vendor-to-product inventory summaries."""

from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.product import Product
from app.models.supplier import Supplier
from app.schemas.supplier import SupplierCreate, SupplierRead, SupplierUpdate


def _to_supplier_read(db: Session, supplier: Supplier) -> SupplierRead:
    """Enrich supplier record with active SKU count and total stocked units."""
    stats = db.execute(
        select(
            func.count(Product.id),
            func.coalesce(func.sum(Product.quantity_on_hand), 0),
        ).where(Product.supplier_id == supplier.id, Product.is_active.is_(True))
    ).one()
    return SupplierRead(
        id=supplier.id,
        name=supplier.name,
        contact_person=supplier.contact_person,
        email=supplier.email,
        phone=supplier.phone,
        address=supplier.address,
        lead_time_days=supplier.lead_time_days,
        is_active=supplier.is_active,
        product_count=int(stats[0]),
        total_units_stocked=int(stats[1]),
        created_at=supplier.created_at,
        updated_at=supplier.updated_at,
    )


def list_suppliers(db: Session, search: Optional[str] = None, active_only: bool = False) -> List[SupplierRead]:
    """Return suppliers filtered by optional search query and active flag."""
    stmt = select(Supplier).order_by(Supplier.name.asc())
    if active_only:
        stmt = stmt.where(Supplier.is_active.is_(True))
    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Supplier.name).like(pattern)
            | func.lower(func.coalesce(Supplier.contact_person, "")).like(pattern)
            | func.lower(func.coalesce(Supplier.email, "")).like(pattern)
        )
    suppliers = db.execute(stmt).scalars().all()
    return [_to_supplier_read(db, s) for s in suppliers]


def get_supplier(db: Session, supplier_id: int) -> SupplierRead:
    """Fetch a single supplier by primary key or raise NotFoundError."""
    supplier = db.get(Supplier, supplier_id)
    if not supplier:
        raise NotFoundError("Supplier not found.")
    return _to_supplier_read(db, supplier)


def create_supplier(db: Session, payload: SupplierCreate) -> SupplierRead:
    """Register a new vendor while preventing case-insensitive duplicate names."""
    name = payload.name.strip()
    existing = db.execute(
        select(Supplier).where(func.lower(Supplier.name) == name.lower())
    ).scalar_one_or_none()
    if existing:
        raise ConflictError(f"Supplier '{name}' already exists.")

    supplier = Supplier(
        name=name,
        contact_person=payload.contact_person.strip() if payload.contact_person else None,
        email=str(payload.email).strip().lower() if payload.email else None,
        phone=payload.phone.strip() if payload.phone else None,
        address=payload.address.strip() if payload.address else None,
        lead_time_days=payload.lead_time_days,
        is_active=payload.is_active,
    )
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return _to_supplier_read(db, supplier)


def update_supplier(db: Session, supplier_id: int, payload: SupplierUpdate) -> SupplierRead:
    """Update supplier details with uniqueness validation on renamed vendors."""
    supplier = db.get(Supplier, supplier_id)
    if not supplier:
        raise NotFoundError("Supplier not found.")

    if payload.name is not None:
        new_name = payload.name.strip()
        duplicate = db.execute(
            select(Supplier).where(func.lower(Supplier.name) == new_name.lower(), Supplier.id != supplier_id)
        ).scalar_one_or_none()
        if duplicate:
            raise ConflictError(f"Supplier '{new_name}' already exists.")
        supplier.name = new_name

    if payload.contact_person is not None:
        supplier.contact_person = payload.contact_person.strip() or None
    if payload.email is not None:
        supplier.email = str(payload.email).strip().lower() if payload.email else None
    if payload.phone is not None:
        supplier.phone = payload.phone.strip() or None
    if payload.address is not None:
        supplier.address = payload.address.strip() or None
    if payload.lead_time_days is not None:
        supplier.lead_time_days = payload.lead_time_days
    if payload.is_active is not None:
        supplier.is_active = payload.is_active

    db.commit()
    db.refresh(supplier)
    return _to_supplier_read(db, supplier)


def delete_supplier(db: Session, supplier_id: int) -> None:
    """Safely remove a supplier; deactivate if products are still linked to it."""
    supplier = db.get(Supplier, supplier_id)
    if not supplier:
        raise NotFoundError("Supplier not found.")

    linked_products = db.execute(
        select(func.count(Product.id)).where(Product.supplier_id == supplier_id)
    ).scalar_one()
    if linked_products > 0:
        raise ConflictError(
            f"Cannot delete supplier '{supplier.name}' because {linked_products} product(s) reference it."
        )

    db.delete(supplier)
    db.commit()
