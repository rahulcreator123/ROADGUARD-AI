from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session


def next_public_id(db: Session, model, column, prefix: str, width: int = 4) -> str:
    """Sequential human-readable public identifier, e.g. RG-INC-0007."""
    count = db.scalar(select(func.count()).select_from(model)) or 0
    candidate_n = count + 1
    while True:
        candidate = f"{prefix}{candidate_n:0{width}d}"
        exists = db.scalar(select(model.id).where(column == candidate).limit(1))
        if exists is None:
            return candidate
        candidate_n += 1
