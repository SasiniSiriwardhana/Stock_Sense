"""REST API endpoints delivering live dashboard KPIs and Chart.js datasets."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import require_staff_or_admin
from app.database import get_db
from app.models.user import User
from app.schemas.dashboard import DashboardSummary
from app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def get_summary(
    days: int = Query(default=30, ge=7, le=180),
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> DashboardSummary:
    """Return aggregated KPI counters, chart series, and recent activity logs."""
    return dashboard_service.get_dashboard_summary(db, days=days)
