"""Business logic for managing product categories with safe deletion checks."""

from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.category import Category
from app.models.product import Product
from app.schemas.category import CategoryCreate, CategoryRead, CategoryUpdate


def _to_category_read(db: Session, category: Category) -> CategoryRead:
    """Attach live product counts so the UI can warn before category removal."""
    count = db.execute(
        select(func.count(Product.id)).where(Product.category_id == category.id, Product.is_active.is_(True))
    ).scalar_one()
    return CategoryRead(
        id=category.id,
        name=category.name,
        description=category.description,
        product_count=int(count),
        created_at=category.created_at,
        updated_at=category.updated_at,
    )


def list_categories(db: Session, search: Optional[str] = None) -> List[CategoryRead]:
    """Return categories sorted alphabetically with active SKU counts."""
    stmt = select(Category).order_by(Category.name.asc())
    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(Category.name).like(pattern))
    categories = db.execute(stmt).scalars().all()
    return [_to_category_read(db, cat) for cat in categories]


def get_category(db: Session, category_id: int) -> CategoryRead:
    """Fetch a single category by primary key or raise NotFoundError."""
    category = db.get(Category, category_id)
    if not category:
        raise NotFoundError("Category not found.")
    return _to_category_read(db, category)


def create_category(db: Session, payload: CategoryCreate) -> CategoryRead:
    """Create a uniquely named product category."""
    name = payload.name.strip()
    existing = db.execute(
        select(Category).where(func.lower(Category.name) == name.lower())
    ).scalar_one_or_none()
    if existing:
        raise ConflictError(f"Category '{name}' already exists.")

    category = Category(name=name, description=payload.description.strip() if payload.description else None)
    db.add(category)
    db.commit()
    db.refresh(category)
    return _to_category_read(db, category)


def update_category(db: Session, category_id: int, payload: CategoryUpdate) -> CategoryRead:
    """Update a category's name or description while keeping names unique."""
    category = db.get(Category, category_id)
    if not category:
        raise NotFoundError("Category not found.")

    if payload.name is not None:
        new_name = payload.name.strip()
        duplicate = db.execute(
            select(Category).where(func.lower(Category.name) == new_name.lower(), Category.id != category_id)
        ).scalar_one_or_none()
        if duplicate:
            raise ConflictError(f"Category '{new_name}' already exists.")
        category.name = new_name

    if payload.description is not None:
        category.description = payload.description.strip() or None

    db.commit()
    db.refresh(category)
    return _to_category_read(db, category)


def delete_category(db: Session, category_id: int) -> None:
    """Delete a category only if no products remain linked to it."""
    category = db.get(Category, category_id)
    if not category:
        raise NotFoundError("Category not found.")

    linked_count = db.execute(
        select(func.count(Product.id)).where(Product.category_id == category_id)
    ).scalar_one()
    if linked_count > 0:
        raise ConflictError(
            f"Cannot delete category '{category.name}' because {linked_count} product(s) reference it."
        )

    db.delete(category)
    db.commit()
