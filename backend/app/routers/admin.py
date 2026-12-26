from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from ..config import settings
from ..deps import AdminUser, DbSession
from ..ml import registry
from ..ml.train import train_all
from ..models import (
    AccidentIncident,
    AuditLog,
    HazardReport,
    IncidentAssignment,
    MonitoringSession,
    NearMissReport,
    Notification,
    Responder,
    RiskScore,
    RoadSegment,
    SensorEvent,
    User,
)
from ..schemas import (
    AdminUserListOut,
    AdminUserUpdateIn,
    AuditListOut,
    AuditLogOut,
    UserOut,
)
from ..services import risk_service
from ..services.audit import log_audit
from ..utils import utcnow

router = APIRouter(prefix="/admin", tags=["admin & operations"])


def _count(db: DbSession, model, *where) -> int:
    stmt = select(func.count()).select_from(model)
    for clause in where:
        stmt = stmt.where(clause)
    return int(db.scalar(stmt) or 0)


@router.get("/users", response_model=AdminUserListOut)
def list_users(
    db: DbSession,
    admin: AdminUser,
    search: str | None = Query(default=None, max_length=120),
    role: str | None = Query(default=None, pattern="^(user|admin)$"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> AdminUserListOut:
    stmt = select(User)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(User.email.ilike(pattern) | User.name.ilike(pattern))
    if role:
        stmt = stmt.where(User.role == role)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(stmt.order_by(User.id).limit(limit).offset(offset)).all()
    return AdminUserListOut(items=[UserOut.model_validate(u) for u in rows], total=total)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, payload: AdminUserUpdateIn, db: DbSession, admin: AdminUser) -> UserOut:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    new_role = payload.role if payload.role is not None else target.role
    new_active = payload.is_active if payload.is_active is not None else target.is_active
    removes_admin = target.role == "admin" and (new_role != "admin" or not new_active)
    if removes_admin:
        if target.id == admin.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot demote or deactivate your own admin account",
            )
        other_admins = _count(
            db,
            User,
            User.role == "admin",
            User.is_active.is_(True),
            User.id != target.id,
        )
        if other_admins == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove the last active admin account",
            )
    changes = []
    if target.role != new_role:
        changes.append(f"role {target.role}->{new_role}")
        target.role = new_role
    if target.is_active != new_active:
        changes.append(f"active {target.is_active}->{new_active}")
        target.is_active = new_active
    if changes:
        log_audit(
            db,
            action="admin.user_update",
            user=admin,
            entity_type="user",
            entity_id=str(target.id),
            detail="; ".join(changes),
        )
    db.commit()
    db.refresh(target)
    return UserOut.model_validate(target)


@router.get("/audit", response_model=AuditListOut)
def list_audit(
    db: DbSession,
    admin: AdminUser,
    action: str | None = Query(default=None, max_length=60),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> AuditListOut:
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            AuditLog.actor.ilike(pattern) | AuditLog.action.ilike(pattern) | AuditLog.detail.ilike(pattern)
        )
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)).all()
    return AuditListOut(items=[AuditLogOut.model_validate(r) for r in rows], total=total)


@router.get("/ml")
def get_ml(admin: AdminUser) -> dict:
    data = registry.load_registry()
    return {
        "artifacts_present": registry.models_available(),
        "registry": data,
        "methodology_doc": data.get("methodology_doc", "docs/AI_METHODOLOGY.md"),
        "notice": (
            "All models are trained and evaluated on synthetic demo data only. Metrics are synthetic hold-out "
            "metrics, not real-world validation."
        ),
    }


@router.post("/ml/retrain")
def retrain_ml(db: DbSession, admin: AdminUser) -> dict:
    summary = train_all()
    rows = risk_service.recompute_all(db)
    log_audit(
        db,
        action="admin.ml_retrain",
        user=admin,
        entity_type="ml_model",
        entity_id="all",
        detail=f"trained in {summary['seconds']}s; recomputed {len(rows)} segments",
    )
    db.commit()
    return {
        "retrain": summary,
        "recomputed_segments": len(rows),
        "registry": registry.load_registry(),
        "notice": "Models retrained on synthetic demo data and segment risk scores recomputed.",
    }


@router.get("/system")
def get_system(db: DbSession, admin: AdminUser) -> dict:
    bind = db.get_bind()
    return {
        "app": settings.app_name,
        "version": settings.version,
        "tagline": settings.tagline,
        "checked_at": utcnow(),
        "database": {"dialect": bind.dialect.name if bind is not None else "unknown"},
        "demo_mode": settings.demo,
        "simulation_notice": (
            "All dispatch, responders, notifications to emergency contacts and alerts are simulated. "
            "Call 112 in a real emergency in India."
        ),
        "models": {
            "available": registry.models_available(),
            "trained_at": registry.load_registry().get("dataset", {}).get("trained_at"),
        },
        "counts": {
            "users": _count(db, User),
            "active_users": _count(db, User, User.is_active.is_(True)),
            "admins": _count(db, User, User.role == "admin", User.is_active.is_(True)),
            "segments": _count(db, RoadSegment),
            "risk_scores": _count(db, RiskScore),
            "hazards": _count(db, HazardReport),
            "near_misses": _count(db, NearMissReport),
            "incidents": _count(db, AccidentIncident),
            "incident_assignments": _count(db, IncidentAssignment),
            "responders": _count(db, Responder),
            "sessions": _count(db, MonitoringSession),
            "sensor_events": _count(db, SensorEvent),
            "active_sessions": _count(db, MonitoringSession, MonitoringSession.status == "active"),
            "notifications": _count(db, Notification),
            "audit_logs": _count(db, AuditLog),
        },
    }
