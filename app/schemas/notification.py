"""Pydantic schemas for persisted notifications and unread badge counters."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from app.models.notification import NotificationSeverity, NotificationType


class NotificationRead(BaseModel):
    """Serialized notification alert delivered to the bell badge and alerts page."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: Optional[int] = None
    product_name: Optional[str] = None
    notification_type: NotificationType
    severity: NotificationSeverity
    title: str
    message: str
    is_read: bool
    created_at: datetime


class NotificationCountResponse(BaseModel):
    """Compact unread counter used by periodic HTMX badge polling."""

    unread_count: int
