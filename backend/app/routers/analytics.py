from __future__ import annotations

import csv
import io
from datetime import datetime, time, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..deps import AdminUser, CurrentUser, DbSession
from ..models import (
    AccidentIncident,
    EmergencyContact,
    HazardReport,
    MonitoringSession,
    NearMissReport,
    Notification,
    RiskScore,
    RoadSegment,
    SensorEvent,
)
from ..services import risk_service
from ..utils import utcnow

router = APIRouter(prefix="/analytics", tags=["analytics & export"])

INCIDENT_STATUSES = (
    "awaiting_confirmation",
    "confirmed",
    "escalated_simulated",
    "resolved",
    "cancelled_false_alarm",
)
PRIORITIES = ("P1", "P2", "P3", "P4")


def _group_counts(db: Session, model, column, *where) -> dict[str, int]:
    stmt = select(column, func.count()).select_from(model)
    for clause in where:
        stmt = stmt.where(clause)
    stmt = stmt.group_by(column)
    return {str(k): int(v) for k, v in db.execute(stmt).all()}


def _daily_counts(db: Session, model, since: datetime, days: int, today) -> list[tuple[str, int]]:
    rows = db.execute(
        select(func.date(model.created_at), func.count())
        .where(model.created_at >= since)
        .group_by(func.date(model.created_at))
    ).all()
    found = {str(d): int(c) for d, c in rows}
    out: list[tuple[str, int]] = []
    for offset in range(days - 1, -1, -1):
        day = (today - timedelta(days=offset)).isoformat()
        out.append((day, found.get(day, 0)))
    return out


def _report_aggregates(db: Session, days: int) -> dict[str, Any]:
    now = utcnow()
    today = now.date()
    since = datetime.combine(today - timedelta(days=days - 1), time.min)
    hazards = list(db.scalars(select(HazardReport.created_at).where(HazardReport.created_at >= since)).all())
    hazard_daily: dict[str, int] = {}
    for created in hazards:
        key = created.date().isoformat()
        hazard_daily[key] = hazard_daily.get(key, 0) + 1
    nm_dates = db.scalars(select(NearMissReport.created_at).where(NearMissReport.created_at >= since)).all()
    nm_daily: dict[str, int] = {}
    for created in nm_dates:
        key = created.date().isoformat()
        nm_daily[key] = nm_daily.get(key, 0) + 1
    daily = [
        {
            "date": (today - timedelta(days=offset)).isoformat(),
            "hazards": hazard_daily.get((today - timedelta(days=offset)).isoformat(), 0),
            "near_misses": nm_daily.get((today - timedelta(days=offset)).isoformat(), 0),
        }
        for offset in range(days - 1, -1, -1)
    ]
    hazard_total = int(db.scalar(select(func.count()).select_from(HazardReport)) or 0)
    nm_total = int(db.scalar(select(func.count()).select_from(NearMissReport)) or 0)
    return {
        "window_days": days,
        "since": since,
        "hazards": {
            "total": hazard_total,
            "in_window": len(hazards),
            "by_type": _group_counts(db, HazardReport, HazardReport.type, HazardReport.status != "rejected"),
            "by_severity": _group_counts(db, HazardReport, HazardReport.severity, HazardReport.status != "rejected"),
            "by_status": _group_counts(db, HazardReport, HazardReport.status),
        },
        "near_misses": {
            "total": nm_total,
            "in_window": len(nm_dates),
            "by_context": _group_counts(db, NearMissReport, NearMissReport.context, NearMissReport.status != "rejected"),
            "by_pattern": _group_counts(db, NearMissReport, NearMissReport.pattern, NearMissReport.status != "rejected"),
            "by_severity": _group_counts(db, NearMissReport, NearMissReport.severity, NearMissReport.status != "rejected"),
            "by_status": _group_counts(db, NearMissReport, NearMissReport.status),
        },
        "daily": daily,
    }


@router.get("/overview")
def overview(db: DbSession, admin: AdminUser) -> dict[str, Any]:
    now = utcnow()
    days = 30
    today = now.date()
    since = datetime.combine(today - timedelta(days=days - 1), time.min)
    risk_service.ensure_risk_rows(db)
    risk_rows = list(db.scalars(select(RiskScore)).all())
    incident_by_status = _group_counts(db, AccidentIncident, AccidentIncident.status)
    incident_by_priority = _group_counts(db, AccidentIncident, AccidentIncident.priority)
    incident_by_trigger = _group_counts(db, AccidentIncident, AccidentIncident.trigger)
    for key in INCIDENT_STATUSES:
        incident_by_status.setdefault(key, 0)
    for key in PRIORITIES:
        incident_by_priority.setdefault(key, 0)
    incident_total = int(db.scalar(select(func.count()).select_from(AccidentIncident)) or 0)
    incidents_recent = int(
        db.scalar(
            select(func.count()).select_from(AccidentIncident).where(AccidentIncident.created_at >= since)
        )
        or 0
    )
    incident_daily = _daily_counts(db, AccidentIncident, since, 14, today)
    sensor_by_class = _group_counts(
        db, SensorEvent, SensorEvent.classification, SensorEvent.created_at >= since
    )
    sensor_recent = int(
        db.scalar(select(func.count()).select_from(SensorEvent).where(SensorEvent.created_at >= since)) or 0
    )
    sensor_anomalies = int(
        db.scalar(
            select(func.count())
            .select_from(SensorEvent)
            .where(SensorEvent.created_at >= since, SensorEvent.is_anomaly.is_(True))
        )
        or 0
    )
    sensor_daily = _daily_counts(db, SensorEvent, since, 14, today)
    sessions_total = int(db.scalar(select(func.count()).select_from(MonitoringSession)) or 0)
    sessions_active = int(
        db.scalar(
            select(func.count()).select_from(MonitoringSession).where(MonitoringSession.status == "active")
        )
        or 0
    )
    hotspots = risk_service.get_hotspots(db, days=45)
    reports = _report_aggregates(db, 30)
    return {
        "generated_at": now,
        "risk": {
            "summary": risk_service.risk_summary(risk_rows),
            "top_segments": [
                {
                    "segment_id": r.segment_id,
                    "code": r.segment.code if r.segment else None,
                    "name": r.segment.name if r.segment else None,
                    "score": r.score,
                    "level": r.level,
                    "trend": r.trend,
                }
                for r in sorted(risk_rows, key=lambda x: -x.score)[:5]
            ],
            "disclaimer": risk_service.risk_disclaimer(),
        },
        "reports": reports,
        "incidents": {
            "total": incident_total,
            "last_30d": incidents_recent,
            "by_status": incident_by_status,
            "by_priority": incident_by_priority,
            "by_trigger": incident_by_trigger,
            "daily_14d": [{"date": d, "count": c} for d, c in incident_daily],
        },
        "sensors": {
            "sessions_total": sessions_total,
            "sessions_active": sessions_active,
            "events_last_30d": sensor_recent,
            "anomalies_last_30d": sensor_anomalies,
            "by_classification_last_30d": sensor_by_class,
            "daily_14d": [{"date": d, "count": c} for d, c in sensor_daily],
        },
        "hotspots": {
            "count": len(hotspots["items"]),
            "top": hotspots["items"][:5],
            "disclaimer": hotspots["disclaimer"],
        },
    }


@router.get("/rider")
def rider_analytics(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    now = utcnow()
    today = now.date()
    since = datetime.combine(today - timedelta(days=29), time.min)
    hazards = int(db.scalar(select(func.count()).select_from(HazardReport).where(HazardReport.user_id == user.id)) or 0)
    near_misses = int(
        db.scalar(select(func.count()).select_from(NearMissReport).where(NearMissReport.user_id == user.id)) or 0
    )
    incidents = list(db.scalars(select(AccidentIncident).where(AccidentIncident.user_id == user.id)).all())
    incidents_by_status = {k: 0 for k in INCIDENT_STATUSES}
    for inc in incidents:
        incidents_by_status[inc.status] = incidents_by_status.get(inc.status, 0) + 1
    sessions = list(
        db.scalars(
            select(MonitoringSession)
            .where(MonitoringSession.user_id == user.id)
            .order_by(MonitoringSession.started_at.desc())
        ).all()
    )
    events = list(
        db.scalars(
            select(SensorEvent)
            .where(SensorEvent.user_id == user.id, SensorEvent.created_at >= since)
            .order_by(SensorEvent.created_at.desc())
        ).all()
    )
    by_class: dict[str, int] = {}
    for ev in events:
        by_class[ev.classification] = by_class.get(ev.classification, 0) + 1
    unread = int(
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        )
        or 0
    )
    contacts = int(
        db.scalar(
            select(func.count()).select_from(EmergencyContact).where(EmergencyContact.user_id == user.id)
        )
        or 0
    )
    last_event = events[0] if events else None
    my_near_misses = list(
        db.scalars(
            select(NearMissReport)
            .where(NearMissReport.user_id == user.id, NearMissReport.status != "rejected")
            .order_by(NearMissReport.created_at.desc())
            .limit(10)
        ).all()
    )
    pattern_counts: dict[str, int] = {}
    for nm in my_near_misses:
        if nm.pattern:
            pattern_counts[nm.pattern] = pattern_counts.get(nm.pattern, 0) + 1
    settings = user.settings
    return {
        "generated_at": now,
        "user": {"id": user.id, "name": user.name, "email": user.email},
        "reports": {"hazards": hazards, "near_misses": near_misses},
        "incidents": {
            "total": len(incidents),
            "by_status": incidents_by_status,
            "active": sum(
                incidents_by_status[k]
                for k in ("awaiting_confirmation", "confirmed", "escalated_simulated")
            ),
        },
        "sensors": {
            "sessions_total": len(sessions),
            "sessions_active": sum(1 for s in sessions if s.status == "active"),
            "last_session": {
                "session_id": sessions[0].session_id,
                "mode": sessions[0].mode,
                "source": sessions[0].source,
                "status": sessions[0].status,
                "started_at": sessions[0].started_at,
                "window_count": sessions[0].window_count,
                "anomaly_count": sessions[0].anomaly_count,
            }
            if sessions
            else None,
            "events_last_30d": len(events),
            "anomalies_last_30d": sum(1 for e in events if e.is_anomaly),
            "by_classification_last_30d": by_class,
            "last_event": {
                "public_id": last_event.public_id,
                "classification": last_event.classification,
                "suspicion_score": last_event.suspicion_score,
                "suspicion_level": last_event.suspicion_level,
                "needs_confirmation": last_event.needs_confirmation,
                "created_at": last_event.created_at,
            }
            if last_event
            else None,
        },
        "recent_near_miss_patterns": pattern_counts,
        "notifications_unread": unread,
        "emergency_contacts": contacts,
        "safety_settings": {
            "sensor_monitoring_consent": bool(settings and settings.sensor_monitoring_consent),
            "location_permission_ack": bool(settings and settings.location_permission_ack),
        },
        "disclaimer": (
            "Personal activity summary on this device account. Simulated dispatch only; call 112 in a real emergency."
        ),
    }


@router.get("/reports")
def report_analytics(
    db: DbSession,
    admin: AdminUser,
    days: int = Query(default=30, ge=1, le=90),
) -> dict[str, Any]:
    reports = _report_aggregates(db, days)
    verified_hazards = int(
        db.scalar(select(func.count()).select_from(HazardReport).where(HazardReport.status == "verified")) or 0
    )
    verified_near = int(
        db.scalar(select(func.count()).select_from(NearMissReport).where(NearMissReport.status == "verified")) or 0
    )
    moderated_hazards = int(
        db.scalar(
            select(func.count())
            .select_from(HazardReport)
            .where(HazardReport.moderated_at.is_not(None))
        )
        or 0
    )
    moderated_near = int(
        db.scalar(
            select(func.count())
            .select_from(NearMissReport)
            .where(NearMissReport.moderated_at.is_not(None))
        )
        or 0
    )
    return {
        "generated_at": utcnow(),
        "data_source": "synthetic demo workspace seeded for ROADGUARD AI",
        **reports,
        "moderation": {
            "hazards_verified": verified_hazards,
            "near_misses_verified": verified_near,
            "hazards_moderated": moderated_hazards,
            "near_misses_moderated": moderated_near,
        },
    }


def _export_rows(db: Session, dataset: str) -> tuple[list[str], list[list[Any]], dict[str, Any]]:
    now = utcnow()
    if dataset == "hazards":
        rows = db.scalars(select(HazardReport).order_by(HazardReport.created_at.desc()).limit(2000)).all()
        header = ["public_id", "type", "severity", "status", "latitude", "longitude", "corroboration_count", "created_at"]
        data = [
            [r.public_id, r.type, r.severity, r.status, r.latitude, r.longitude, r.corroboration_count, r.created_at.isoformat()]
            for r in rows
        ]
        return header, data, {"dataset": "hazards", "count": len(data), "exported_at": now}
    if dataset == "near_misses":
        rows = db.scalars(select(NearMissReport).order_by(NearMissReport.created_at.desc()).limit(2000)).all()
        header = ["public_id", "context", "involved_party", "severity", "pattern", "status", "latitude", "longitude", "created_at"]
        data = [
            [
                r.public_id,
                r.context,
                r.involved_party,
                r.severity,
                r.pattern,
                r.status,
                r.latitude,
                r.longitude,
                r.created_at.isoformat(),
            ]
            for r in rows
        ]
        return header, data, {"dataset": "near_misses", "count": len(data), "exported_at": now}
    if dataset == "incidents":
        rows = db.scalars(select(AccidentIncident).order_by(AccidentIncident.created_at.desc()).limit(2000)).all()
        header = [
            "public_id",
            "status",
            "priority",
            "trigger",
            "suspicion_score",
            "false_alarm",
            "latitude",
            "longitude",
            "location_source",
            "created_at",
        ]
        data = [
            [
                r.public_id,
                r.status,
                r.priority,
                r.trigger,
                r.suspicion_score,
                r.false_alarm,
                r.latitude,
                r.longitude,
                r.location_source,
                r.created_at.isoformat(),
            ]
            for r in rows
        ]
        return header, data, {"dataset": "incidents", "count": len(data), "exported_at": now}
    if dataset == "risk":
        risk_service.ensure_risk_rows(db)
        segments = db.scalars(select(RoadSegment).order_by(RoadSegment.code)).all()
        header = ["code", "name", "road_type", "score", "level", "trend", "confidence", "computed_at"]
        data = []
        for seg in segments:
            row = seg.risk_score
            if row is None:
                continue
            data.append([seg.code, seg.name, seg.road_type, row.score, row.level, row.trend, row.confidence, row.computed_at.isoformat()])
        return header, data, {"dataset": "risk", "count": len(data), "exported_at": now}
    reports = _report_aggregates(db, 30)
    header = ["date", "hazards", "near_misses"]
    data = [[d["date"], d["hazards"], d["near_misses"]] for d in reports["daily"]]
    return header, data, {
        "dataset": "summary",
        "count": len(data),
        "exported_at": now,
        "reports": reports,
        "data_source": "synthetic demo workspace",
        "disclaimer": risk_service.risk_disclaimer(),
    }


@router.get("/export")
def export_analytics(
    db: DbSession,
    admin: AdminUser,
    dataset: Literal["summary", "hazards", "near_misses", "incidents", "risk"] = "summary",
    format: Literal["json", "csv"] = "json",
):
    header, data, meta = _export_rows(db, dataset)
    filename = f"roadguard-{dataset}-{utcnow().strftime('%Y%m%d-%H%M%S')}.{format}"
    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(header)
        writer.writerows(data)
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    payload = {**meta, "columns": header, "rows": data}
    if dataset == "summary":
        payload = jsonable_encoder(payload)
    return JSONResponse(
        content=jsonable_encoder(payload),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
