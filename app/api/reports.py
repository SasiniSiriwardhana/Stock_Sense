"""REST API endpoints for generating business analytics reports and CSV exports."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.report import ReportResponse
from app.services import report_service

router = APIRouter(prefix="/reports", tags=["Reports & Analytics"])


@router.get("/{report_type}", response_model=ReportResponse)
def get_report(
    report_type: str,
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    category_id: Optional[int] = Query(default=None, gt=0),
    product_id: Optional[int] = Query(default=None, gt=0),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ReportResponse:
    """Generate a live structured analytics report (Admin only)."""
    try:
        return report_service.build_report(
            db=db,
            report_type=report_type,
            date_from=date_from,
            date_to=date_to,
            category_id=category_id,
            product_id=product_id,
        )
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/{report_type}/export")
def export_report_csv(
    report_type: str,
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    category_id: Optional[int] = Query(default=None, gt=0),
    product_id: Optional[int] = Query(default=None, gt=0),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Download any StockSense report as a UTF-8 CSV spreadsheet file."""
    try:
        report = report_service.build_report(
            db=db,
            report_type=report_type,
            date_from=date_from,
            date_to=date_to,
            category_id=category_id,
            product_id=product_id,
        )
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    csv_content = report_service.export_report_to_csv(report)
    headers = {"Content-Disposition": f'attachment; filename="stocksense_{report_type}_report.csv"'}
    return StreamingResponse(iter([csv_content]), media_type="text/csv", headers=headers)
