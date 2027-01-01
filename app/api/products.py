"""REST API endpoints for product catalog CRUD, search, filter, and sorting."""

from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin, require_staff_or_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.product import ProductCreate, ProductRead, ProductUpdate
from app.services import product_import_service, product_service

router = APIRouter(prefix="/products", tags=["Products"])


@router.get("", response_model=List[ProductRead])
def list_products(
    search: Optional[str] = Query(default=None, max_length=120),
    category_id: Optional[int] = Query(default=None, gt=0),
    supplier_id: Optional[int] = Query(default=None, gt=0),
    stock_status: Optional[str] = Query(default=None),
    sort_by: str = Query(default="name"),
    sort_dir: str = Query(default="asc"),
    include_inactive: bool = Query(default=False),
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> List[ProductRead]:
    """Search, filter, and sort catalog products using live PostgreSQL queries."""
    return product_service.list_products(
        db=db,
        search=search,
        category_id=category_id,
        supplier_id=supplier_id,
        stock_status=stock_status,
        sort_by=sort_by,
        sort_dir=sort_dir,
        include_inactive=include_inactive,
    )


@router.post("/import-csv")
async def import_products_csv(
    file: UploadFile = File(...),
    dry_run: bool = Query(default=False),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Validate or bulk-import products from a UTF-8 CSV spreadsheet (Admin only)."""
    raw = await file.read()
    try:
        csv_text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="CSV file must be UTF-8 encoded.")
    return product_import_service.import_products_csv(db, csv_text=csv_text, dry_run=dry_run, actor=admin)


@router.get("/{product_id}", response_model=ProductRead)
def get_product(
    product_id: int,
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> ProductRead:
    """Return full details for a single product SKU."""
    try:
        return product_service.get_product(db, product_id)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ProductRead:
    """Create a product SKU and record opening stock if supplied (Admin only)."""
    try:
        return product_service.create_product(db, payload, actor=admin)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.patch("/{product_id}", response_model=ProductRead)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ProductRead:
    """Update product pricing, supplier, category, or threshold metadata (Admin only)."""
    try:
        return product_service.update_product(db, product_id, payload)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.delete("/{product_id}")
def delete_product(
    product_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Delete an unreferenced product, or safely archive it if historical sales exist."""
    try:
        outcome = product_service.delete_product(db, product_id)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    message = (
        "Product archived to preserve historical sales records."
        if outcome == "archived"
        else "Product deleted successfully."
    )
    return {"message": message, "outcome": outcome}
