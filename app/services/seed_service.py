"""Optional demonstration data seeder for exploring StockSense charts and forecasts.

Every seeded sale and stock transaction is explicitly stamped with
``is_demo_data=True`` so users and analysts can clearly distinguish illustrative
demo history from real operational transactions.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import random
from typing import Dict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.product import Product
from app.models.stock_transaction import TransactionType
from app.models.supplier import Supplier
from app.schemas.sale import SaleCreate, SaleItemCreate
from app.services import inventory_service, sales_service


def seed_demo_dataset(db: Session, days: int = 60, seed: int = 42) -> Dict[str, int]:
    """Populate realistic categories, suppliers, products, and 60 days of demo sales.

    Idempotent: if demo catalog SKUs already exist, skips recreating them so
    repeated invocations do not duplicate inventory items.
    """
    rng = random.Random(seed)
    existing_demo = db.execute(select(Product).where(Product.sku == "EL-WM-100")).scalar_one_or_none()
    if existing_demo:
        return {"categories": 0, "suppliers": 0, "products": 0, "sales": 0}

    category_specs = [
        ("Electronics", "Computer peripherals, accessories, and smart office hardware"),
        ("Office Supplies", "Everyday stationery, notebooks, and desk organizers"),
        ("Networking", "Routers, cables, switches, and wireless adapters"),
    ]
    categories: dict[str, Category] = {}
    for name, desc in category_specs:
        cat = db.execute(select(Category).where(Category.name == name)).scalar_one_or_none()
        if not cat:
            cat = Category(name=name, description=desc)
            db.add(cat)
            db.flush()
        categories[name] = cat

    supplier_specs = [
        ("Apex Tech Distribution", "Nimal Perera", "orders@apextech.example.com", "+94 11 555 0101", 5),
        ("Metro Office Wholesale", "Kasun Silva", "sales@metrooffice.example.com", "+94 11 555 0144", 7),
        ("LankaNet Hardware", "Dilini Fernando", "supply@lankanet.example.com", "+94 11 555 0198", 10),
    ]
    suppliers: dict[str, Supplier] = {}
    for name, contact, email, phone, lead in supplier_specs:
        sup = db.execute(select(Supplier).where(Supplier.name == name)).scalar_one_or_none()
        if not sup:
            sup = Supplier(
                name=name,
                contact_person=contact,
                email=email,
                phone=phone,
                lead_time_days=lead,
                is_active=True,
            )
            db.add(sup)
            db.flush()
        suppliers[name] = sup

    product_specs = [
        ("Wireless Mouse", "EL-WM-100", "Electronics", "Apex Tech Distribution", "12.50", "24.99", 220, 20, 3),
        ("Mechanical Keyboard", "EL-MK-210", "Electronics", "Apex Tech Distribution", "38.00", "74.99", 140, 15, 2),
        ("USB-C Docking Hub", "EL-DH-305", "Electronics", "Apex Tech Distribution", "28.00", "59.00", 95, 12, 1),
        ("A4 Printer Paper Box", "OF-PP-401", "Office Supplies", "Metro Office Wholesale", "14.00", "22.50", 260, 25, 4),
        ("Gel Pen Pack (12)", "OF-GP-420", "Office Supplies", "Metro Office Wholesale", "3.20", "7.50", 300, 30, 5),
        ("Wi-Fi 6 Dual-Band Router", "NW-RT-501", "Networking", "LankaNet Hardware", "54.00", "109.00", 60, 10, 1),
    ]

    created_products = []
    for name, sku, cat_name, sup_name, buy, sell, opening, min_level, base_daily in product_specs:
        product = Product(
            name=name,
            sku=sku,
            description=f"Seeded demo SKU for {name} demand forecasting.",
            category_id=categories[cat_name].id,
            supplier_id=suppliers[sup_name].id,
            purchase_price=Decimal(buy),
            selling_price=Decimal(sell),
            quantity_on_hand=0,
            min_stock_level=min_level,
            is_active=True,
        )
        db.add(product)
        db.flush()

        # Record opening stock through the ledger so audit history stays exact
        inventory_service.apply_stock_change(
            db=db,
            product_id=product.id,
            transaction_type=TransactionType.STOCK_IN,
            quantity=opening,
            reference="DEMO-OPENING",
            reason="Seeded demonstration opening inventory.",
            is_demo_data=True,
            commit=False,
        )
        created_products.append((product, base_daily))

    db.commit()

    # Generate daily demo sales with mild weekly seasonality and upward trend
    now = datetime.now(timezone.utc)
    sales_created = 0
    for offset in range(days, 0, -1):
        # Anchor seeded orders at 14:00 UTC so daily time-series grouping stays deterministic
        sale_dt = (now - timedelta(days=offset)).replace(hour=14, minute=0, second=0, microsecond=0)
        # Model typical SME dip on weekends versus slightly stronger weekday demand
        weekend_factor = 0.7 if sale_dt.weekday() >= 5 else 1.15
        line_items = []

        for product, base_daily in created_products:
            # Sample rounded Gaussian demand clamped to non-negative available stock
            demand = int(round(max(0, rng.gauss(base_daily * weekend_factor, 0.9))))
            if demand > 0 and product.quantity_on_hand >= demand:
                line_items.append(SaleItemCreate(product_id=product.id, quantity=demand))

        if line_items:
            # Reuse the real sales service so inventory deductions stay ledger-consistent
            sales_service.create_sale(
                db=db,
                payload=SaleCreate(
                    customer_name="Demo Customer",
                    notes="Seeded historical sale for forecasting demonstration.",
                    sale_date=sale_dt,
                    items=line_items,
                ),
                is_demo_data=True,
            )
            sales_created += 1

    return {
        "categories": len(categories),
        "suppliers": len(suppliers),
        "products": len(created_products),
        "sales": sales_created,
    }
