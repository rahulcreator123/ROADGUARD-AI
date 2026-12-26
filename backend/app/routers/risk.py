from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from ..deps import AdminUser, DbSession, CurrentUser
from ..ml import risk_model
from ..ml.risk_model import DISCLAIMER as RISK_DISCLAIMER, METHODOLOGY
from ..models import RoadSegment
from ..schemas import HotspotListOut, SegmentListOut, SegmentRiskOut
from ..schemas import ForecastOut
from ..serializers import segment_out
from ..services import risk_service
from ..services.audit import log_audit
from ..utils import utcnow

router = APIRouter(prefix="/risk", tags=["risk intelligence"])


def _segment_list(db: DbSession) -> SegmentListOut:
    risk_service.ensure_risk_rows(db)
    segments = db.scalars(select(RoadSegment)).all()
    for seg in segments:
        if seg.risk_score is None:
            risk_service.recompute_segment(db, seg)
    segments.sort(key=lambda s: (-(s.risk_score.score if s.risk_score else 0.0), s.code))
    rows = [seg.risk_score for seg in segments if seg.risk_score is not None]
    return SegmentListOut(
        items=[segment_out(seg) for seg in segments],
        summary=risk_service.risk_summary(rows),
        generated_at=utcnow(),
        methodology=METHODOLOGY,
        disclaimer=RISK_DISCLAIMER,
    )


@router.get("/segments", response_model=SegmentListOut)
def list_segments(db: DbSession, user: CurrentUser) -> SegmentListOut:
    return _segment_list(db)


@router.get("/segments/{segment_id}", response_model=SegmentRiskOut)
def get_segment(segment_id: int, db: DbSession, user: CurrentUser) -> SegmentRiskOut:
    risk_service.ensure_risk_rows(db)
    segment = db.get(RoadSegment, segment_id)
    if segment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Road segment not found")
    if segment.risk_score is None:
        risk_service.recompute_segment(db, segment)
        db.commit()
    return segment_out(segment)


@router.post("/recompute", response_model=SegmentListOut)
def recompute_risk(db: DbSession, admin: AdminUser) -> SegmentListOut:
    rows = risk_service.recompute_all(db)
    log_audit(
        db,
        action="risk.recompute",
        user=admin,
        entity_type="risk_score",
        entity_id="all",
        detail=f"recomputed {len(rows)} segments",
    )
    db.commit()
    return _segment_list(db)


@router.get("/hotspots", response_model=HotspotListOut)
def list_hotspots(
    db: DbSession,
    user: CurrentUser,
    days: int = Query(default=45, ge=1, le=180),
    eps_km: float = Query(default=0.25, ge=0.05, le=2.0),
    min_samples: int = Query(default=2, ge=2, le=20),
) -> HotspotListOut:
    return HotspotListOut(**risk_service.get_hotspots(db, days=days, eps_km=eps_km, min_samples=min_samples))


@router.get("/forecast", response_model=ForecastOut)
def get_forecast(
    db: DbSession,
    user: CurrentUser,
    segment_id: int | None = None,
    horizon_days: int = Query(default=7, ge=1, le=14),
) -> ForecastOut:
    try:
        result = risk_service.get_forecast(db, segment_id=segment_id, horizon_days=horizon_days)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return ForecastOut(**result)


@router.get("/methodology")
def get_methodology() -> dict:
    return {
        "methodology": risk_model.METHODOLOGY,
        "disclaimer": RISK_DISCLAIMER,
        "levels": {
            "low": "score < 25",
            "moderate": "25 <= score < 50",
            "high": "50 <= score < 75",
            "critical": "score >= 75",
        },
        "features": [
            {
                "key": key,
                "label": spec["label"],
                "weight": spec["weight"],
                "k": spec.get("k"),
                "explanation": spec["explanation"],
            }
            for key, spec in risk_model.HEURISTIC_SPECS.items()
        ],
        "blend": "80% explainable heuristic index + 20% synthetic-trained logistic pattern prior",
    }
