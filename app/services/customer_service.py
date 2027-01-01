"""Service layer for managing customer profiles and computing order counts."""

from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.customer import Customer
from app.models.sale import Sale
from app.schemas.customer import CustomerCreate, CustomerRead, CustomerUpdate


def _to_customer_read(db: Session, customer: Customer) -> CustomerRead:
    order_count = db.execute(
        select(func.count(Sale.id)).where(func.lower(Sale.customer_name) == customer.full_name.lower())
    ).scalar_one()
    return CustomerRead(
        id=customer.id,
        full_name=customer.full_name,
        email=customer.email,
        phone=customer.phone,
        address=customer.address,
        notes=customer.notes,
        is_active=customer.is_active,
        order_count=int(order_count),
        created_at=customer.created_at,
        updated_at=customer.updated_at,
    )


def list_customers(db: Session, search: Optional[str] = None) -> List[CustomerRead]:
    stmt = select(Customer).order_by(Customer.full_name.asc())
    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Customer.full_name).like(pattern)
            | func.lower(func.coalesce(Customer.email, "")).like(pattern)
        )
    return [_to_customer_read(db, c) for c in db.execute(stmt).scalars().all()]


def create_customer(db: Session, payload: CustomerCreate) -> CustomerRead:
    email = str(payload.email).strip().lower() if payload.email else None
    if email:
        existing = db.execute(select(Customer).where(Customer.email == email)).scalar_one_or_none()
        if existing:
            raise ConflictError(f"Customer with email '{email}' already exists.")
    customer = Customer(
        full_name=payload.full_name.strip(),
        email=email,
        phone=payload.phone.strip() if payload.phone else None,
        address=payload.address.strip() if payload.address else None,
        notes=payload.notes.strip() if payload.notes else None,
        is_active=payload.is_active,
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return _to_customer_read(db, customer)


def update_customer(db: Session, customer_id: int, payload: CustomerUpdate) -> CustomerRead:
    customer = db.get(Customer, customer_id)
    if not customer:
        raise NotFoundError("Customer not found.")
    if payload.email is not None:
        email = str(payload.email).strip().lower() if payload.email else None
        if email and email != customer.email:
            dup = db.execute(select(Customer).where(Customer.email == email, Customer.id != customer_id)).scalar_one_or_none()
            if dup:
                raise ConflictError(f"Customer with email '{email}' already exists.")
        customer.email = email
    if payload.full_name is not None:
        customer.full_name = payload.full_name.strip()
    if payload.phone is not None:
        customer.phone = payload.phone.strip() or None
    if payload.address is not None:
        customer.address = payload.address.strip() or None
    if payload.notes is not None:
        customer.notes = payload.notes.strip() or None
    if payload.is_active is not None:
        customer.is_active = payload.is_active
    db.commit()
    db.refresh(customer)
    return _to_customer_read(db, customer)


def delete_customer(db: Session, customer_id: int) -> None:
    customer = db.get(Customer, customer_id)
    if not customer:
        raise NotFoundError("Customer not found.")
    db.delete(customer)
    db.commit()
