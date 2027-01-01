"""Bulk CSV product import service with dry-run validation preview."""

import csv
from decimal import Decimal, InvalidOperation
import io
from typing import Any, Dict, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.product import Product
from app.models.stock_transaction import StockTransaction, TransactionType
from app.models.supplier import Supplier
from app.models.user import User
from app.services import audit_service


def import_products_csv(
    db: Session,
    csv_text: str,
    dry_run: bool = False,
    actor: User | None = None,
) -> Dict[str, Any]:
    """Parse and validate CSV rows; optionally commit valid products atomically.

    Expected CSV columns:
        name, sku, category, supplier (optional), purchase_price, selling_price,
        min_stock_level (optional), initial_quantity (optional), description (optional)
    """
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    errors: List[Dict[str, Any]] = []
    valid_rows: List[Dict[str, Any]] = []
    seen_skus = set()

    for row_num, raw in enumerate(reader, start=2):
        name = (raw.get("name") or "").strip()
        sku = (raw.get("sku") or "").strip().upper()
        cat_name = (raw.get("category") or "").strip()
        sup_name = (raw.get("supplier") or "").strip()
        desc = (raw.get("description") or "").strip() or None

        if len(name) < 2 or len(sku) < 2 or not cat_name:
            errors.append({"row": row_num, "sku": sku, "error": "Missing required name, sku, or category."})
            continue

        if sku in seen_skus or db.execute(select(Product.id).where(Product.sku == sku)).scalar_one_or_none():
            errors.append({"row": row_num, "sku": sku, "error": f"Duplicate SKU '{sku}'."})
            continue

        cat = db.execute(select(Category).where(func.lower(Category.name) == cat_name.lower())).scalar_one_or_none()
        if not cat:
            errors.append({"row": row_num, "sku": sku, "error": f"Unknown category '{cat_name}'."})
            continue

        supplier_id = None
        if sup_name:
            sup = db.execute(select(Supplier).where(func.lower(Supplier.name) == sup_name.lower())).scalar_one_or_none()
            if not sup:
                errors.append({"row": row_num, "sku": sku, "error": f"Unknown supplier '{sup_name}'."})
                continue
            supplier_id = sup.id

        try:
            buy = Decimal(str(raw.get("purchase_price") or "0")).quantize(Decimal("0.01"))
            sell = Decimal(str(raw.get("selling_price") or "0")).quantize(Decimal("0.01"))
            min_stock = int(raw.get("min_stock_level") or 5)
            init_qty = int(raw.get("initial_quantity") or 0)
            if buy < 0 or sell < 0 or min_stock < 0 or init_qty < 0:
                raise ValueError("Prices and quantities must be non-negative.")
        except (InvalidOperation, ValueError) as exc:
            errors.append({"row": row_num, "sku": sku, "error": str(exc)})
            continue

        seen_skus.add(sku)
        valid_rows.append(
            {
                "name": name,
                "sku": sku,
                "category_id": cat.id,
                "supplier_id": supplier_id,
                "purchase_price": buy,
                "selling_price": sell,
                "min_stock_level": min_stock,
                "initial_quantity": init_qty,
                "description": desc,
            }
        )

    imported_count = 0
    if not dry_run and valid_rows:
        for item in valid_rows:
            product = Product(
                name=item["name"],
                sku=item["sku"],
                category_id=item["category_id"],
                supplier_id=item["supplier_id"],
                purchase_price=item["purchase_price"],
                selling_price=item["selling_price"],
                min_stock_level=item["min_stock_level"],
                quantity_on_hand=item["initial_quantity"],
                description=item["description"],
                is_active=True,
            )
            db.add(product)
            db.flush()
            if item["initial_quantity"] > 0:
                db.add(
                    StockTransaction(
                        product_id=product.id,
                        transaction_type=TransactionType.STOCK_IN,
                        quantity=item["initial_quantity"],
                        previous_quantity=0,
                        new_quantity=item["initial_quantity"],
                        reference="CSV-IMPORT",
                        reason="Opening stock imported via bulk CSV upload.",
                        created_by_user_id=actor.id if actor else None,
                    )
                )
            imported_count += 1
        audit_service.log_action(
            db,
            action="products_csv_imported",
            entity_type="product",
            actor=actor,
            details=f"Imported {imported_count} product(s) from CSV ({len(errors)} skipped).",
        )
        db.commit()

    return {
        "dry_run": dry_run,
        "valid_count": len(valid_rows),
        "imported_count": imported_count,
        "error_count": len(errors),
        "errors": errors,
        "preview": [
            {"sku": r["sku"], "name": r["name"], "initial_quantity": r["initial_quantity"]}
            for r in valid_rows[:20]
        ],
    }
