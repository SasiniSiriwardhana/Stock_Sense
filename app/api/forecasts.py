"""REST API endpoints for running and reviewing Scikit-learn demand forecasts."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.forecast import ForecastBatchResponse, ForecastRead, ForecastRunRequest
from app.services import forecasting_service, seed_service

router = APIRouter(prefix="/forecasts", tags=["Demand Forecasting"])


@router.get("", response_model=List[ForecastRead])
def list_forecasts(
    limit: int = Query(default=100, ge=1, le=500),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> List[ForecastRead]:
    """Return latest generated demand forecasts and evaluation metrics (Admin only)."""
    return forecasting_service.list_latest_forecasts(db, limit=limit)


@router.post("/run", response_model=ForecastBatchResponse)
def run_forecast_job(
    payload: ForecastRunRequest,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ForecastBatchResponse:
    """Train RandomForestRegressor models and save updated reorder recommendations."""
    try:
        return forecasting_service.run_forecasts(
            db=db,
            product_id=payload.product_id,
            forecast_period_days=payload.forecast_period_days,
            include_demo_data=payload.include_demo_data,
        )
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/seed-demo")
def seed_demo_data(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Populate clearly labeled demo data to test forecasting when history is empty."""
    result = seed_service.seed_demo_dataset(db)
    return {"message": "Demo dataset processed.", "created": result}


@router.get("/compare/{product_id}")
def compare_forecast_models(
    product_id: int,
    include_demo_data: bool = Query(default=True),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Compare Random Forest, Gradient Boosting, and Moving Average error metrics."""
    try:
        return forecasting_service.compare_models_for_product(
            db=db,
            product_id=product_id,
            include_demo_data=include_demo_data,
        )
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
