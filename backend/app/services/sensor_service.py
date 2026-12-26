"""PROTECT + RESCUE: monitoring sessions, sensor-window ingestion, detection and fusion."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..ml import motion_model, suspicion_model
from ..ml.features import extract_window_features
from ..models import (
    AccidentIncident,
    HazardReport,
    MonitoringSession,
    NearMissReport,
    SensorEvent,
    User,
)
from ..schemas import SensorWindowIn
from ..utils import haversine_km, utcnow
from . import incident_service
from .audit import log_audit
from .ids import next_public_id
from .notifications import create_notification
from .risk_service import assign_segment

# Classification -> alert title for non-incident events
CLASSIFICATION_ALERT_TITLES = {
    "pothole_jolt": "Pothole-like jolt detected",
    "hard_braking": "Hard braking detected",
    "harsh_cornering": "Harsh cornering detected",
    "device_drop": "Possible phone drop detected",
    "impact_possible": "Unusual impact-like motion noted",
    "impact_strong": "Strong impact-like motion noted",
    "normal": "Motion window processed",
}


class SensorServiceError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _utc_naive(dt: datetime | None) -> datetime:
    if dt is None:
        return utcnow()
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def create_session(db: Session, user: User, *, mode: str, source: str) -> MonitoringSession:
    session_id = f"SES-{secrets.token_hex(5).upper()}"
    session = MonitoringSession(
        session_id=session_id,
        user_id=user.id,
        mode=mode,
        source=source,
        status="active",
        state={},
    )
    db.add(session)
    db.flush()
    log_audit(
        db,
        action="sensor.session_start",
        user=user,
        entity_type="monitoring_session",
        entity_id=session_id,
        detail=f"mode={mode}; source={source}",
    )
    return session


def stop_session(db: Session, session: MonitoringSession) -> dict[str, Any]:
    now = utcnow()
    if session.status == "active":
        session.status = "ended"
        session.ended_at = now
    duration_s = max(0.0, ((session.ended_at or now) - session.started_at).total_seconds())
    summary = {
        "duration_seconds": round(duration_s, 1),
        "windows": session.window_count,
        "anomalies": session.anomaly_count,
        "mode": session.mode,
        "source": session.source,
    }
    db.flush()
    return summary


def _corroboration_count(db: Session, lat: float | None, lon: float | None, session_id: int | None, now: datetime) -> int:
    if lat is None or lon is None:
        return 0
    since = now - timedelta(minutes=30)
    count = 0

    def near(obj_lat: float | None, obj_lon: float | None) -> bool:
        return obj_lat is not None and obj_lon is not None and haversine_km(lat, lon, obj_lat, obj_lon) <= 0.2

    hazards = db.scalars(
        select(HazardReport).where(
            HazardReport.created_at >= since,
            HazardReport.latitude.is_not(None),
            HazardReport.longitude.is_not(None),
        )
    ).all()
    count += sum(1 for h in hazards if near(h.latitude, h.longitude))
    near_misses = db.scalars(
        select(NearMissReport).where(
            NearMissReport.created_at >= since,
            NearMissReport.latitude.is_not(None),
            NearMissReport.longitude.is_not(None),
        )
    ).all()
    count += sum(1 for n in near_misses if near(n.latitude, n.longitude))
    incidents = db.scalars(
        select(AccidentIncident).where(
            AccidentIncident.created_at >= since,
            AccidentIncident.latitude.is_not(None),
            AccidentIncident.longitude.is_not(None),
        )
    ).all()
    for inc in incidents:
        if session_id is not None and inc.monitoring_session_id == session_id:
            continue
        if inc.status == incident_service.STATUS_CANCELLED:
            continue
        if near(inc.latitude, inc.longitude):
            count += 1
    return min(count, 5)


def _build_alert(classification: str, needs_confirmation: bool, suspicion: float, level: str, incident: AccidentIncident | None, suppressed: bool) -> dict[str, Any] | None:
    if incident is not None:
        return {
            "level": "danger",
            "title": "Possible crash detected — please confirm",
            "message": (
                f"Sensor fusion flagged a {suspicion_model.CLASSIFICATION_LABELS.get(classification, classification).lower()} "
                f"(suspicion {suspicion * 100:.0f}%, {level.replace('_', ' ')}). Incident {incident.public_id} was created as "
                "AWAITING YOUR CONFIRMATION — this is not a confirmed accident. Dispatch is simulated only. "
                "If this is a real emergency in India, call 112 now."
            ),
            "requires_confirmation": True,
            "incident_public_id": incident.public_id,
            "call_emergency_number": "112",
        }
    if needs_confirmation and not suppressed:
        return {
            "level": "warning",
            "title": "Unusual motion detected — are you safe?",
            "message": (
                f"Motion pattern: {suspicion_model.CLASSIFICATION_LABELS.get(classification, classification).lower()} "
                f"(suspicion {suspicion * 100:.0f}%, {level.replace('_', ' ')}). A single unusual motion never declares an accident. "
                "If you are safe, mark it as a false alarm. If you need help, create an incident. For a real emergency in India, call 112."
            ),
            "requires_confirmation": True,
            "incident_public_id": None,
            "call_emergency_number": "112",
        }
    if classification != "normal":
        title = CLASSIFICATION_ALERT_TITLES.get(classification, "Motion event processed")
        if suppressed and needs_confirmation:
            title = "Motion noted after a recent false alarm"
        return {
            "level": "info",
            "title": title,
            "message": (
                f"Classified as {suspicion_model.CLASSIFICATION_LABELS.get(classification, classification).lower()} "
                f"(suspicion {suspicion * 100:.0f}%, {level.replace('_', ' ')}). No accident is declared for this pattern. "
                "GPS/sensor readings can be inaccurate; call 112 in a real emergency."
            ),
            "requires_confirmation": False,
            "incident_public_id": None,
            "call_emergency_number": "112",
        }
    return None


def ingest_window(db: Session, user: User, payload: SensorWindowIn) -> dict[str, Any]:
    session = db.scalar(select(MonitoringSession).where(MonitoringSession.session_id == payload.session_id))
    if session is None or (session.user_id is not None and session.user_id != user.id):
        raise SensorServiceError(404, "Monitoring session not found")
    if session.status != "active":
        raise SensorServiceError(409, "Monitoring session has ended; start a new session to send windows")

    # Idempotent ingest for offline sync / retry: same client_event_id returns the stored result.
    if payload.client_event_id:
        existing = db.scalar(select(SensorEvent).where(SensorEvent.client_event_id == payload.client_event_id))
        if existing is not None:
            if existing.user_id not in (user.id, None):
                raise SensorServiceError(409, "client_event_id already used")
            incident = existing.incident
            suppressed = bool(session.suppression_until and utcnow() < session.suppression_until)
            alert = _build_alert(
                existing.classification,
                existing.needs_confirmation,
                existing.suspicion_score,
                existing.suspicion_level,
                incident,
                suppressed,
            )
            return {"event": existing, "incident": incident, "alert": alert, "duplicate": True}

    now = utcnow()
    ts = _utc_naive(payload.timestamp)

    # Location handling: window GPS -> last known session position -> segment fallback -> unavailable.
    if payload.latitude is not None and payload.longitude is not None:
        lat, lon, acc = payload.latitude, payload.longitude, payload.gps_accuracy_m
        gps_available = True
        location_source = "window_gps"
        session.last_lat, session.last_lon, session.last_accuracy_m = lat, lon, acc
        session.last_position_at = now
    elif session.last_lat is not None and session.last_lon is not None:
        lat, lon, acc = session.last_lat, session.last_lon, session.last_accuracy_m
        gps_available = False
        location_source = "last_known_session_position"
    else:
        lat, lon, acc = None, None, None
        gps_available = False
        location_source = "unavailable"
    if payload.speed_kmh is not None:
        session.last_speed_kmh = payload.speed_kmh

    raw_samples = [s.model_dump() for s in payload.samples]
    features = extract_window_features(
        raw_samples,
        speed_kmh=payload.speed_kmh,
        prev_speed_kmh=payload.prev_speed_kmh,
        post_immobility_s=payload.post_immobility_s,
        gps_available=gps_available,
    )
    features["speed_kmh"] = payload.speed_kmh
    features["gps_available"] = gps_available

    segment, _ = assign_segment(db, lat, lon, max_km=0.4)
    corroboration = _corroboration_count(db, lat, lon, session.id, now)
    assessment = suspicion_model.assess(
        features,
        mode=session.mode,
        hour=ts.hour,
        corroboration_count=corroboration,
        gps_available=gps_available,
    )
    motion = motion_model.score_anomaly(features, classification=assessment["classification"])

    classification = assessment["classification"]
    suspicion = float(assessment["suspicion_score"])
    suppressed = bool(session.suppression_until and now < session.suppression_until)
    auto_incident_eligible = bool(assessment["auto_incident_eligible"]) and not suppressed
    needs_confirmation = bool(assessment["needs_confirmation"]) and not suppressed

    status_hint = "live" if not payload.source == "simulation" else "simulation"
    explanation = {
        "assessment": assessment,
        "motion_anomaly": motion,
        "corroboration_count": corroboration,
        "suppressed_by_recent_false_alarm": suppressed if assessment["auto_incident_eligible"] else False,
        "session_mode": session.mode,
        "location_source": location_source,
        "disclaimer": assessment["disclaimer"],
    }
    if suppressed and assessment["needs_confirmation"]:
        explanation["assessment"]["reasons"].insert(
            0,
            {
                "type": "context",
                "text": "You marked a recent alert as a false alarm; auto-escalation is suppressed for this session for "
                f"{settings.false_alarm_suppression_s} seconds.",
            },
        )

    event = SensorEvent(
        public_id=next_public_id(db, SensorEvent, SensorEvent.public_id, "RG-SE-"),
        monitoring_session_id=session.id,
        user_id=user.id,
        segment_id=segment.id if segment else None,
        client_event_id=payload.client_event_id,
        timestamp=ts,
        created_at=now,
        sample_count=len(raw_samples),
        duration_ms=int(features.get("duration_ms", 0)),
        features=features,
        accel_peak_g=float(features.get("peak_accel_g", 0.0)),
        gyro_peak_dps=float(features.get("gyro_peak_dps", 0.0)),
        speed_kmh=payload.speed_kmh,
        prev_speed_kmh=payload.prev_speed_kmh,
        speed_drop_kmh=float(features.get("speed_drop_kmh", 0.0)),
        latitude=lat,
        longitude=lon,
        gps_accuracy_m=acc,
        gps_available=gps_available,
        location_source=location_source,
        classification=classification,
        anomaly_score=motion["anomaly_score"],
        is_anomaly=bool(motion["is_anomaly"] or classification != "normal"),
        suspicion_score=suspicion,
        suspicion_level=assessment["suspicion_level"],
        needs_confirmation=needs_confirmation,
        explanation=explanation,
        source=payload.source,
        user_feedback=None,
    )
    db.add(event)
    db.flush()

    incident: AccidentIncident | None = None
    if auto_incident_eligible:
        if lat is not None and lon is not None:
            location_text = f"Approx. device location ({lat:.5f}, {lon:.5f})"
        elif segment is not None:
            lat, lon = segment.centroid_lat, segment.centroid_lon
            location_source = "segment_centroid"
            location_text = f"{segment.name} (segment centroid — GPS unavailable)"
        else:
            location_text = "Location unavailable — GPS missing"
        incident = incident_service.create_incident(
            db,
            user,
            description=(
                f"Sensor-fusion suspected incident: {assessment['classification_label'].lower()} "
                f"(suspicion {suspicion * 100:.0f}%, {assessment['suspicion_level'].replace('_', ' ')}). "
                "Auto-created as awaiting user confirmation — NOT a confirmed accident."
            ),
            latitude=lat,
            longitude=lon,
            accuracy_m=acc,
            location_text=location_text,
            location_source=location_source,
            mode=session.mode,
            trigger="sensor_fusion",
            priority=incident_service.priority_for_suspicion(suspicion),
            suspicion_score=suspicion,
            confidence=assessment["confidence"],
            confirmation_required=True,
            sensor_event=event,
            monitoring_session_id=session.id,
            segment_id=segment.id if segment else None,
            actor_label="sensor-fusion",
        )
        event.incident_id = incident.id
        event.incident = incident
        incident_service.add_timeline(
            incident,
            "sensor-fusion",
            "sensor_evidence",
            (
                f"Sensor window {event.public_id}: {assessment['classification_label']}, peak {event.accel_peak_g:.2f} g, "
                f"gyro peak {event.gyro_peak_dps:.0f} deg/s, speed drop {float(features.get('speed_drop_kmh', 0.0)):.1f} km/h, "
                f"post-event immobility {float(features.get('post_immobility_s', 0.0)):.1f} s, anomaly score {motion['anomaly_score']:.0f}/100."
            ),
            meta={
                "event_public_id": event.public_id,
                "classification": classification,
                "anomaly_score": motion["anomaly_score"],
                "suspicion_score": suspicion,
                "top_reasons": assessment["reasons"][:4],
                "applied_filters": assessment["applied_filters"],
            },
        )
        create_notification(
            db,
            user_id=user.id,
            type="incident_confirmation",
            title="Possible crash detected — confirmation needed",
            message=(
                f"Incident {incident.public_id} is awaiting your confirmation. This is not a confirmed accident. "
                "Open Emergency Response Centre to confirm or cancel. Dispatch is simulated only; call 112 in a real emergency."
            ),
            severity="danger",
            incident_id=incident.id,
        )

    session.window_count += 1
    session.event_count += 1
    if event.is_anomaly:
        session.anomaly_count += 1
    session.state = {
        **(session.state or {}),
        "last_event_public_id": event.public_id,
        "last_classification": classification,
        "last_suspicion": suspicion,
    }
    alert = _build_alert(classification, needs_confirmation, suspicion, assessment["suspicion_level"], incident, suppressed)
    db.flush()
    log_audit(
        db,
        action="sensor.window_ingest",
        user=user,
        entity_type="sensor_event",
        entity_id=event.public_id,
        detail=f"classification={classification}; suspicion={suspicion}; incident={incident.public_id if incident else 'none'}",
    )
    return {"event": event, "incident": incident, "alert": alert, "duplicate": False}


def feedback(db: Session, user: User, public_id: str, feedback_value: str) -> SensorEvent:
    event = db.scalar(select(SensorEvent).where(SensorEvent.public_id == public_id))
    if event is None or event.user_id not in (user.id, None):
        raise SensorServiceError(404, "Sensor event not found")
    now = utcnow()
    event.user_feedback = feedback_value
    if event.monitoring_session_id is not None and feedback_value == "safe_false_alarm":
        session = db.get(MonitoringSession, event.monitoring_session_id)
        if session is not None:
            session.suppression_until = now + timedelta(seconds=settings.false_alarm_suppression_s)
    if event.explanation is not None:
        event.explanation = {**event.explanation, "user_feedback": feedback_value, "feedback_at": now.isoformat()}
    db.flush()
    log_audit(
        db,
        action="sensor.feedback",
        user=user,
        entity_type="sensor_event",
        entity_id=event.public_id,
        detail=f"feedback={feedback_value}",
    )
    return event
