"""Product catalog service enforcing SKU uniqueness, pricing checks, and safe deletion."""

from decimal import Decimal
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.category import Category
from app.models.product import Product
from app.models.sale import SaleItem
from app.models.stock_transaction import StockTransaction, TransactionType
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.product import ProductCreate, ProductRead, ProductUpdate


def to_product_read(product: Product) -> ProductRead:
    """Serialize an ORM product including computed stock health and inventory value."""
    inventory_value = (product.purchase_price or Decimal("0.00")) * product.quantity_on_hand
    return ProductRead(
        id=product.id,
        name=product.name,
        sku=product.sku,
        description=product.description,
        category_id=product.category_id,
        category_name=product.category.name if product.category else None,
        supplier_id=product.supplier_id,
        supplier_name=product.supplier.name if product.supplier else None,
        purchase_price=product.purchase_price,
        selling_price=product.selling_price,
        quantity_on_hand=product.quantity_on_hand,
        min_stock_level=product.min_stock_level,
        stock_status=product.stock_status,
        inventory_value=inventory_value.quantize(Decimal("0.01")),
        is_active=product.is_active,
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


def list_products(
    db: Session,
    search: Optional[str] = None,
    category_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    stock_status: Optional[str] = None,
    sort_by: str = "name",
    sort_dir: str = "asc",
    include_inactive: bool = False,
) -> List[ProductRead]:
    """Query products with dynamic search, filters, and allow-listed sorting."""
    stmt = select(Product)
    if not include_inactive:
        stmt = stmt.where(Product.is_active.is_(True))

    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Product.name).like(pattern)
            | func.lower(Product.sku).like(pattern)
            | func.lower(func.coalesce(Product.description, "")).like(pattern)
        )

    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if supplier_id is not None:
        stmt = stmt.where(Product.supplier_id == supplier_id)

    if stock_status == "out_of_stock":
        stmt = stmt.where(Product.quantity_on_hand == 0)
    elif stock_status == "low_stock":
        stmt = stmt.where(Product.quantity_on_hand > 0, Product.quantity_on_hand <= Product.min_stock_level)
    elif stock_status == "in_stock":
        stmt = stmt.where(Product.quantity_on_hand > Product.min_stock_level)

    # Whitelist sortable columns to prevent unexpected attribute access
    sort_map = {
        "name": Product.name,
        "sku": Product.sku,
        "quantity": Product.quantity_on_hand,
        "selling_price": Product.selling_price,
        "purchase_price": Product.purchase_price,
        "updated_at": Product.updated_at,
    }
    column = sort_map.get(sort_by, Product.name)
    stmt = stmt.order_by(column.desc() if sort_dir.lower() == "desc" else column.asc())

    products = db.execute(stmt).scalars().all()
    return [to_product_read(p) for p in products]


def get_product(db: Session, product_id: int) -> ProductRead:
    """Return a serialized product or raise NotFoundError."""
    product = db.get(Product, product_id)
    if not product:
        raise NotFoundError("Product not found.")
    return to_product_read(product)


def create_product(db: Session, payload: ProductCreate, actor: Optional[User] = None) -> ProductRead:
    """Create a product and write an opening ledger transaction when initial stock > 0."""
    category = db.get(Category, payload.category_id)
    if not category:
        raise NotFoundError("Selected category does not exist.")

    if payload.supplier_id is not None and not db.get(Supplier, payload.supplier_id):
        raise NotFoundError("Selected supplier does not exist.")

    existing_sku = db.execute(select(Product).where(Product.sku == payload.sku)).scalar_one_or_none()
    if existing_sku:
        raise ConflictError(f"A product with SKU '{payload.sku}' already exists.")

    product = Product(
        name=payload.name.strip(),
        sku=payload.sku,
        description=payload.description.strip() if payload.description else None,
        category_id=payload.category_id,
        supplier_id=payload.supplier_id,
        purchase_price=payload.purchase_price,
        selling_price=payload.selling_price,
        quantity_on_hand=payload.initial_quantity,
        min_stock_level=payload.min_stock_level,
        is_active=True,
    )
    db.add(product)
    db.flush()

    # Invariant: every non-zero stock quantity must be backed by a StockTransaction row
    if payload.initial_quantity > 0:
        opening_tx = StockTransaction(
            product_id=product.id,
            transaction_type=TransactionType.STOCK_IN,
            quantity=payload.initial_quantity,
            previous_quantity=0,
            new_quantity=payload.initial_quantity,
            reference="OPENING-STOCK",
            reason="Initial inventory recorded during product creation.",
            created_by_user_id=actor.id if actor else None,
        )
        db.add(opening_tx)

    db.commit()
    db.refresh(product)
    return to_product_read(product)


def update_product(db: Session, product_id: int, payload: ProductUpdate) -> ProductRead:
    """Update product catalog metadata without mutating on-hand quantity directly."""
    product = db.get(Product, product_id)
    if not product:
        raise NotFoundError("Product not found.")

    if payload.sku is not None and payload.sku != product.sku:
        duplicate = db.execute(
            select(Product).where(Product.sku == payload.sku, Product.id != product_id)
        ).scalar_one_or_none()
        if duplicate:
            raise ConflictError(f"SKU '{payload.sku}' is already assigned to another product.")
        product.sku = payload.sku

    if payload.category_id is not None:
        if not db.get(Category, payload.category_id):
            raise NotFoundError("Selected category does not exist.")
        product.category_id = payload.category_id

    if payload.supplier_id is not None:
        if not db.get(Supplier, payload.supplier_id):
            raise NotFoundError("Selected supplier does not exist.")
        product.supplier_id = payload.supplier_id

    if payload.name is not None:
        product.name = payload.name.strip()
    if payload.description is not None:
        product.description = payload.description.strip() or None
    if payload.purchase_price is not None:
        product.purchase_price = payload.purchase_price
    if payload.selling_price is not None:
        product.selling_price = payload.selling_price
    if payload.min_stock_level is not None:
        product.min_stock_level = payload.min_stock_level
    if payload.is_active is not None:
        product.is_active = payload.is_active

    db.commit()
    db.refresh(product)
    return to_product_read(product)


def delete_product(db: Session, product_id: int) -> str:
    """Delete an unreferenced product, or archive it when historical sales exist.

    Archiving preserves financial reporting accuracy and satisfies the database
    ``RESTRICT`` foreign key on ``sale_items.product_id``.
    """
    product = db.get(Product, product_id)
    if not product:
        raise NotFoundError("Product not found.")

    sales_count = db.execute(
        select(func.count(SaleItem.id)).where(SaleItem.product_id == product_id)
    ).scalar_one()
    if sales_count > 0:
        product.is_active = False
        db.commit()
        return "archived"

    db.delete(product)
    db.commit()
    return "deleted"
