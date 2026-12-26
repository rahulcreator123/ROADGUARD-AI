"""RESCUE: incident workflow (verification, simulation-only dispatch, responder tracking)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import (
    AccidentIncident,
    EmergencyContact,
    IncidentAssignment,
    IncidentEvent,
    MonitoringSession,
    Responder,
    RoadSegment,
    SensorEvent,
    User,
)
from ..utils import haversine_km, utcnow
from .audit import log_audit
from .ids import next_public_id
from .notifications import create_notification
from .risk_service import assign_segment, recompute_segment

STATUS_AWAITING = "awaiting_confirmation"
STATUS_CONFIRMED = "confirmed"
STATUS_ESCALATED = "escalated_simulated"
STATUS_RESOLVED = "resolved"
STATUS_CANCELLED = "cancelled_false_alarm"

ACTIVE_STATUSES = (STATUS_AWAITING, STATUS_CONFIRMED, STATUS_ESCALATED)

ASSIGNMENT_PROGRESS = {
    "notified": 0,
    "accepted": 1,
    "en_route": 2,
    "on_scene": 3,
    "completed": 4,
}

RESPONDER_KIND_LABELS = {
    "ambulance": "Ambulance",
    "police": "Police patrol",
    "towing": "Towing unit",
    "volunteer": "Volunteer responder",
    "patrol": "Highway patrol",
}

SIMULATION_NOTICE = (
    "SIMULATION ONLY — no real ambulance, police, hospital or emergency contact was contacted. "
    "In a real emergency in India, call 112."
)


class IncidentStateError(Exception):
    """Raised when an incident action is not allowed from its current state (HTTP 409)."""


def priority_for_suspicion(score: float | None) -> str:
    s = float(score or 0.0)
    if s >= 0.85:
        return "P1"
    if s >= 0.65:
        return "P2"
    if s >= 0.40:
        return "P3"
    return "P4"


def _refresh_segment_risk(db: Session, incident: AccidentIncident) -> None:
    """Recompute the linked segment's PREVENT risk after an incident state change."""
    if incident.segment_id is None:
        return
    segment = db.get(RoadSegment, incident.segment_id)
    if segment is None:
        return
    db.flush()
    recompute_segment(db, segment)


def add_timeline(
    incident: AccidentIncident,
    actor: str,
    event_type: str,
    note: str,
    *,
    meta: dict[str, Any] | None = None,
    at: datetime | None = None,
) -> IncidentEvent:
    event = IncidentEvent(
        incident_id=incident.id,
        at=at or utcnow(),
        actor=actor,
        event_type=event_type,
        note=note,
        meta=meta,
    )
    incident.events.append(event)
    return event


def create_incident(
    db: Session,
    user: User | None,
    *,
    description: str,
    latitude: float | None = None,
    longitude: float | None = None,
    accuracy_m: float | None = None,
    location_text: str = "Location shared by user",
    location_source: str = "manual",
    mode: str | None = None,
    trigger: str = "manual",
    priority: str | None = None,
    suspicion_score: float | None = None,
    confidence: float | None = None,
    confirmation_required: bool = True,
    confirmation_timeout_s: int | None = None,
    sensor_event: SensorEvent | None = None,
    monitoring_session_id: int | None = None,
    segment_id: int | None = None,
    status: str = STATUS_AWAITING,
    created_at: datetime | None = None,
    actor_label: str | None = None,
) -> AccidentIncident:
    now = created_at or utcnow()
    public_id = next_public_id(db, AccidentIncident, AccidentIncident.public_id, "RG-INC-")
    if segment_id is None:
        segment, _ = assign_segment(db, latitude, longitude, max_km=0.4)
        segment_id = segment.id if segment else None
    timeout = confirmation_timeout_s if confirmation_timeout_s is not None else settings.confirmation_timeout_s
    incident = AccidentIncident(
        public_id=public_id,
        user_id=user.id if user else None,
        segment_id=segment_id,
        monitoring_session_id=monitoring_session_id,
        sensor_event_id=sensor_event.id if sensor_event else None,
        status=status,
        priority=priority or (priority_for_suspicion(suspicion_score) if suspicion_score is not None else "P3"),
        suspicion_score=suspicion_score,
        confidence=confidence,
        trigger=trigger,
        mode=mode,
        latitude=latitude,
        longitude=longitude,
        accuracy_m=accuracy_m,
        location_source=location_source,
        location_text=location_text[:160],
        description=description,
        is_simulation=True,
        false_alarm=False,
        confirmation_required=confirmation_required,
        confirmation_deadline=(now + timedelta(seconds=timeout)) if confirmation_required else None,
        created_at=now,
        updated_at=now,
    )
    db.add(incident)
    db.flush()
    note = (
        f"Incident created ({trigger}). Status: awaiting human confirmation. "
        f"Priority {incident.priority}. Dispatch is simulated only."
    )
    if location_source in ("last_known_session_position", "segment_centroid"):
        note += " GPS was unavailable in this window; last known/last fallback location recorded."
    if latitude is None or longitude is None:
        note += " No location available."
    add_timeline(
        incident,
        actor_label or (user.email if user else "system"),
        "incident_created",
        note,
        meta={
            "trigger": trigger,
            "suspicion_score": suspicion_score,
            "location_source": location_source,
            "simulation": True,
        },
        at=now,
    )
    _refresh_segment_risk(db, incident)
    return incident


def _require_status(incident: AccidentIncident, allowed: tuple[str, ...], action: str) -> None:
    if incident.status not in allowed:
        raise IncidentStateError(
            f"Cannot {action} incident {incident.public_id} while status is '{incident.status}'. "
            f"Allowed from: {', '.join(allowed)}."
        )


def confirm_incident(db: Session, incident: AccidentIncident, actor: User, note: str | None = None) -> AccidentIncident:
    _require_status(incident, (STATUS_AWAITING,), "confirm")
    now = utcnow()
    incident.status = STATUS_CONFIRMED
    incident.confirmed_at = now
    incident.updated_at = now
    add_timeline(
        incident,
        actor.email,
        "confirmed",
        note or "User confirmed the suspected incident. Next step: simulated dispatch.",
        meta={"simulation": True},
        at=now,
    )
    create_notification(
        db,
        user_id=actor.id,
        type="incident_confirmed",
        title=f"Incident {incident.public_id} confirmed",
        message="Your confirmation was recorded. Start simulated dispatch to see the emergency workflow. No real responders are contacted.",
        severity="warning",
        incident_id=incident.id,
    )
    log_audit(db, action="incident.confirm", user=actor, entity_type="incident", entity_id=incident.public_id)
    _refresh_segment_risk(db, incident)
    return incident


def _nearest_responders(db: Session, incident: AccidentIncident, kinds: tuple[str, ...]) -> list[tuple[Responder, float]]:
    responders = db.scalars(select(Responder).where(Responder.kind.in_(kinds))).all()
    chosen: list[tuple[Responder, float]] = []
    for kind in kinds:
        pool = [r for r in responders if r.kind == kind]
        if not pool:
            continue
        if incident.latitude is not None and incident.longitude is not None:
            pool.sort(key=lambda r: haversine_km(incident.latitude, incident.longitude, r.base_lat, r.base_lon))
        else:
            pool.sort(key=lambda r: (r.status != "available", r.id))
        dist = (
            haversine_km(incident.latitude, incident.longitude, pool[0].base_lat, pool[0].base_lon)
            if incident.latitude is not None and incident.longitude is not None
            else 3.0
        )
        chosen.append((pool[0], dist))
    return chosen


def _simulated_dispatch(db: Session, incident: AccidentIncident, now: datetime) -> dict[str, Any]:
    picks = _nearest_responders(db, incident, ("ambulance", "police"))
    assigned: list[IncidentAssignment] = []
    for responder, dist in picks:
        speed = 32.0 if responder.kind == "ambulance" else 26.0
        eta = round(max(2.0, (dist / speed) * 60.0 + 3.0), 1)
        assignment = IncidentAssignment(
            incident_id=incident.id,
            responder_id=responder.id,
            responder=responder,
            status="notified",
            eta_minutes=eta,
            distance_km=round(dist, 2),
            note="SIMULATION ONLY — simulated responder notification; no real dispatch occurred.",
            assigned_at=now,
            updated_at=now,
        )
        db.add(assignment)
        incident.assignments.append(assignment)
        assigned.append(assignment)

    contacts_notified = 0
    if incident.user_id is not None:
        owner = db.get(User, incident.user_id)
        if owner is not None:
            contacts = db.scalars(
                select(EmergencyContact).where(
                    EmergencyContact.user_id == owner.id, EmergencyContact.notify_on_incident.is_(True)
                )
            ).all()
            if owner.settings is not None and owner.settings.notify_emergency_contacts:
                for contact in contacts:
                    create_notification(
                        db,
                        user_id=owner.id,
                        type="emergency_contact_simulated",
                        title="SIMULATED emergency-contact alert",
                        message=(
                            f"[SIMULATION] {contact.name} ({contact.relation}, {contact.phone}) would be alerted about "
                            f"incident {incident.public_id} near {incident.location_text}. No real SMS or call was sent."
                        ),
                        severity="warning",
                        incident_id=incident.id,
                        channel="simulated_contact_alert",
                        status="simulated_sent",
                    )
                    contacts_notified += 1
            elif owner.settings is not None:
                create_notification(
                    db,
                    user_id=owner.id,
                    type="emergency_contact_simulated",
                    title="Emergency-contact alerts disabled",
                    message="Your privacy settings disable emergency-contact alerts, so no simulated contact notification was created.",
                    severity="info",
                    incident_id=incident.id,
                )

    add_timeline(
        incident,
        "system",
        "simulated_dispatch_started",
        (
            f"Simulated dispatch started for {len(assigned)} responder unit(s) and {contacts_notified} emergency contact(s). "
            + SIMULATION_NOTICE
        ),
        meta={
            "assignments": [
                {"responder": a.responder.name if a.responder else "", "kind": a.responder.kind if a.responder else "", "eta_minutes": a.eta_minutes}
                for a in assigned
            ],
            "contacts_simulated": contacts_notified,
            "simulation": True,
        },
        at=now,
    )
    if incident.user_id is not None:
        create_notification(
            db,
            user_id=incident.user_id,
            type="simulated_dispatch",
            title=f"Simulated dispatch started for {incident.public_id}",
            message=(
                f"{len(assigned)} simulated responder unit(s) were assigned and {contacts_notified} emergency contact alert(s) "
                "were generated in simulation mode. No real emergency service was contacted. Call 112 in a real emergency."
            ),
            severity="danger",
            incident_id=incident.id,
        )
    return {"assignments": len(assigned), "contacts_simulated": contacts_notified}


def escalate_incident(
    db: Session,
    incident: AccidentIncident,
    actor: User | None,
    *,
    reason: str = "operator",
    note: str | None = None,
    actor_label: str | None = None,
) -> AccidentIncident:
    now = utcnow()
    if incident.status == STATUS_AWAITING:
        overdue = incident.confirmation_deadline is not None and now > incident.confirmation_deadline
        very_high = (incident.suspicion_score or 0.0) >= 0.85
        if reason != "confirmation_timeout" or not overdue or not very_high:
            raise IncidentStateError(
                "Incident must be confirmed by a human before simulated dispatch. "
                "Timeout escalation is only allowed for very high suspicion (>=0.85) after the confirmation deadline."
            )
        label = "timeout-auto"
        timeline_note = (
            "Confirmation window expired with very high suspicion; flagged for simulated escalation. "
            "No user confirmation was received. " + (note or "")
        ).strip()
    elif incident.status == STATUS_CONFIRMED:
        label = actor.email if actor else (actor_label or "operator")
        timeline_note = note or "Operator started simulated dispatch after confirmation."
    else:
        raise IncidentStateError(
            f"Cannot escalate incident {incident.public_id} while status is '{incident.status}'."
        )

    incident.status = STATUS_ESCALATED
    incident.escalated_at = now
    incident.updated_at = now
    add_timeline(
        incident,
        label,
        "escalated_simulated",
        timeline_note + " " + SIMULATION_NOTICE,
        meta={"reason": reason, "simulation": True},
        at=now,
    )
    dispatch = _simulated_dispatch(db, incident, now)
    actor_user = actor
    if actor_user is not None:
        log_audit(
            db,
            action="incident.escalate",
            user=actor_user,
            entity_type="incident",
            entity_id=incident.public_id,
            detail=f"reason={reason}; assignments={dispatch['assignments']}; contacts_simulated={dispatch['contacts_simulated']}",
        )
    else:
        log_audit(
            db,
            action="incident.escalate",
            actor=actor_label or "system",
            entity_type="incident",
            entity_id=incident.public_id,
            detail=f"reason={reason}; assignments={dispatch['assignments']}",
        )
    _refresh_segment_risk(db, incident)
    return incident


def cancel_incident(db: Session, incident: AccidentIncident, actor: User, note: str | None = None) -> AccidentIncident:
    _require_status(incident, (STATUS_AWAITING, STATUS_CONFIRMED), "cancel")
    now = utcnow()
    incident.status = STATUS_CANCELLED
    incident.false_alarm = True
    incident.cancelled_at = now
    incident.updated_at = now
    add_timeline(
        incident,
        actor.email,
        "cancelled_false_alarm",
        note or "User marked this as a false alarm. No emergency action was taken.",
        meta={"simulation": True},
        at=now,
    )
    if incident.monitoring_session_id is not None:
        session = db.get(MonitoringSession, incident.monitoring_session_id)
        if session is not None:
            session.suppression_until = now + timedelta(seconds=settings.false_alarm_suppression_s)
    if incident.sensor_event_id is not None:
        event = db.get(SensorEvent, incident.sensor_event_id)
        if event is not None and event.user_feedback is None:
            event.user_feedback = "safe_false_alarm"
    create_notification(
        db,
        user_id=actor.id,
        type="incident_false_alarm",
        title=f"Incident {incident.public_id} cancelled",
        message="Marked as a false alarm. Sensor-triggered auto-incidents are suppressed briefly for this session.",
        severity="info",
        incident_id=incident.id,
    )
    log_audit(
        db,
        action="incident.cancel",
        user=actor,
        entity_type="incident",
        entity_id=incident.public_id,
        detail="false_alarm=true",
    )
    _refresh_segment_risk(db, incident)
    return incident


def resolve_incident(db: Session, incident: AccidentIncident, actor: User, note: str | None = None) -> AccidentIncident:
    _require_status(incident, (STATUS_CONFIRMED, STATUS_ESCALATED), "resolve")
    now = utcnow()
    incident.status = STATUS_RESOLVED
    incident.resolved_at = now
    incident.updated_at = now
    for assignment in incident.assignments:
        if assignment.status not in ("completed", "unavailable"):
            assignment.status = "completed"
            assignment.updated_at = now
            assignment.note = (assignment.note + " | Closed on incident resolution (simulation).").strip(" |")
    add_timeline(
        incident,
        actor.email,
        "resolved",
        note or "Incident marked resolved. All simulated responder assignments closed.",
        meta={"simulation": True},
        at=now,
    )
    create_notification(
        db,
        user_id=actor.id,
        type="incident_resolved",
        title=f"Incident {incident.public_id} resolved",
        message="Incident closed. Simulated responders marked completed.",
        severity="success",
        incident_id=incident.id,
    )
    log_audit(db, action="incident.resolve", user=actor, entity_type="incident", entity_id=incident.public_id)
    _refresh_segment_risk(db, incident)
    return incident


def advance_assignment(
    db: Session,
    incident: AccidentIncident,
    assignment_id: int,
    new_status: str,
    actor: User,
    note: str | None = None,
) -> IncidentAssignment:
    assignment = next((a for a in incident.assignments if a.id == assignment_id), None)
    if assignment is None:
        raise LookupError("Assignment not found for this incident")
    if incident.status not in (STATUS_CONFIRMED, STATUS_ESCALATED):
        raise IncidentStateError("Assignments can only progress while an incident is confirmed or in simulated dispatch.")
    current = assignment.status
    if current in ("completed", "unavailable"):
        raise IncidentStateError(f"Assignment already finalised as '{current}'.")
    if new_status == "unavailable":
        pass
    else:
        if ASSIGNMENT_PROGRESS.get(new_status, -1) <= ASSIGNMENT_PROGRESS.get(current, -1):
            raise IncidentStateError(
                f"Cannot move assignment from '{current}' to '{new_status}'. Responder status must progress forward."
            )
    now = utcnow()
    assignment.status = new_status
    assignment.updated_at = now
    if note:
        assignment.note = note[:240]
    responder_name = assignment.responder.name if assignment.responder else f"responder #{assignment.responder_id}"
    if new_status == "completed":
        assignment.eta_minutes = 0.0
    add_timeline(
        incident,
        actor.email,
        "assignment_updated",
        f"Simulated assignment {responder_name} → {new_status.replace('_', ' ')}.",
        meta={"assignment_id": assignment.id, "responder": responder_name, "status": new_status, "simulation": True},
        at=now,
    )
    log_audit(
        db,
        action="assignment.advance",
        user=actor,
        entity_type="incident",
        entity_id=incident.public_id,
        detail=f"assignment={assignment.id}; {current}->{new_status}",
    )
    return assignment
