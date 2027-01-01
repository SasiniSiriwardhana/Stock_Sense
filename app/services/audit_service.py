"""Service helpers for recording and querying administrative audit trails."""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.user import User
from app.schemas.audit_log import AuditLogRead


def log_action(
    db: Session,
    action: str,
    entity_type: str,
    actor: Optional[User] = None,
    entity_id: Optional[str | int] = None,
    details: Optional[str] = None,
    commit: bool = False,
) -> AuditLog:
    """Append an immutable audit log entry describing a domain mutation."""
    entry = AuditLog(
        user_id=actor.id if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=details,
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    return entry


def list_audit_logs(
    db: Session,
    entity_type: Optional[str] = None,
    user_id: Optional[int] = None,
    limit: int = 200,
) -> List[AuditLogRead]:
    """Retrieve recent audit trail entries filtered by entity or acting user."""
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)

    rows = db.execute(stmt.limit(min(max(limit, 1), 500))).scalars().all()
    return [
        AuditLogRead(
            id=row.id,
            user_id=row.user_id,
            user_name=row.user.full_name if row.user else "System",
            action=row.action,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            details=row.details,
            created_at=row.created_at,
        )
        for row in rows
    ]
