from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

from ..deps import CurrentUser, DbSession
from ..models import (
    AccidentIncident,
    EmergencyContact,
    HazardReport,
    MonitoringSession,
    NearMissReport,
    Notification,
    SensorEvent,
    User,
)
from ..schemas import (
    ContactIn,
    ContactOut,
    DeleteAccountIn,
    MeOut,
    MessageOut,
    ProfileUpdateIn,
    SettingsOut,
    SettingsUpdateIn,
    UserOut,
)
from ..security import verify_password
from ..serializers import (
    contact_out,
    hazard_out,
    incident_out,
    near_miss_out,
    notification_out,
    sensor_event_out,
)
from ..services import incident_service, sensor_service
from ..services.audit import log_audit
from ..utils import utcnow

router = APIRouter(prefix="/users", tags=["users"])


def _me_out(db: DbSession, user: User) -> MeOut:
    if user.settings is None:
        from ..models import UserSettings

        row = UserSettings(user_id=user.id)
        db.add(row)
        db.flush()
        user.settings = row
    return MeOut(user=UserOut.model_validate(user), settings=SettingsOut.model_validate(user.settings))


@router.get("/me", response_model=MeOut)
def get_me(db: DbSession, user: CurrentUser) -> MeOut:
    out = _me_out(db, user)
    db.commit()
    return out


@router.patch("/me", response_model=MeOut)
def update_profile(payload: ProfileUpdateIn, db: DbSession, user: CurrentUser) -> MeOut:
    cleaned = " ".join(payload.name.strip().split())
    if len(cleaned) < 2:
        raise HTTPException(status_code=422, detail="Name is too short")
    user.name = cleaned
    log_audit(db, action="user.profile_update", user=user, entity_type="user", entity_id=str(user.id), detail=f"name={cleaned}")
    db.commit()
    out = _me_out(db, user)
    db.commit()
    return out


@router.patch("/me/settings", response_model=SettingsOut)
def update_settings(payload: SettingsUpdateIn, db: DbSession, user: CurrentUser) -> SettingsOut:
    if user.settings is None:
        _me_out(db, user)
        db.flush()
    user_settings = user.settings
    assert user_settings is not None
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return SettingsOut.model_validate(user_settings)
    if changes.get("sensor_monitoring_consent") is True and not user_settings.location_permission_ack and changes.get("location_permission_ack") is not True:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Acknowledge the location-permission notice before enabling sensor monitoring",
        )
    for key, value in changes.items():
        if value is not None:
            setattr(user_settings, key, value)
    user_settings.updated_at = utcnow()
    log_audit(
        db,
        action="user.settings_update",
        user=user,
        entity_type="user",
        entity_id=str(user.id),
        detail="; ".join(f"{k}={v}" for k, v in sorted(changes.items()) if v is not None),
    )
    db.commit()
    db.refresh(user_settings)
    return SettingsOut.model_validate(user_settings)


@router.get("/me/contacts", response_model=list[ContactOut])
def list_contacts(db: DbSession, user: CurrentUser) -> list[ContactOut]:
    rows = db.scalars(
        select(EmergencyContact).where(EmergencyContact.user_id == user.id).order_by(EmergencyContact.id)
    ).all()
    return [contact_out(c) for c in rows]


@router.post("/me/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
def create_contact(payload: ContactIn, db: DbSession, user: CurrentUser) -> ContactOut:
    count = db.scalar(select(func.count(EmergencyContact.id)).where(EmergencyContact.user_id == user.id)) or 0
    if count >= 10:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You can save at most 10 emergency contacts")
    contact = EmergencyContact(
        user_id=user.id,
        name=" ".join(payload.name.strip().split()),
        phone=payload.phone.strip(),
        relation=payload.relation.strip(),
        notify_on_incident=payload.notify_on_incident,
    )
    db.add(contact)
    db.flush()
    log_audit(db, action="user.contact_add", user=user, entity_type="emergency_contact", entity_id=str(contact.id), detail=f"relation={contact.relation}")
    db.commit()
    db.refresh(contact)
    return contact_out(contact)


@router.delete("/me/contacts/{contact_id}", response_model=MessageOut)
def delete_contact(contact_id: int, db: DbSession, user: CurrentUser) -> MessageOut:
    contact = db.scalar(select(EmergencyContact).where(EmergencyContact.id == contact_id, EmergencyContact.user_id == user.id))
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Emergency contact not found")
    name = contact.name
    db.delete(contact)
    log_audit(db, action="user.contact_delete", user=user, entity_type="emergency_contact", entity_id=str(contact_id), detail=f"name={name}")
    db.commit()
    return MessageOut(detail="Emergency contact removed")


@router.get("/me/export")
def export_my_data(db: DbSession, user: CurrentUser) -> JSONResponse:
    settings_out = _me_out(db, user).settings
    hazards = db.scalars(select(HazardReport).where(HazardReport.user_id == user.id).order_by(HazardReport.created_at.desc())).all()
    near_misses = db.scalars(select(NearMissReport).where(NearMissReport.user_id == user.id).order_by(NearMissReport.created_at.desc())).all()
    incidents = db.scalars(select(AccidentIncident).where(AccidentIncident.user_id == user.id).order_by(AccidentIncident.created_at.desc())).all()
    events = db.scalars(select(SensorEvent).where(SensorEvent.user_id == user.id).order_by(SensorEvent.created_at.desc())).all()
    sessions = db.scalars(select(MonitoringSession).where(MonitoringSession.user_id == user.id).order_by(MonitoringSession.started_at.desc())).all()
    notifications = db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc())).all()
    contacts = db.scalars(select(EmergencyContact).where(EmergencyContact.user_id == user.id)).all()
    payload: dict[str, Any] = {
        "exported_at": utcnow().isoformat(),
        "notice": "Personal data export from the ROADGUARD AI synthetic demo workspace. Demo data is simulated.",
        "user": UserOut.model_validate(user).model_dump(mode="json"),
        "settings": settings_out.model_dump(mode="json"),
        "emergency_contacts": [contact_out(c).model_dump(mode="json") for c in contacts],
        "hazard_reports": [hazard_out(h, user.id).model_dump(mode="json") for h in hazards],
        "near_miss_reports": [near_miss_out(n, user.id).model_dump(mode="json") for n in near_misses],
        "incidents": [incident_out(i).model_dump(mode="json") for i in incidents],
        "monitoring_sessions": [
            {
                "session_id": s.session_id,
                "mode": s.mode,
                "source": s.source,
                "status": s.status,
                "started_at": s.started_at.isoformat(),
                "ended_at": s.ended_at.isoformat() if s.ended_at else None,
                "window_count": s.window_count,
                "anomaly_count": s.anomaly_count,
            }
            for s in sessions
        ],
        "sensor_events": [sensor_event_out(e).model_dump(mode="json") for e in events],
        "notifications": [notification_out(n).model_dump(mode="json") for n in notifications],
    }
    log_audit(db, action="user.data_export", user=user, entity_type="user", entity_id=str(user.id))
    db.commit()
    return JSONResponse(
        content=jsonable_encoder(payload),
        headers={"Content-Disposition": 'attachment; filename="roadguard-my-data.json"'},
    )


@router.delete("/me", response_model=MessageOut)
def delete_my_account(payload: DeleteAccountIn, db: DbSession, user: CurrentUser) -> MessageOut:
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Password is incorrect")
    if user.role == "admin":
        admins = db.scalar(select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True))) or 0
        if admins <= 1:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete the last active admin account")
    actor_email = user.email
    user_id = user.id
    log_audit(
        db,
        action="auth.delete_account",
        actor=actor_email,
        user_id=None,
        entity_type="user",
        entity_id=str(user_id),
        detail="Account self-deleted; reports and incidents retained without user link",
    )
    db.expunge(user)
    existing = db.get(User, user_id)
    if existing is not None:
        db.delete(existing)
    db.commit()
    return MessageOut(detail="Account deleted. Community reports remain without your identity.")
