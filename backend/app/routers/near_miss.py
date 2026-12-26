from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from ..deps import AdminUser, CurrentUser, DbSession
from ..ml import near_miss_model
from ..ml.near_miss_model import PATTERNS, PATTERN_LABELS
from ..models import NearMissReport, RoadSegment
from ..schemas import (
    NearMissCreateIn,
    NearMissCreateOut,
    NearMissListOut,
    NearMissOut,
    Severity,
    StatusUpdateIn,
)
from ..serializers import near_miss_out
from ..services.audit import log_audit
from ..services.ids import next_public_id
from ..services.risk_service import recompute_segment
from ..utils import utcnow
from ._common import resolve_segment_id

router = APIRouter(prefix="/near-miss", tags=["near-miss reports"])


def _classify_payload(payload: NearMissCreateIn) -> dict:
    return {
        "context": payload.context,
        "involved_party": payload.involved_party,
        "lighting": payload.lighting,
        "perceived_speed_kmh": payload.perceived_speed_kmh,
        "hour": payload.hour,
    }


@router.post("", response_model=NearMissCreateOut, status_code=status.HTTP_201_CREATED)
def create_near_miss(payload: NearMissCreateIn, db: DbSession, user: CurrentUser) -> NearMissCreateOut:
    if payload.client_event_id:
        existing = db.scalar(select(NearMissReport).where(NearMissReport.client_event_id == payload.client_event_id))
        if existing is not None:
            if existing.user_id != user.id:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="client_event_id already used")
            return NearMissCreateOut(
                item=near_miss_out(existing, user.id),
                duplicate=True,
                classifier={
                    "pattern": existing.pattern,
                    "pattern_label": PATTERN_LABELS.get(existing.pattern or "", existing.pattern),
                    "confidence": existing.pattern_confidence,
                    "probabilities": existing.probabilities,
                    "key_factors": existing.key_factors,
                    "model_version": "stored",
                    "mode": "stored",
                    "disclaimer": near_miss_model.DISCLAIMER,
                },
            )
    now = utcnow()
    segment_id = resolve_segment_id(db, payload.latitude, payload.longitude, payload.segment_id)
    segment = db.get(RoadSegment, segment_id) if segment_id is not None else None
    if segment is not None:
        segment_id = segment.id
    classification = near_miss_model.classify(_classify_payload(payload))
    nm = NearMissReport(
        public_id=next_public_id(db, NearMissReport, NearMissReport.public_id, "RG-NM-"),
        user_id=user.id,
        segment_id=segment_id,
        context=payload.context,
        involved_party=payload.involved_party,
        severity=payload.severity,
        perceived_speed_kmh=payload.perceived_speed_kmh,
        hour=payload.hour,
        lighting=payload.lighting,
        description=(payload.description or "").strip() or None,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_m=payload.accuracy_m,
        location_text=payload.location_text.strip(),
        pattern=classification["pattern"],
        pattern_confidence=classification["confidence"],
        probabilities=classification["probabilities"],
        key_factors=classification["key_factors"],
        status="reported",
        client_event_id=payload.client_event_id,
        source="user",
        created_at=now,
        updated_at=now,
    )
    db.add(nm)
    db.flush()
    if segment is not None:
        recompute_segment(db, segment, now)
    log_audit(
        db,
        action="near_miss.create",
        user=user,
        entity_type="near_miss",
        entity_id=nm.public_id,
        detail=f"context={nm.context}; party={nm.involved_party}; pattern={nm.pattern}; segment={segment_id}",
    )
    db.commit()
    return NearMissCreateOut(item=near_miss_out(nm, user.id), duplicate=False, classifier=classification)


@router.get("", response_model=NearMissListOut)
def list_near_misses(
    db: DbSession,
    user: CurrentUser,
    segment_id: int | None = None,
    context: str | None = None,
    pattern: str | None = None,
    severity: Severity | None = None,
    status_filter: str | None = Query(default=None, alias="status", pattern="^(reported|verified|rejected|resolved)$"),
    mine: bool = False,
    days: int = Query(default=120, ge=1, le=365),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> NearMissListOut:
    now = utcnow()
    if status_filter == "rejected" and user.role != "admin" and not mine:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only admins can list rejected reports")
    stmt = select(NearMissReport).where(NearMissReport.created_at >= now - timedelta(days=days))
    if segment_id is not None:
        stmt = stmt.where(NearMissReport.segment_id == segment_id)
    if context:
        stmt = stmt.where(NearMissReport.context == context)
    if pattern:
        stmt = stmt.where(NearMissReport.pattern == pattern)
    if severity:
        stmt = stmt.where(NearMissReport.severity == severity)
    if mine:
        stmt = stmt.where(NearMissReport.user_id == user.id)
    if status_filter:
        stmt = stmt.where(NearMissReport.status == status_filter)
    elif not mine and user.role != "admin":
        stmt = stmt.where(NearMissReport.status != "rejected")
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(stmt.order_by(NearMissReport.created_at.desc(), NearMissReport.id.desc()).limit(limit).offset(offset)).all()
    return NearMissListOut(items=[near_miss_out(n, user.id) for n in rows], total=total)


@router.get("/{public_id}", response_model=NearMissOut)
def get_near_miss(public_id: str, db: DbSession, user: CurrentUser) -> NearMissOut:
    nm = db.scalar(select(NearMissReport).where(NearMissReport.public_id == public_id))
    if nm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Near-miss report not found")
    if nm.status == "rejected" and user.role != "admin" and nm.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Near-miss report not found")
    return near_miss_out(nm, user.id)


@router.patch("/{public_id}/status", response_model=NearMissOut)
def moderate_near_miss(public_id: str, payload: StatusUpdateIn, db: DbSession, admin: AdminUser) -> NearMissOut:
    nm = db.scalar(select(NearMissReport).where(NearMissReport.public_id == public_id))
    if nm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Near-miss report not found")
    old_status = nm.status
    now = utcnow()
    nm.status = payload.status
    nm.moderated_by = admin.id
    nm.moderated_at = now
    nm.updated_at = now
    db.flush()
    if nm.segment_id is not None:
        segment = db.get(RoadSegment, nm.segment_id)
        if segment is not None:
            recompute_segment(db, segment, now)
    log_audit(
        db,
        action="near_miss.moderate",
        user=admin,
        entity_type="near_miss",
        entity_id=nm.public_id,
        detail=f"status {old_status} -> {payload.status}",
    )
    db.commit()
    return near_miss_out(nm, admin.id)
