from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from ..deps import DbSession, CurrentUser
from ..models import MonitoringSession, SensorEvent
from ..schemas import (
    SensorAlertOut,
    SensorEventListOut,
    SensorEventOut,
    SensorFeedbackIn,
    SensorIngestOut,
    SensorWindowIn,
    SessionCreateIn,
    SessionListOut,
    SessionOut,
    SessionStopOut,
)
from ..serializers import incident_out, sensor_event_out
from ..services import sensor_service
from ..services.sensor_service import SensorServiceError
from ..utils import utcnow

router = APIRouter(prefix="/sensors", tags=["sensor fusion"])


def _not_found(detail: str = "Monitoring session not found") -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def _session_out(session: MonitoringSession) -> SessionOut:
    return SessionOut(
        session_id=session.session_id,
        mode=session.mode,
        source=session.source,
        status=session.status,
        started_at=session.started_at,
        ended_at=session.ended_at,
        window_count=session.window_count,
        anomaly_count=session.anomaly_count,
        event_count=session.event_count,
        last_lat=session.last_lat,
        last_lon=session.last_lon,
    )


def _get_session(db: DbSession, user, session_id: str, *, allow_admin: bool = False) -> MonitoringSession:
    session = db.scalar(select(MonitoringSession).where(MonitoringSession.session_id == session_id))
    if session is None:
        raise _not_found()
    if session.user_id != user.id and not (allow_admin and user.role == "admin"):
        raise _not_found()
    return session


def _get_event(db: DbSession, user, public_id: str, *, allow_admin: bool = False) -> SensorEvent:
    event = db.scalar(select(SensorEvent).where(SensorEvent.public_id == public_id))
    if event is None:
        raise _not_found("Sensor event not found")
    if event.user_id != user.id and not (allow_admin and user.role == "admin"):
        raise _not_found("Sensor event not found")
    return event


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def start_session(payload: SessionCreateIn, db: DbSession, user: CurrentUser) -> SessionOut:
    settings = user.settings
    if payload.source == "live" and not (settings and settings.sensor_monitoring_consent):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Sensor monitoring consent is required before starting a live monitoring session. "
                "Enable it in Settings or use simulation mode."
            ),
        )
    session = sensor_service.create_session(db, user, mode=payload.mode, source=payload.source)
    db.commit()
    return _session_out(session)


@router.get("/sessions", response_model=SessionListOut)
def list_sessions(
    db: DbSession,
    user: CurrentUser,
    mine: bool = True,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> SessionListOut:
    stmt = select(MonitoringSession)
    if mine or user.role != "admin":
        stmt = stmt.where(MonitoringSession.user_id == user.id)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(
        stmt.order_by(MonitoringSession.started_at.desc(), MonitoringSession.id.desc()).limit(limit).offset(offset)
    ).all()
    return SessionListOut(items=[_session_out(s) for s in rows], total=total)


@router.get("/sessions/{session_id}", response_model=SessionOut)
def get_session(session_id: str, db: DbSession, user: CurrentUser) -> SessionOut:
    return _session_out(_get_session(db, user, session_id, allow_admin=True))


@router.post("/sessions/{session_id}/stop", response_model=SessionStopOut)
def stop_session(session_id: str, db: DbSession, user: CurrentUser) -> SessionStopOut:
    session = _get_session(db, user, session_id)
    summary = sensor_service.stop_session(db, session)
    db.commit()
    return SessionStopOut(session=_session_out(session), summary=summary)


@router.post("/events", response_model=SensorIngestOut, status_code=status.HTTP_201_CREATED)
def ingest_event(payload: SensorWindowIn, db: DbSession, user: CurrentUser) -> SensorIngestOut:
    settings = user.settings
    if payload.source == "live":
        if not (settings and settings.sensor_monitoring_consent):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Sensor monitoring consent is required for live windows. Enable it in Settings.",
            )
        if payload.latitude is not None and not settings.location_permission_ack:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Location sharing acknowledgement is required before sending GPS with live windows.",
            )
    try:
        result = sensor_service.ingest_window(db, user, payload)
    except SensorServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    db.commit()
    incident = result.get("incident")
    alert = result.get("alert")
    return SensorIngestOut(
        event=sensor_event_out(result["event"]),
        incident=incident_out(incident) if incident is not None else None,
        alert=SensorAlertOut(**alert) if alert else None,
        duplicate=bool(result.get("duplicate")),
    )


@router.get("/events", response_model=SensorEventListOut)
def list_events(
    db: DbSession,
    user: CurrentUser,
    session_id: str | None = None,
    mine: bool = True,
    classification: str | None = None,
    anomalies_only: bool = False,
    days: int = Query(default=120, ge=1, le=365),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> SensorEventListOut:
    stmt = select(SensorEvent).where(SensorEvent.created_at >= utcnow() - timedelta(days=days))
    if mine or user.role != "admin":
        stmt = stmt.where(SensorEvent.user_id == user.id)
    if session_id:
        session = db.scalar(select(MonitoringSession).where(MonitoringSession.session_id == session_id))
        if session is None:
            return SensorEventListOut(items=[], total=0)
        stmt = stmt.where(SensorEvent.monitoring_session_id == session.id)
    if classification:
        stmt = stmt.where(SensorEvent.classification == classification)
    if anomalies_only:
        stmt = stmt.where(SensorEvent.is_anomaly.is_(True))
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(
        stmt.order_by(SensorEvent.timestamp.desc(), SensorEvent.id.desc()).limit(limit).offset(offset)
    ).all()
    return SensorEventListOut(items=[sensor_event_out(e) for e in rows], total=total)


@router.get("/events/{public_id}", response_model=SensorEventOut)
def get_event(public_id: str, db: DbSession, user: CurrentUser) -> SensorEventOut:
    return sensor_event_out(_get_event(db, user, public_id, allow_admin=True))


@router.post("/events/{public_id}/feedback", response_model=SensorEventOut)
def submit_feedback(public_id: str, payload: SensorFeedbackIn, db: DbSession, user: CurrentUser) -> SensorEventOut:
    try:
        event = sensor_service.feedback(db, user, public_id, payload.feedback)
    except SensorServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    db.commit()
    return sensor_event_out(event)
