from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Notification
from ..utils import utcnow


def create_notification(
    db: Session,
    *,
    user_id: int,
    type: str,
    title: str,
    message: str,
    severity: str = "info",
    incident_id: int | None = None,
    channel: str = "in_app",
    status: str = "unread",
) -> Notification:
    notification = Notification(
        user_id=user_id,
        incident_id=incident_id,
        type=type,
        title=title[:140],
        message=message,
        severity=severity,
        channel=channel,
        status=status,
    )
    db.add(notification)
    return notification


def mark_read(db: Session, user_id: int, notification_id: int) -> Notification | None:
    notification = db.scalar(
        select(Notification).where(Notification.id == notification_id, Notification.user_id == user_id)
    )
    if notification is None:
        return None
    if notification.status == "unread":
        notification.status = "read"
        notification.read_at = utcnow()
    return notification


def mark_all_read(db: Session, user_id: int) -> int:
    rows = db.scalars(
        select(Notification).where(Notification.user_id == user_id, Notification.status == "unread")
    ).all()
    now = utcnow()
    for notification in rows:
        notification.status = "read"
        notification.read_at = now
    return len(rows)
