"""PREVENT services: segment context aggregation, risk recomputation, hotspots, forecasts."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ml import forecasting, hotspots as hotspot_ml
from ..ml.risk_model import DISCLAIMER as RISK_DISCLAIMER
from ..ml.risk_model import predict_risk, risk_level
from ..models import (
    AccidentIncident,
    HazardReport,
    NearMissReport,
    RiskScore,
    RiskSnapshot,
    RoadSegment,
    SensorEvent,
)
from ..utils import clamp, haversine_km, utcnow

ROAD_TYPE_EXPOSURE = {
    "highway": 1.0,
    "urban_arterial": 0.85,
    "junction": 0.82,
    "market_street": 0.78,
    "school_zone": 0.72,
    "rural": 0.62,
}

SURFACE_HAZARD_TYPES = ("pothole", "damaged_road", "waterlogging")
ACTIVE_HAZARD_STATUSES = ("reported", "verified")
NON_CANCELLED_INCIDENT_WEIGHTS = {
    "awaiting_confirmation": 1.0,
    "confirmed": 1.6,
    "escalated_simulated": 2.0,
    "resolved": 1.6,
}


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


def _point_to_segment_km(lat: float, lon: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    """Approximate distance from point to a short lat/lng segment using local projection."""
    lat0 = math.radians((a[0] + b[0]) / 2.0)
    kx = 111.320 * math.cos(lat0)
    ky = 110.574
    ax, ay = (a[1]) * kx, a[0] * ky
    bx, by = (b[1]) * kx, b[0] * ky
    px, py = lon * kx, lat * ky
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    if length_sq <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = clamp(((px - ax) * dx + (py - ay) * dy) / length_sq, 0.0, 1.0)
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy)


def distance_to_segment_km(segment: RoadSegment, lat: float, lon: float) -> float:
    coords = segment.geometry or []
    if len(coords) == 1:
        return haversine_km(lat, lon, coords[0][0], coords[0][1])
    if len(coords) >= 2:
        return min(
            _point_to_segment_km(lat, lon, (coords[i][0], coords[i][1]), (coords[i + 1][0], coords[i + 1][1]))
            for i in range(len(coords) - 1)
        )
    return haversine_km(lat, lon, segment.centroid_lat, segment.centroid_lon)


def assign_segment(db: Session, lat: float | None, lon: float | None, max_km: float = 0.4) -> tuple[RoadSegment | None, float | None]:
    if lat is None or lon is None:
        return None, None
    segments = db.scalars(select(RoadSegment)).all()
    best: RoadSegment | None = None
    best_dist = float("inf")
    for seg in segments:
        d = distance_to_segment_km(seg, lat, lon)
        if d < best_dist:
            best, best_dist = seg, d
    if best is not None and best_dist <= max_km:
        return best, round(best_dist, 3)
    return None, round(best_dist, 3) if best is not None else None


# ---------------------------------------------------------------------------
# Feature aggregation
# ---------------------------------------------------------------------------


def _decay(age_days: float, scale_days: float) -> float:
    return math.exp(-max(0.0, age_days) / scale_days)


def compute_features(
    segment: RoadSegment,
    hazards: list[HazardReport],
    near_misses: list[NearMissReport],
    incidents: list[AccidentIncident],
    speed_events: list[SensorEvent],
    now: datetime,
) -> tuple[dict[str, float], dict[str, Any]]:
    hazard_weight = 0.0
    surface_weight = 0.0
    visibility_weight = 0.0
    speeding_weight = 0.0
    surface_count = 0
    visibility_count = 0
    speed_report_count = 0
    active = 0
    recency = 0.0
    categories: set[str] = set()

    for h in hazards:
        age_d = max(0.0, (now - h.created_at).total_seconds() / 86400.0)
        sev = {"low": 0.5, "medium": 1.0, "high": 1.8}.get(h.severity, 1.0)
        corr = 1.0 + 0.2 * min(int(h.corroboration_count or 0), 3)
        w = sev * _decay(age_d, 21.0) * corr
        hazard_weight += w
        active += 1
        recency = max(recency, _decay(age_d, 7.0))
        categories.add("hazard")
        if h.type in SURFACE_HAZARD_TYPES:
            surface_weight += w
            surface_count += 1
            categories.add("surface")
        if h.type == "streetlight":
            visibility_weight += w
            visibility_count += 1
            categories.add("visibility")
        if h.type == "speed_risk":
            speeding_weight += w
            speed_report_count += 1
            categories.add("speed")

    near_miss_weight = 0.0
    for nm in near_misses:
        age_d = max(0.0, (now - nm.created_at).total_seconds() / 86400.0)
        sev = {"low": 0.6, "medium": 1.2, "high": 2.0}.get(nm.severity, 1.2)
        w = sev * _decay(age_d, 21.0)
        near_miss_weight += w
        active += 1
        recency = max(recency, _decay(age_d, 7.0))
        categories.add("near_miss")

    incident_weight = 0.0
    for inc in incidents:
        weight = NON_CANCELLED_INCIDENT_WEIGHTS.get(inc.status, 0.0)
        if weight <= 0:
            continue
        age_d = max(0.0, (now - inc.created_at).total_seconds() / 86400.0)
        incident_weight += weight * _decay(age_d, 45.0)
        active += 1
        recency = max(recency, _decay(age_d, 14.0))
        categories.add("incident")

    speed_event_weight = 0.0
    for ev in speed_events:
        age_d = max(0.0, (now - ev.created_at).total_seconds() / 86400.0)
        speed_event_weight += 0.6 * _decay(age_d, 14.0)
        active += 1
        recency = max(recency, _decay(age_d, 7.0))
        categories.add("speed")

    exposure = ROAD_TYPE_EXPOSURE.get(segment.road_type, 0.75)
    features: dict[str, float] = {
        "hazard_pressure": round(hazard_weight, 3),
        "near_miss_pressure": round(near_miss_weight, 3),
        "speed_pressure": round(speeding_weight * 1.2 + speed_event_weight, 3),
        "visibility_pressure": round(visibility_weight + 2.0 * (1.0 - segment.lighting_quality), 3),
        "surface_pressure": round(surface_weight + 2.0 * (1.0 - segment.surface_quality), 3),
        "incident_pressure": round(min(incident_weight, 8.0), 3),
        "speed_limit_norm": round(min(segment.speed_limit_kmh, 100) / 100.0, 3),
        "surface_quality": round(float(segment.surface_quality), 3),
        "lighting_quality": round(float(segment.lighting_quality), 3),
        "exposure": round(exposure, 3),
    }
    evidence: dict[str, Any] = {
        "active_signals": active,
        "categories_present": len(categories),
        "recency_index": round(recency, 3),
        "hazard_activity_count": len(hazards),
        "road_surface_count": surface_count,
        "visibility_count": visibility_count,
        "speed_risk_count": speed_report_count + len(speed_events),
        "near_miss_activity_count": len(near_misses),
        "incident_history_count": len(incidents),
        "speed_windows_over_limit": len(speed_events),
        "window_days": {"hazards": 30, "near_misses": 30, "incidents": 90, "speed_events": 30},
    }
    return features, evidence


def gather_context(db: Session, segment: RoadSegment, now: datetime):
    hazards = list(
        db.scalars(
            select(HazardReport).where(
                HazardReport.segment_id == segment.id,
                HazardReport.status.in_(ACTIVE_HAZARD_STATUSES),
                HazardReport.created_at >= now - timedelta(days=30),
            )
        ).all()
    )
    near_misses = list(
        db.scalars(
            select(NearMissReport).where(
                NearMissReport.segment_id == segment.id,
                NearMissReport.status != "rejected",
                NearMissReport.created_at >= now - timedelta(days=30),
            )
        ).all()
    )
    incidents = list(
        db.scalars(
            select(AccidentIncident).where(
                AccidentIncident.segment_id == segment.id,
                AccidentIncident.status != "cancelled_false_alarm",
                AccidentIncident.created_at >= now - timedelta(days=90),
            )
        ).all()
    )
    speed_events = list(
        db.scalars(
            select(SensorEvent).where(
                SensorEvent.segment_id == segment.id,
                SensorEvent.created_at >= now - timedelta(days=30),
                SensorEvent.speed_kmh.is_not(None),
                SensorEvent.speed_kmh > segment.speed_limit_kmh + 10,
            )
        ).all()
    )
    return hazards, near_misses, incidents, speed_events


# ---------------------------------------------------------------------------
# Recompute / snapshots
# ---------------------------------------------------------------------------


def _upsert_snapshot(db: Session, segment_id: int, day: date, score: float) -> RiskSnapshot:
    snap = db.scalar(
        select(RiskSnapshot).where(RiskSnapshot.segment_id == segment_id, RiskSnapshot.snapshot_date == day)
    )
    level = risk_level(score)
    if snap is None:
        snap = RiskSnapshot(segment_id=segment_id, snapshot_date=day, score=score, level=level)
        db.add(snap)
    else:
        snap.score = score
        snap.level = level
    return snap


def recompute_segment(db: Session, segment: RoadSegment, now: datetime | None = None) -> RiskScore:
    now = now or utcnow()
    hazards, near_misses, incidents, speed_events = gather_context(db, segment, now)
    features, evidence = compute_features(segment, hazards, near_misses, incidents, speed_events, now)
    result = predict_risk(features, evidence)

    row = db.scalar(select(RiskScore).where(RiskScore.segment_id == segment.id))
    previous = row.score if row is not None else None
    trend = "stable"
    if previous is not None:
        delta = result["score"] - previous
        if delta > 1.5:
            trend = "rising"
        elif delta < -1.5:
            trend = "falling"

    if row is None:
        row = RiskScore(
            segment_id=segment.id,
            score=result["score"],
            level=result["level"],
            confidence=result["confidence"],
            heuristic_score=result["heuristic_score"],
            ml_prior=result["ml_prior"],
            previous_score=None,
            trend="stable",
            factors=result["factors"],
            ml_details=result["ml_details"],
            evidence=evidence,
            summary=result["summary"],
            methodology=result["methodology"],
            model_version=result["model_version"],
            computed_at=now,
        )
        db.add(row)
    else:
        row.previous_score = previous
        row.score = result["score"]
        row.level = result["level"]
        row.confidence = result["confidence"]
        row.heuristic_score = result["heuristic_score"]
        row.ml_prior = result["ml_prior"]
        row.trend = trend
        row.factors = result["factors"]
        row.ml_details = result["ml_details"]
        row.evidence = evidence
        row.summary = result["summary"]
        row.methodology = result["methodology"]
        row.model_version = result["model_version"]
        row.computed_at = now
    _upsert_snapshot(db, segment.id, now.date(), result["score"])
    db.flush()
    return row


def recompute_all(db: Session, now: datetime | None = None) -> dict[int, RiskScore]:
    now = now or utcnow()
    segments = db.scalars(select(RoadSegment).order_by(RoadSegment.id)).all()
    out: dict[int, RiskScore] = {}
    for seg in segments:
        out[seg.id] = recompute_segment(db, seg, now)
    db.flush()
    return out


def ensure_risk_rows(db: Session) -> None:
    segments = db.scalars(select(RoadSegment)).all()
    if any(db.scalar(select(RiskScore.id).where(RiskScore.segment_id == s.id).limit(1)) is None for s in segments):
        recompute_all(db)
        db.commit()


def risk_summary(rows: list[RiskScore]) -> dict[str, Any]:
    scores = [r.score for r in rows]
    if not scores:
        return {"average_score": 0.0, "highest_score": 0.0, "by_level": {"low": 0, "moderate": 0, "high": 0, "critical": 0}, "rising_segments": 0, "segment_count": 0, "confidence_average": 0.0}
    by_level = {"low": 0, "moderate": 0, "high": 0, "critical": 0}
    for r in rows:
        by_level[r.level] = by_level.get(r.level, 0) + 1
    avg = sum(scores) / len(scores)
    return {
        "average_score": round(avg, 1),
        "average_level": risk_level(avg),
        "highest_score": round(max(scores), 1),
        "by_level": by_level,
        "rising_segments": sum(1 for r in rows if r.trend == "rising"),
        "falling_segments": sum(1 for r in rows if r.trend == "falling"),
        "segment_count": len(rows),
        "confidence_average": round(sum(r.confidence for r in rows) / len(rows), 2),
    }


# ---------------------------------------------------------------------------
# Hotspots
# ---------------------------------------------------------------------------


def get_hotspots(db: Session, *, days: int = 45, eps_km: float = 0.25, min_samples: int = 2) -> dict[str, Any]:
    since = utcnow() - timedelta(days=days)
    hazards = db.scalars(
        select(HazardReport).where(
            HazardReport.created_at >= since,
            HazardReport.status.in_(ACTIVE_HAZARD_STATUSES),
            HazardReport.latitude.is_not(None),
            HazardReport.longitude.is_not(None),
        )
    ).all()
    near_misses = db.scalars(
        select(NearMissReport).where(
            NearMissReport.created_at >= since,
            NearMissReport.status != "rejected",
            NearMissReport.latitude.is_not(None),
            NearMissReport.longitude.is_not(None),
        )
    ).all()
    points: list[dict[str, Any]] = []
    for h in hazards:
        base_w = hotspot_ml.SEVERITY_WEIGHTS.get(h.severity, 1.2)
        points.append(
            {
                "lat": float(h.latitude),
                "lon": float(h.longitude),
                "type": h.type,
                "kind": "hazard",
                "severity": h.severity,
                "weight": base_w * (1.25 if h.status == "verified" else 1.0),
                "verified": h.status == "verified",
                "created_at": h.created_at,
            }
        )
    for nm in near_misses:
        base_w = hotspot_ml.SEVERITY_WEIGHTS.get(nm.severity, 1.2)
        points.append(
            {
                "lat": float(nm.latitude),
                "lon": float(nm.longitude),
                "type": nm.context,
                "kind": "near_miss",
                "severity": nm.severity,
                "weight": base_w * (1.25 if nm.status == "verified" else 1.0),
                "verified": nm.status == "verified",
                "created_at": nm.created_at,
            }
        )
    clusters = hotspot_ml.cluster_points(points, eps_km=eps_km, min_samples=min_samples)
    return {
        "items": clusters,
        "generated_at": utcnow(),
        "params": {"days": days, "eps_km": eps_km, "min_samples": min_samples, "algorithm": "DBSCAN (haversine)"},
        "disclaimer": hotspot_ml.HOTSPOT_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Forecasts & trends
# ---------------------------------------------------------------------------


def get_forecast(db: Session, *, segment_id: int | None = None, horizon_days: int = 7) -> dict[str, Any]:
    ensure_risk_rows(db)
    today = utcnow().date()
    if segment_id is not None:
        segment = db.get(RoadSegment, segment_id)
        if segment is None:
            raise LookupError("Segment not found")
        snaps = db.scalars(
            select(RiskSnapshot)
            .where(RiskSnapshot.segment_id == segment_id, RiskSnapshot.snapshot_date <= today)
            .order_by(RiskSnapshot.snapshot_date.desc())
            .limit(21)
        ).all()
        snaps = list(reversed(snaps))
        risk = db.scalar(select(RiskScore).where(RiskScore.segment_id == segment_id))
        current_score = risk.score if risk else (snaps[-1].score if snaps else 0.0)
        scope = "segment"
        code, name = segment.code, segment.name
    else:
        rows = db.execute(
            select(RiskSnapshot.snapshot_date, func.avg(RiskSnapshot.score))
            .where(RiskSnapshot.snapshot_date <= today, RiskSnapshot.snapshot_date >= today - timedelta(days=34))
            .group_by(RiskSnapshot.snapshot_date)
            .order_by(RiskSnapshot.snapshot_date.desc())
            .limit(21)
        ).all()
        rows = list(reversed(rows))
        snaps = [RiskSnapshot(snapshot_date=r[0], score=float(r[1]), level=risk_level(float(r[1]))) for r in rows]
        current_score = snaps[-1].score if snaps else 0.0
        scope = "citywide_average"
        code, name = None, None

    dates = [s.snapshot_date for s in snaps]
    scores = [float(s.score) for s in snaps]
    result = forecasting.forecast_series(dates, scores, horizon_days=horizon_days)
    slope = result["trend_per_day"]
    direction = "rising" if slope > 0.1 else "falling" if slope < -0.1 else "stable"
    return {
        "scope": scope,
        "segment_id": segment_id,
        "code": code,
        "name": name,
        "generated_at": utcnow(),
        "current_score": round(float(current_score), 1),
        "current_level": risk_level(float(current_score)),
        "horizon_days": max(1, min(int(horizon_days), 14)),
        "trend_per_day": result["trend_per_day"],
        "trend_direction": direction,
        "history": result["history"],
        "forecast": result["forecast"],
        "method": result["method"],
        "confidence": result["confidence"],
        "r2": result["r2"],
        "residual_std": result["residual_std"],
        "disclaimer": forecasting.FORECAST_DISCLAIMER,
    }


def risk_disclaimer() -> str:
    return RISK_DISCLAIMER
