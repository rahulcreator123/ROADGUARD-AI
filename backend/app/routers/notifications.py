from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from ..deps import CurrentUser, DbSession
from ..models import Notification
from ..schemas import MessageOut, NotificationListOut, NotificationOut
from ..serializers import notification_out
from ..services import notifications as notification_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListOut)
def list_notifications(
    db: DbSession,
    user: CurrentUser,
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
) -> NotificationListOut:
    base = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        base = base.where(Notification.status == "unread")
    rows = db.scalars(base.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit)).all()
    unread = db.scalar(
        select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.status == "unread")
    ) or 0
    total = db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id)) or 0
    return NotificationListOut(items=[notification_out(n) for n in rows], unread=int(unread), total=int(total))


@router.post("/read-all", response_model=MessageOut)
def read_all(db: DbSession, user: CurrentUser) -> MessageOut:
    count = notification_service.mark_all_read(db, user.id)
    db.commit()
    return MessageOut(detail=f"{count} notification(s) marked as read", meta={"updated": count})


@router.post("/{notification_id}/read", response_model=NotificationOut)
def read_one(notification_id: int, db: DbSession, user: CurrentUser) -> NotificationOut:
    row = notification_service.mark_read(db, user.id, notification_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    db.commit()
    db.refresh(row)
    return notification_out(row)
