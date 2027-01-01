"""REST API endpoints for inventory alerts and notification read-state management."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.dependencies import require_staff_or_admin
from app.core.exceptions import StockSenseError
from app.database import get_db
from app.models.user import User
from app.schemas.notification import NotificationCountResponse, NotificationRead
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=List[NotificationRead])
def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=300),
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> List[NotificationRead]:
    """List recent inventory, sales, and reorder notifications."""
    return notification_service.list_notifications(db, unread_only=unread_only, limit=limit)


@router.get("/unread-count", response_model=NotificationCountResponse)
def unread_count(
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> NotificationCountResponse:
    """Return unread alert count for UI navigation badges."""
    return NotificationCountResponse(unread_count=notification_service.get_unread_count(db))


@router.post("/{notification_id}/read", response_model=NotificationRead)
def mark_notification_read(
    notification_id: int,
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> NotificationRead:
    """Acknowledge and dismiss a single unread notification."""
    try:
        return notification_service.mark_read(db, notification_id)
    except StockSenseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/mark-all-read")
def mark_all_notifications_read(
    _user: User = Depends(require_staff_or_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Acknowledge all currently unread notifications in one bulk update."""
    updated = notification_service.mark_all_read(db)
    return {"message": f"Marked {updated} notification(s) as read.", "updated": updated}
