"""ORM -> Pydantic response builders (keeps routers small and consistent)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .models import (
    AccidentIncident,
    EmergencyContact,
    HazardReport,
    IncidentAssignment,
    NearMissReport,
    Notification,
    RiskScore,
    RoadSegment,
    SensorEvent,
)
from .schemas import (
    AssignmentOut,
    ContactOut,
    HazardOut,
    IncidentEventOut,
    IncidentOut,
    NearMissOut,
    NotificationOut,
    RiskDetailOut,
    RiskFactorOut,
    SegmentRiskOut,
    SensorEventOut,
)
from .utils import utcnow
from .ml.risk_model import DISCLAIMER as RISK_DISCLAIMER


def risk_detail_out(row: RiskScore) -> RiskDetailOut:
    return RiskDetailOut(
        score=row.score,
        level=row.level,
        confidence=row.confidence,
        heuristic_score=row.heuristic_score,
        ml_prior=row.ml_prior,
        previous_score=row.previous_score,
        trend=row.trend,
        factors=[RiskFactorOut(**f) for f in (row.factors or [])],
        ml_details=row.ml_details or {},
        evidence=row.evidence or {},
        summary=row.summary,
        methodology=row.methodology,
        model_version=row.model_version,
        computed_at=row.computed_at,
        disclaimer=RISK_DISCLAIMER,
    )


def segment_out(segment: RoadSegment) -> SegmentRiskOut:
    if segment.risk_score is None:
        raise ValueError(f"Segment {segment.code} has no computed risk score")
    return SegmentRiskOut(
        id=segment.id,
        code=segment.code,
        name=segment.name,
        road_type=segment.road_type,
        description=segment.description,
        length_km=segment.length_km,
        speed_limit_kmh=segment.speed_limit_kmh,
        lanes=segment.lanes,
        surface_quality=segment.surface_quality,
        lighting_quality=segment.lighting_quality,
        geometry=segment.geometry or [],
        centroid_lat=segment.centroid_lat,
        centroid_lon=segment.centroid_lon,
        district=segment.district,
        source=segment.source,
        risk=risk_detail_out(segment.risk_score),
    )


def hazard_out(h: HazardReport, current_user_id: int | None = None) -> HazardOut:
    return HazardOut(
        id=h.id,
        public_id=h.public_id,
        type=h.type,
        severity=h.severity,
        description=h.description,
        latitude=h.latitude,
        longitude=h.longitude,
        accuracy_m=h.accuracy_m,
        location_text=h.location_text,
        status=h.status,
        corroboration_count=h.corroboration_count,
        segment_id=h.segment_id,
        segment_name=h.segment.name if h.segment else None,
        source=h.source,
        client_event_id=h.client_event_id,
        is_mine=bool(current_user_id is not None and h.user_id == current_user_id),
        created_at=h.created_at,
        updated_at=h.updated_at,
    )


def near_miss_out(nm: NearMissReport, current_user_id: int | None = None) -> NearMissOut:
    return NearMissOut(
        id=nm.id,
        public_id=nm.public_id,
        context=nm.context,
        involved_party=nm.involved_party,
        severity=nm.severity,
        perceived_speed_kmh=nm.perceived_speed_kmh,
        hour=nm.hour,
        lighting=nm.lighting,
        description=nm.description,
        latitude=nm.latitude,
        longitude=nm.longitude,
        accuracy_m=nm.accuracy_m,
        location_text=nm.location_text,
        pattern=nm.pattern,
        pattern_confidence=nm.pattern_confidence,
        probabilities=nm.probabilities,
        key_factors=nm.key_factors,
        status=nm.status,
        segment_id=nm.segment_id,
        segment_name=nm.segment.name if nm.segment else None,
        source=nm.source,
        client_event_id=nm.client_event_id,
        is_mine=bool(current_user_id is not None and nm.user_id == current_user_id),
        created_at=nm.created_at,
        updated_at=nm.updated_at,
    )


def sensor_event_out(ev: SensorEvent) -> SensorEventOut:
    return SensorEventOut(
        id=ev.id,
        public_id=ev.public_id,
        session_id=ev.session.session_id if ev.session else None,
        timestamp=ev.timestamp,
        sample_count=ev.sample_count,
        duration_ms=ev.duration_ms,
        features=ev.features or {},
        accel_peak_g=ev.accel_peak_g,
        gyro_peak_dps=ev.gyro_peak_dps,
        speed_kmh=ev.speed_kmh,
        prev_speed_kmh=ev.prev_speed_kmh,
        speed_drop_kmh=ev.speed_drop_kmh,
        latitude=ev.latitude,
        longitude=ev.longitude,
        gps_accuracy_m=ev.gps_accuracy_m,
        gps_available=ev.gps_available,
        location_source=ev.location_source,
        classification=ev.classification,
        anomaly_score=ev.anomaly_score,
        is_anomaly=ev.is_anomaly,
        suspicion_score=ev.suspicion_score,
        suspicion_level=ev.suspicion_level,
        needs_confirmation=ev.needs_confirmation,
        explanation=ev.explanation or {},
        incident_id=ev.incident_id,
        incident_public_id=ev.incident.public_id if ev.incident else None,
        user_feedback=ev.user_feedback,
        source=ev.source,
        client_event_id=ev.client_event_id,
        created_at=ev.created_at,
    )


def assignment_out(a: IncidentAssignment) -> AssignmentOut:
    return AssignmentOut(
        id=a.id,
        status=a.status,
        eta_minutes=a.eta_minutes,
        distance_km=a.distance_km,
        note=a.note,
        assigned_at=a.assigned_at,
        updated_at=a.updated_at,
        responder_id=a.responder_id,
        responder_name=a.responder.name if a.responder else "Unknown responder",
        responder_kind=a.responder.kind if a.responder else "unknown",
        responder_phone=a.responder.phone if a.responder else "",
        is_simulated=a.responder.is_simulated if a.responder else True,
    )


def incident_out(inc: AccidentIncident, now: datetime | None = None) -> IncidentOut:
    now = now or utcnow()
    overdue = bool(
        inc.status == "awaiting_confirmation"
        and inc.confirmation_deadline is not None
        and now > inc.confirmation_deadline
    )
    return IncidentOut(
        id=inc.id,
        public_id=inc.public_id,
        status=inc.status,
        priority=inc.priority,
        suspicion_score=inc.suspicion_score,
        confidence=inc.confidence,
        trigger=inc.trigger,
        mode=inc.mode,
        latitude=inc.latitude,
        longitude=inc.longitude,
        accuracy_m=inc.accuracy_m,
        location_source=inc.location_source,
        location_text=inc.location_text,
        description=inc.description,
        is_simulation=inc.is_simulation,
        false_alarm=inc.false_alarm,
        confirmation_required=inc.confirmation_required,
        confirmation_deadline=inc.confirmation_deadline,
        confirmation_overdue=overdue,
        confirmed_at=inc.confirmed_at,
        escalated_at=inc.escalated_at,
        resolved_at=inc.resolved_at,
        cancelled_at=inc.cancelled_at,
        created_at=inc.created_at,
        updated_at=inc.updated_at,
        events=[IncidentEventOut.model_validate(e) for e in (inc.events or [])],
        assignments=[assignment_out(a) for a in (inc.assignments or [])],
        sensor_event_public_id=inc.sensor_event.public_id if inc.sensor_event else None,
    )


def notification_out(n: Notification) -> NotificationOut:
    return NotificationOut.model_validate(n)


def contact_out(c: EmergencyContact) -> ContactOut:
    return ContactOut.model_validate(c)


def risk_dict(row: RiskScore) -> dict[str, Any]:
    return risk_detail_out(row).model_dump()
