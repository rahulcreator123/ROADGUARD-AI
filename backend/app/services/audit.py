from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import AuditLog, User


def log_audit(
    db: Session,
    *,
    action: str,
    user_id: int | None = None,
    actor: str | None = None,
    entity_type: str = "",
    entity_id: str = "",
    detail: str = "",
    user: User | None = None,
) -> AuditLog:
    if actor is None:
        if user is not None:
            actor = user.email
            if user_id is None:
                user_id = user.id
        else:
            actor = "system"
    entry = AuditLog(
        user_id=user_id,
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        detail=detail,
    )
    db.add(entry)
    return entry
