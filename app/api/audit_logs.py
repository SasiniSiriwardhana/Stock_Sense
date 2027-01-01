"""Administrator-only REST endpoint for inspecting system audit logs."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin
from app.database import get_db
from app.models.user import User
from app.schemas.audit_log import AuditLogRead
from app.services import audit_service

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


@router.get("", response_model=List[AuditLogRead])
def list_logs(
    entity_type: Optional[str] = Query(default=None, max_length=60),
    user_id: Optional[int] = Query(default=None, gt=0),
    limit: int = Query(default=200, ge=1, le=500),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> List[AuditLogRead]:
    """Return recent administrative and operational audit events (Admin only)."""
    return audit_service.list_audit_logs(db, entity_type=entity_type, user_id=user_id, limit=limit)
