from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from ..deps import DbSession, CurrentUser
from ..models import AccidentIncident, MonitoringSession, SensorEvent
from ..schemas import (
    AssignmentAdvanceIn,
    EscalateIn,
    IncidentCreateIn,
    IncidentListOut,
    IncidentMapOut,
    IncidentMapPointOut,
    IncidentNoteIn,
    IncidentOut,
)
from ..serializers import incident_out
from ..services import incident_service
from ..services.audit import log_audit
from ..services.incident_service import IncidentStateError
from ..services.notifications import create_notification
from ..utils import round_coord, utcnow

router = APIRouter(prefix="/incidents", tags=["emergency incidents"])

MAP_DISCLAIMER = (
    "Incident markers are approximate (coordinates rounded to 3 decimals, ~110 m) and reflect a simulated "
    "dispatch demo only. No real emergency service was contacted."
)


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


def _get_incident(db: DbSession, user, public_id: str) -> AccidentIncident:
    incident = db.scalar(select(AccidentIncident).where(AccidentIncident.public_id == public_id))
    if incident is None:
        raise _not_found()
    if user.role != "admin" and incident.user_id != user.id:
        raise _not_found()
    return incident


@router.post("", response_model=IncidentOut, status_code=status.HTTP_201_CREATED)
def create_incident(payload: IncidentCreateIn, db: DbSession, user: CurrentUser) -> IncidentOut:
    event: SensorEvent | None = None
    session: MonitoringSession | None = None
    lat, lon, acc = payload.latitude, payload.longitude, payload.accuracy_m
    location_source = "manual_gps" if lat is not None and lon is not None else "unavailable"
    location_text = payload.location_text
    mode = payload.mode
    if payload.sensor_event_id:
        event = db.scalar(select(SensorEvent).where(SensorEvent.public_id == payload.sensor_event_id))
        if event is None or event.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sensor event not found")
        if event.incident_id is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Sensor event {event.public_id} is already linked to an incident",
            )
        if lat is None and lon is None:
            lat, lon, acc = event.latitude, event.longitude, event.gps_accuracy_m
            location_source = event.location_source if lat is not None else "unavailable"
            if lat is not None and location_text == "Location shared by user":
                location_text = f"Approx. device location ({lat:.5f}, {lon:.5f})"
        if event.monitoring_session_id is not None:
            session = db.get(MonitoringSession, event.monitoring_session_id)
            if mode is None and session is not None:
                mode = session.mode

    incident = incident_service.create_incident(
        db,
        user,
        description=payload.description.strip(),
        latitude=lat,
        longitude=lon,
        accuracy_m=acc,
        location_text=location_text.strip(),
        location_source=location_source,
        mode=mode,
        trigger="sensor_event_manual" if event is not None else "manual",
        priority=payload.priority,
        confirmation_required=True,
        confirmation_timeout_s=payload.confirmation_timeout_s,
        sensor_event=event,
        monitoring_session_id=event.monitoring_session_id if event is not None else None,
    )
    if event is not None:
        event.incident_id = incident.id
        event.incident = incident
        if payload.sensor_event_id:
            event.needs_confirmation = True
    create_notification(
        db,
        user_id=user.id,
        type="incident_confirmation",
        title=f"Incident {incident.public_id} awaiting confirmation",
        message=(
            "A new incident was created from your report and is awaiting confirmation. "
            "Dispatch is simulated only; in a real emergency in India, call 112."
        ),
        severity="danger" if incident.priority == "P1" else "warning",
        incident_id=incident.id,
    )
    log_audit(
        db,
        action="incident.create",
        user=user,
        entity_type="incident",
        entity_id=incident.public_id,
        detail=f"trigger={incident.trigger}; priority={incident.priority}; segment={incident.segment_id}",
    )
    db.commit()
    return incident_out(incident)


@router.get("", response_model=IncidentListOut)
def list_incidents(
    db: DbSession,
    user: CurrentUser,
    mine: bool = True,
    status_filter: str | None = Query(
        default=None,
        alias="status",
        pattern="^(awaiting_confirmation|confirmed|escalated_simulated|resolved|cancelled_false_alarm)$",
    ),
    priority: str | None = Query(default=None, pattern="^P[1-4]$"),
    limit: int = Query(default=100, ge=1, le=300),
    offset: int = Query(default=0, ge=0),
) -> IncidentListOut:
    stmt = select(AccidentIncident)
    scoped_to_me = mine or user.role != "admin"
    if scoped_to_me:
        stmt = stmt.where(AccidentIncident.user_id == user.id)
    if status_filter:
        stmt = stmt.where(AccidentIncident.status == status_filter)
    if priority:
        stmt = stmt.where(AccidentIncident.priority == priority)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(
        stmt.order_by(AccidentIncident.created_at.desc(), AccidentIncident.id.desc()).limit(limit).offset(offset)
    ).all()
    now = utcnow()
    return IncidentListOut(
        items=[incident_out(i, now) for i in rows],
        total=total,
        scope="mine" if scoped_to_me else "all",
    )


@router.get("/map", response_model=IncidentMapOut)
def incidents_map(
    db: DbSession,
    user: CurrentUser,
    mine: bool = True,
    days: int = Query(default=30, ge=1, le=365),
) -> IncidentMapOut:
    stmt = select(AccidentIncident).where(
        AccidentIncident.created_at >= utcnow() - timedelta(days=days),
        AccidentIncident.status != "cancelled_false_alarm",
        AccidentIncident.latitude.is_not(None),
        AccidentIncident.longitude.is_not(None),
    )
    if mine or user.role != "admin":
        stmt = stmt.where(AccidentIncident.user_id == user.id)
    rows = db.scalars(stmt.order_by(AccidentIncident.created_at.desc())).all()
    items = [
        IncidentMapPointOut(
            public_id=i.public_id,
            status=i.status,
            priority=i.priority,
            lat=round_coord(float(i.latitude), 3),
            lon=round_coord(float(i.longitude), 3),
            created_at=i.created_at,
        )
        for i in rows
    ]
    return IncidentMapOut(items=items, total=len(items), disclaimer=MAP_DISCLAIMER)


@router.get("/{public_id}", response_model=IncidentOut)
def get_incident(public_id: str, db: DbSession, user: CurrentUser) -> IncidentOut:
    return incident_out(_get_incident(db, user, public_id))


def _run_action(db: DbSession, incident: AccidentIncident, action) -> IncidentOut:
    try:
        action()
    except IncidentStateError as exc:
        db.rollback()
        raise _conflict(exc) from exc
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    db.commit()
    return incident_out(incident, utcnow())


@router.post("/{public_id}/confirm", response_model=IncidentOut)
def confirm(public_id: str, db: DbSession, user: CurrentUser, payload: IncidentNoteIn | None = None) -> IncidentOut:
    incident = _get_incident(db, user, public_id)
    note = payload.note if payload else None
    return _run_action(db, incident, lambda: incident_service.confirm_incident(db, incident, user, note=note))


@router.post("/{public_id}/cancel", response_model=IncidentOut)
def cancel(public_id: str, db: DbSession, user: CurrentUser, payload: IncidentNoteIn | None = None) -> IncidentOut:
    incident = _get_incident(db, user, public_id)
    note = payload.note if payload else None
    return _run_action(db, incident, lambda: incident_service.cancel_incident(db, incident, user, note=note))


@router.post("/{public_id}/resolve", response_model=IncidentOut)
def resolve(public_id: str, db: DbSession, user: CurrentUser, payload: IncidentNoteIn | None = None) -> IncidentOut:
    incident = _get_incident(db, user, public_id)
    note = payload.note if payload else None
    return _run_action(db, incident, lambda: incident_service.resolve_incident(db, incident, user, note=note))


@router.post("/{public_id}/escalate", response_model=IncidentOut)
def escalate(public_id: str, payload: EscalateIn, db: DbSession, user: CurrentUser) -> IncidentOut:
    incident = _get_incident(db, user, public_id)
    return _run_action(
        db,
        incident,
        lambda: incident_service.escalate_incident(db, incident, user, reason=payload.reason, note=payload.note),
    )


@router.post("/{public_id}/assignments/{assignment_id}/advance", response_model=IncidentOut)
def advance(
    public_id: str,
    assignment_id: int,
    payload: AssignmentAdvanceIn,
    db: DbSession,
    user: CurrentUser,
) -> IncidentOut:
    incident = _get_incident(db, user, public_id)
    return _run_action(
        db,
        incident,
        lambda: incident_service.advance_assignment(
            db, incident, assignment_id, payload.status, user, note=payload.note
        ),
    )
