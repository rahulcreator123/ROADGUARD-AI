"""Judging-day guided demo scenarios (all synthetic) and workspace reset."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..ml import near_miss_model, synthetic
from ..models import (
    AccidentIncident,
    AuditLog,
    EmergencyContact,
    HazardReport,
    IncidentAssignment,
    IncidentEvent,
    MonitoringSession,
    NearMissReport,
    Notification,
    Responder,
    RiskScore,
    RiskSnapshot,
    RoadSegment,
    SensorEvent,
    User,
    UserSettings,
)
from ..schemas import DemoRunOut, DemoScenarioInfo, HotspotOut, SensorWindowIn
from ..serializers import (
    hazard_out,
    incident_out,
    near_miss_out,
    segment_out,
    sensor_event_out,
)
from ..utils import haversine_km, utcnow
from . import incident_service, sensor_service
from .audit import log_audit
from .ids import next_public_id
from .risk_service import get_hotspots, recompute_segment

SCENARIO_DEFS: list[dict[str, Any]] = [
    {
        "id": "s1-rising-risk",
        "layer": "PREVENT",
        "title": "Rising risk on GST Road after fresh reports",
        "description": (
            "Add four fresh high-severity hazard reports and two high-severity near-miss reports on SEG-001 "
            "(GST Road highway stretch), then recompute its hybrid risk score. The composite index rises from "
            "moderate toward high and the trend flips to rising."
        ),
        "steps": [
            "Run the scenario from the dashboard or Risk Map.",
            "Watch SEG-001 risk score and factor breakdown change in the response.",
            "Open Risk Map to inspect the segment factors and the updated forecast trend.",
        ],
    },
    {
        "id": "s2-unusual-motion",
        "layer": "PROTECT",
        "title": "Unusual motion detected — needs confirmation, no incident",
        "description": (
            "Send one synthetic unusual-motion sensor window through the fusion pipeline. It is flagged with "
            "moderate-to-high accident suspicion and requires user confirmation, but no incident is auto-created "
            "because a single odd motion spike is not proof of a crash."
        ),
        "steps": [
            "Run the scenario to ingest the synthetic window.",
            "Inspect classification, suspicion score, anomaly score and reasons in Rider Safety / Live Monitor.",
            "Use 'I'm safe' to apply the false-alarm suppression filter, or create an incident manually if needed.",
        ],
    },
    {
        "id": "s3-school-zone-hotspot",
        "layer": "PREVENT",
        "title": "School-zone near-miss cluster becomes a hotspot",
        "description": (
            "Add four high-severity near-miss reports around the Guindy–Velachery School Zone Link (SEG-003). "
            "DBSCAN groups them with existing reports into a dense school-zone hotspot and the segment risk index rises."
        ),
        "steps": [
            "Run the scenario and review the hotspot report count before vs after.",
            "Open Risk Map and switch on the Hotspots layer to see the DBSCAN cluster.",
            "Open Analytics to compare near-miss patterns around school zones.",
        ],
    },
    {
        "id": "s4-crash-workflow",
        "layer": "RESCUE",
        "title": "Crash-like impact window → simulated rescue workflow",
        "description": (
            "Send one synthetic crash-like impact window at Guindy Junction. Fusion creates an incident in "
            "awaiting_confirmation (NOT a confirmed accident). Confirm it, start simulated dispatch, and advance "
            "simulated responders in the Emergency Response Centre."
        ),
        "steps": [
            "Run the scenario; note incident public ID and status awaiting_confirmation.",
            "Open Emergency and Confirm Incident, then start Simulated Dispatch.",
            "Advance simulated responders, then resolve the incident. Call 112 in any real emergency.",
        ],
    },
]

SCENARIO_IDS = tuple(s["id"] for s in SCENARIO_DEFS)


def list_scenarios() -> list[DemoScenarioInfo]:
    return [DemoScenarioInfo(**spec) for spec in SCENARIO_DEFS]


def _get_segment(db: Session, code: str) -> RoadSegment:
    segment = db.scalar(select(RoadSegment).where(RoadSegment.code == code))
    if segment is None:
        raise LookupError(f"Demo segment {code} is missing; reset demo data from Admin.")
    return segment


def _add_hazard(
    db: Session,
    user: User,
    segment: RoadSegment,
    *,
    dlat: float,
    dlon: float,
    htype: str,
    severity: str,
    description: str,
    location_text: str,
    created_at: Any,
) -> HazardReport:
    lat = round(segment.centroid_lat + dlat, 5)
    lon = round(segment.centroid_lon + dlon, 5)
    hazard = HazardReport(
        public_id=next_public_id(db, HazardReport, HazardReport.public_id, "RG-HZ-"),
        user_id=user.id,
        segment_id=segment.id,
        type=htype,
        severity=severity,
        description=description,
        latitude=lat,
        longitude=lon,
        accuracy_m=18.0,
        location_text=location_text,
        status="reported",
        corroboration_count=0,
        source="demo",
        created_at=created_at,
        updated_at=created_at,
    )
    db.add(hazard)
    db.flush()
    log_audit(
        db,
        action="demo.hazard_report",
        user=user,
        entity_type="hazard",
        entity_id=hazard.public_id,
        detail=f"scenario report on {segment.code}; type={htype}; severity={severity}",
    )
    return hazard


def _add_near_miss(
    db: Session,
    user: User,
    segment: RoadSegment,
    *,
    dlat: float,
    dlon: float,
    context: str,
    party: str,
    severity: str,
    speed: float,
    hour: int,
    lighting: str,
    description: str,
    created_at: Any,
) -> NearMissReport:
    lat = round(segment.centroid_lat + dlat, 5)
    lon = round(segment.centroid_lon + dlon, 5)
    payload = {
        "context": context,
        "involved_party": party,
        "lighting": lighting,
        "perceived_speed_kmh": speed,
        "hour": hour,
    }
    classification = near_miss_model.classify(payload)
    nm = NearMissReport(
        public_id=next_public_id(db, NearMissReport, NearMissReport.public_id, "RG-NM-"),
        user_id=user.id,
        segment_id=segment.id,
        context=context,
        involved_party=party,
        severity=severity,
        perceived_speed_kmh=speed,
        hour=hour,
        lighting=lighting,
        description=description,
        latitude=lat,
        longitude=lon,
        accuracy_m=18.0,
        location_text=f"{segment.name} (demo report)",
        pattern=classification["pattern"],
        pattern_confidence=classification["confidence"],
        probabilities=classification["probabilities"],
        key_factors=classification["key_factors"],
        status="reported",
        source="demo",
        created_at=created_at,
        updated_at=created_at,
    )
    db.add(nm)
    db.flush()
    log_audit(
        db,
        action="demo.near_miss_report",
        user=user,
        entity_type="near_miss",
        entity_id=nm.public_id,
        detail=f"scenario report on {segment.code}; context={context}; party={party}; pattern={nm.pattern}",
    )
    return nm


def _step_list_done(steps: list[str]) -> list[str]:
    return [f"Done: {s}" for s in steps]


def _run_s1(db: Session, user: User, now: datetime) -> DemoRunOut:
    segment = _get_segment(db, "SEG-001")
    before_row = recompute_segment(db, segment, now)
    before_score, before_level = before_row.score, before_row.level

    hazards: list[HazardReport] = []
    specs = [
        (0.0004, 0.0002, "pothole", "high", "Fresh cluster of potholes reported near Chromepet junction.", "GST Road near Chromepet"),
        (-0.0003, 0.0005, "pothole", "high", "Second deep pothole on the service lane after rain.", "GST Road service lane"),
        (0.0002, -0.0004, "damaged_road", "high", "Broken slab and exposed rebar on the left lane.", "GST Road near Tambaram"),
        (-0.0005, 0.0002, "speed_risk", "high", "Repeated speeding and sudden lane changes during rush hour.", "GST Road near Pallavaram"),
    ]
    for i, (dlat, dlon, htype, sev, desc, loc) in enumerate(specs):
        hazards.append(
            _add_hazard(
                db,
                user,
                segment,
                dlat=dlat,
                dlon=dlon,
                htype=htype,
                severity=sev,
                description=desc,
                location_text=loc,
                created_at=now - timedelta(minutes=i + 1),
            )
        )

    near_misses = [
        _add_near_miss(
            db,
            user,
            segment,
            dlat=0.0003,
            dlon=0.0003,
            context="highway_merge",
            party="two_wheeler",
            severity="high",
            speed=62.0,
            hour=19,
            lighting="night",
            description="Two-wheeler merged into the fast lane without looking; car braked hard.",
            created_at=now - timedelta(minutes=6),
        ),
        _add_near_miss(
            db,
            user,
            segment,
            dlat=-0.0002,
            dlon=0.0004,
            context="curve",
            party="car",
            severity="high",
            speed=60.0,
            hour=20,
            lighting="night",
            description="Car drifted across the lane on the flyover curve at speed.",
            created_at=now - timedelta(minutes=7),
        ),
    ]
    db.flush()
    after_row = recompute_segment(db, segment, now)
    db.flush()
    after_score, after_level = after_row.score, after_row.level
    rose = after_score > before_score

    summary = (
        f"Added 4 hazard reports and 2 near-miss reports to {segment.code} ({segment.name}). "
        f"Composite risk moved from {before_score}/100 ({before_level}) to {after_score}/100 ({after_level})"
        f"{' — rising' if rose else ''}. Composite risk index, not a crash probability."
    )
    data = {
        "segment": segment_out(segment).model_dump(mode="json"),
        "before": {"score": before_score, "level": before_level},
        "after": {"score": after_score, "level": after_level, "trend": after_row.trend},
        "risk_rose": rose,
        "added_hazards": [hazard_out(h, user.id).model_dump(mode="json") for h in hazards],
        "added_near_misses": [near_miss_out(n, user.id).model_dump(mode="json") for n in near_misses],
    }
    return DemoRunOut(
        scenario_id="s1-rising-risk",
        title=SCENARIO_DEFS[0]["title"],
        summary=summary,
        steps=_step_list_done(SCENARIO_DEFS[0]["steps"]),
        data=data,
    )


def _run_s2(db: Session, user: User, now: datetime) -> DemoRunOut:
    segment = _get_segment(db, "SEG-002")
    session = sensor_service.create_session(db, user, mode="two_wheeler", source="simulation")
    window = synthetic.generate_window("unusual_motion", seed=42)
    payload = SensorWindowIn(
        session_id=session.session_id,
        timestamp=now,
        latitude=round(segment.centroid_lat + 0.0002, 5),
        longitude=round(segment.centroid_lon + 0.0001, 5),
        gps_accuracy_m=12.0,
        speed_kmh=window["speed_kmh"],
        prev_speed_kmh=window["prev_speed_kmh"],
        post_immobility_s=window["post_immobility_s"],
        samples=window["samples"],
        source="simulation",
        note="Demo scenario 2: synthetic unusual-motion window",
    )
    result = sensor_service.ingest_window(db, user, payload)
    sensor_service.stop_session(db, session)
    event = result["event"]
    incident = result["incident"]
    alert = result["alert"]
    assessment = event.explanation.get("assessment", {}) if event.explanation else {}
    db.flush()

    summary = (
        f"Synthetic unusual-motion window ({event.public_id}) classified as "
        f"'{assessment.get('classification_label', event.classification)}' with suspicion "
        f"{event.suspicion_score * 100:.0f}% ({event.suspicion_level.replace('_', ' ')}). "
        f"needs_confirmation={event.needs_confirmation}; incident auto-created={incident is not None}."
    )
    data = {
        "session": {"session_id": session.session_id, "mode": session.mode, "status": session.status},
        "event": sensor_event_out(event).model_dump(mode="json"),
        "alert": alert,
        "incident_created": incident is not None,
        "incident": incident_out(incident).model_dump(mode="json") if incident is not None else None,
        "guidance": [
            "A single unusual window is never treated as a confirmed crash.",
            "Use Rider Safety to mark this window as 'I'm safe' (applies false-alarm suppression) or report an incident manually.",
            "In a real emergency in India, call 112.",
        ],
    }
    return DemoRunOut(
        scenario_id="s2-unusual-motion",
        title=SCENARIO_DEFS[1]["title"],
        summary=summary,
        steps=_step_list_done(SCENARIO_DEFS[1]["steps"]),
        data=data,
    )


def _cluster_near(centroid_lat: float, centroid_lon: float, clusters: list[dict[str, Any]], max_km: float = 0.2) -> dict[str, Any] | None:
    best: dict[str, Any] | None = None
    best_d = float("inf")
    for cluster in clusters:
        d = haversine_km(centroid_lat, centroid_lon, cluster["centroid_lat"], cluster["centroid_lon"])
        if d <= max_km and d < best_d:
            best, best_d = cluster, d
    return best


def _run_s3(db: Session, user: User, now: datetime) -> DemoRunOut:
    segment = _get_segment(db, "SEG-003")
    before_row = recompute_segment(db, segment, now)
    before_score, before_level = before_row.score, before_row.level
    before_cluster = _cluster_near(segment.centroid_lat, segment.centroid_lon, get_hotspots(db)["items"])
    before_count = int(before_cluster["report_count"]) if before_cluster else 0

    specs = [
        (0.0002, 0.0001, "school_zone", "pedestrian", "high", 30.0, 8, "daylight", "Child stepped onto the zebra crossing as a scooter approached."),
        (-0.0002, 0.0002, "school_zone", "two_wheeler", "high", 40.0, 15, "daylight", "Two-wheeler swerved around a school van parked at the gate."),
        (0.0003, -0.0001, "pedestrian_crossing", "cyclist", "high", 25.0, 9, "daylight", "Cyclist braked sharply to avoid a student running across."),
        (-0.0001, -0.0002, "school_zone", "car", "high", 35.0, 16, "daylight", "Car failed to slow at the school speed hump and stopped inches from a parent."),
    ]
    added: list[NearMissReport] = []
    for i, (dlat, dlon, context, party, sev, speed, hour, lighting, desc) in enumerate(specs):
        added.append(
            _add_near_miss(
                db,
                user,
                segment,
                dlat=dlat,
                dlon=dlon,
                context=context,
                party=party,
                severity=sev,
                speed=speed,
                hour=hour,
                lighting=lighting,
                description=desc,
                created_at=now - timedelta(minutes=i + 1),
            )
        )
    db.flush()
    after_row = recompute_segment(db, segment, now)
    after_score, after_level = after_row.score, after_row.level
    after_clusters = get_hotspots(db)["items"]
    focus = _cluster_near(segment.centroid_lat, segment.centroid_lon, after_clusters)
    after_count = int(focus["report_count"]) if focus else 0
    db.flush()

    summary = (
        f"Added 4 high-severity near-miss reports around {segment.code} ({segment.name}). "
        f"School-zone hotspot reports went from {before_count} to {after_count}; segment composite risk "
        f"moved from {before_score} ({before_level}) to {after_score} ({after_level}). "
        "Hotspots are unverified DBSCAN clusters of community reports, not confirmed crash locations."
    )
    data = {
        "segment": {
            "code": segment.code,
            "name": segment.name,
            "lat": segment.centroid_lat,
            "lon": segment.centroid_lon,
        },
        "before": {
            "risk_score": before_score,
            "risk_level": before_level,
            "hotspot_report_count": before_count,
        },
        "after": {
            "risk_score": after_score,
            "risk_level": after_level,
            "hotspot_report_count": after_count,
        },
        "focus_hotspot": HotspotOut.model_validate(focus).model_dump(mode="json") if focus else None,
        "hotspots": [HotspotOut.model_validate(c).model_dump(mode="json") for c in after_clusters],
        "added_near_misses": [near_miss_out(n, user.id).model_dump(mode="json") for n in added],
    }
    return DemoRunOut(
        scenario_id="s3-school-zone-hotspot",
        title=SCENARIO_DEFS[2]["title"],
        summary=summary,
        steps=_step_list_done(SCENARIO_DEFS[2]["steps"]),
        data=data,
    )


def _run_s4(db: Session, user: User, now: datetime) -> DemoRunOut:
    segment = _get_segment(db, "SEG-008")
    session = sensor_service.create_session(db, user, mode="two_wheeler", source="simulation")
    window = synthetic.generate_window("crash_impact", seed=42)
    payload = SensorWindowIn(
        session_id=session.session_id,
        timestamp=now,
        latitude=round(segment.centroid_lat + 0.0003, 5),
        longitude=round(segment.centroid_lon - 0.0001, 5),
        gps_accuracy_m=12.0,
        speed_kmh=window["speed_kmh"],
        prev_speed_kmh=window["prev_speed_kmh"],
        post_immobility_s=window["post_immobility_s"],
        samples=window["samples"],
        source="simulation",
        note="Demo scenario 4: synthetic crash-like impact window",
    )
    result = sensor_service.ingest_window(db, user, payload)
    sensor_service.stop_session(db, session)
    event = result["event"]
    incident: AccidentIncident | None = result["incident"]
    alert = result["alert"]
    db.flush()

    if incident is None:
        summary = (
            f"Synthetic crash-like window {event.public_id} scored suspicion {event.suspicion_score:.2f} "
            f"({event.suspicion_level}) — below the auto-incident rule, so no incident was created automatically."
        )
        data = {
            "session": {"session_id": session.session_id, "status": session.status},
            "event": sensor_event_out(event).model_dump(mode="json"),
            "alert": alert,
            "incident": None,
        }
    else:
        summary = (
            f"Synthetic crash-like window {event.public_id} created incident {incident.public_id} in status "
            f"'{incident.status}' (priority {incident.priority}, suspicion {event.suspicion_score:.2f}). "
            "It is NOT a confirmed accident. Confirm it, start simulated dispatch and advance responders in "
            "the Emergency Response Centre. Dispatch is simulated only — call 112 in a real emergency."
        )
        data = {
            "session": {"session_id": session.session_id, "status": session.status},
            "event": sensor_event_out(event).model_dump(mode="json"),
            "alert": alert,
            "incident": incident_out(incident).model_dump(mode="json"),
            "next_steps": [
                "Open Emergency and press 'Confirm incident' (human verification).",
                "Press 'Start simulated dispatch' to assign the nearest simulated units and alert emergency contacts in simulation.",
                "Advance each simulated responder, then resolve the incident.",
                "Use 'False alarm / cancel' instead if the rider is safe.",
            ],
        }
    return DemoRunOut(
        scenario_id="s4-crash-workflow",
        title=SCENARIO_DEFS[3]["title"],
        summary=summary,
        steps=_step_list_done(SCENARIO_DEFS[3]["steps"]),
        data=data,
    )


def run_scenario(db: Session, user: User, scenario_id: str) -> DemoRunOut:
    if scenario_id not in SCENARIO_IDS:
        raise LookupError(f"Unknown demo scenario '{scenario_id}'. Available: {', '.join(SCENARIO_IDS)}")
    now = utcnow()
    if scenario_id == "s1-rising-risk":
        return _run_s1(db, user, now)
    if scenario_id == "s2-unusual-motion":
        return _run_s2(db, user, now)
    if scenario_id == "s3-school-zone-hotspot":
        return _run_s3(db, user, now)
    return _run_s4(db, user, now)


def reset_demo(db: Session) -> dict[str, Any]:
    """Delete all rows and re-seed the synthetic demo workspace."""
    from ..seed import seed_database

    db.execute(update(SensorEvent).values(incident_id=None))
    db.execute(update(AccidentIncident).values(sensor_event_id=None))
    db.flush()
    delete_order = [
        AuditLog,
        IncidentAssignment,
        IncidentEvent,
        Notification,
        RiskSnapshot,
        RiskScore,
        SensorEvent,
        AccidentIncident,
        MonitoringSession,
        NearMissReport,
        HazardReport,
        Responder,
        RoadSegment,
        EmergencyContact,
        UserSettings,
        User,
    ]
    for model in delete_order:
        db.execute(delete(model))
    db.flush()
    db.expunge_all()
    counts = seed_database(db)
    db.flush()
    return counts
