from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from ..deps import AdminUser, CurrentUser, DbSession
from ..models import HazardReport, RoadSegment
from ..schemas import (
    HazardCreateIn,
    HazardCreateOut,
    HazardListOut,
    HazardOut,
    Severity,
    StatusUpdateIn,
)
from ..serializers import hazard_out, risk_detail_out
from ..services.audit import log_audit
from ..services.ids import next_public_id
from ..services.risk_service import recompute_segment
from ..utils import haversine_km, utcnow
from ._common import resolve_segment_id

router = APIRouter(prefix="/reports", tags=["hazard reports"])

ACTIVE_STATUSES = ("reported", "verified")


def _segment_risk_payload(db: DbSession, segment_id: int | None):
    if segment_id is None:
        return None
    segment = db.get(RoadSegment, segment_id)
    if segment is None:
        return None
    row = segment.risk_score
    if row is None:
        row = recompute_segment(db, segment)
    return risk_detail_out(row)


def _corroboration(db: DbSession, hazard_type: str, latitude: float | None, longitude: float | None, now) -> int:
    if latitude is None or longitude is None:
        return 0
    since = now - timedelta(days=30)
    others = db.scalars(
        select(HazardReport).where(
            HazardReport.type == hazard_type,
            HazardReport.status.in_(ACTIVE_STATUSES),
            HazardReport.created_at >= since,
            HazardReport.latitude.is_not(None),
            HazardReport.longitude.is_not(None),
        )
    ).all()
    return sum(1 for o in others if haversine_km(latitude, longitude, float(o.latitude), float(o.longitude)) <= 0.1)


@router.post("", response_model=HazardCreateOut, status_code=status.HTTP_201_CREATED)
def create_hazard(payload: HazardCreateIn, db: DbSession, user: CurrentUser) -> HazardCreateOut:
    if payload.client_event_id:
        existing = db.scalar(select(HazardReport).where(HazardReport.client_event_id == payload.client_event_id))
        if existing is not None:
            if existing.user_id != user.id:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="client_event_id already used")
            return HazardCreateOut(
                item=hazard_out(existing, user.id),
                duplicate=True,
                risk_delta=None,
                segment_risk=_segment_risk_payload(db, existing.segment_id),
            )
    if payload.latitude is None and payload.segment_id is None:
        raise HTTPException(
            status_code=422,
            detail="Provide latitude/longitude or a segment_id for the hazard location",
        )
    now = utcnow()
    segment_id = resolve_segment_id(db, payload.latitude, payload.longitude, payload.segment_id)
    segment = db.get(RoadSegment, segment_id) if segment_id is not None else None
    previous_score = segment.risk_score.score if segment is not None and segment.risk_score is not None else None
    corroboration = _corroboration(db, payload.type, payload.latitude, payload.longitude, now)
    hazard = HazardReport(
        public_id=next_public_id(db, HazardReport, HazardReport.public_id, "RG-HZ-"),
        user_id=user.id,
        segment_id=segment_id,
        type=payload.type,
        severity=payload.severity,
        description=(payload.description or "").strip() or None,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_m=payload.accuracy_m,
        location_text=payload.location_text.strip(),
        status="reported",
        corroboration_count=corroboration,
        client_event_id=payload.client_event_id,
        source="user",
        created_at=now,
        updated_at=now,
    )
    db.add(hazard)
    db.flush()
    risk_delta: float | None = None
    if segment is not None:
        row = recompute_segment(db, segment, now)
        if previous_score is not None:
            risk_delta = round(row.score - previous_score, 1)
    log_audit(
        db,
        action="hazard.create",
        user=user,
        entity_type="hazard",
        entity_id=hazard.public_id,
        detail=f"type={hazard.type}; severity={hazard.severity}; segment={segment_id}; corroboration={corroboration}",
    )
    db.commit()
    return HazardCreateOut(
        item=hazard_out(hazard, user.id),
        duplicate=False,
        risk_delta=risk_delta,
        segment_risk=_segment_risk_payload(db, hazard.segment_id),
    )


@router.get("", response_model=HazardListOut)
def list_hazards(
    db: DbSession,
    user: CurrentUser,
    segment_id: int | None = None,
    type: str | None = None,
    severity: Severity | None = None,
    status_filter: str | None = Query(default=None, alias="status", pattern="^(reported|verified|rejected|resolved)$"),
    mine: bool = False,
    days: int = Query(default=120, ge=1, le=365),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> HazardListOut:
    now = utcnow()
    if status_filter == "rejected" and user.role != "admin" and not mine:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only admins can list rejected reports")
    stmt = select(HazardReport).where(HazardReport.created_at >= now - timedelta(days=days))
    if segment_id is not None:
        stmt = stmt.where(HazardReport.segment_id == segment_id)
    if type:
        stmt = stmt.where(HazardReport.type == type)
    if severity:
        stmt = stmt.where(HazardReport.severity == severity)
    if mine:
        stmt = stmt.where(HazardReport.user_id == user.id)
    if status_filter:
        stmt = stmt.where(HazardReport.status == status_filter)
    elif not mine and user.role != "admin":
        stmt = stmt.where(HazardReport.status != "rejected")
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(stmt.order_by(HazardReport.created_at.desc(), HazardReport.id.desc()).limit(limit).offset(offset)).all()
    return HazardListOut(items=[hazard_out(h, user.id) for h in rows], total=total)


@router.get("/{public_id}", response_model=HazardOut)
def get_hazard(public_id: str, db: DbSession, user: CurrentUser) -> HazardOut:
    hazard = db.scalar(select(HazardReport).where(HazardReport.public_id == public_id))
    if hazard is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hazard report not found")
    if hazard.status == "rejected" and user.role != "admin" and hazard.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hazard report not found")
    return hazard_out(hazard, user.id)


@router.patch("/{public_id}/status", response_model=HazardOut)
def moderate_hazard(public_id: str, payload: StatusUpdateIn, db: DbSession, admin: AdminUser) -> HazardOut:
    hazard = db.scalar(select(HazardReport).where(HazardReport.public_id == public_id))
    if hazard is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hazard report not found")
    old_status = hazard.status
    now = utcnow()
    hazard.status = payload.status
    hazard.moderated_by = admin.id
    hazard.moderated_at = now
    hazard.updated_at = now
    db.flush()
    if hazard.segment_id is not None:
        segment = db.get(RoadSegment, hazard.segment_id)
        if segment is not None:
            recompute_segment(db, segment, now)
    log_audit(
        db,
        action="hazard.moderate",
        user=admin,
        entity_type="hazard",
        entity_id=hazard.public_id,
        detail=f"status {old_status} -> {payload.status}",
    )
    db.commit()
    return hazard_out(hazard, admin.id)
