from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models import RoadSegment
from ..services.risk_service import assign_segment


def resolve_segment_id(
    db: Session,
    latitude: float | None,
    longitude: float | None,
    segment_id: int | None,
    *,
    max_km: float = 0.4,
) -> int | None:
    """Attach to the nearest segment when GPS is supplied, otherwise fall back to an explicit segment."""
    if latitude is not None and longitude is not None:
        segment, _ = assign_segment(db, latitude, longitude, max_km=max_km)
        if segment is not None:
            return segment.id
    if segment_id is not None:
        segment = db.get(RoadSegment, segment_id)
        if segment is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Road segment not found")
        return segment.id
    return None
