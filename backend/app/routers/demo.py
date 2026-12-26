from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status

from ..config import settings
from ..deps import AdminUser, CurrentUser, DbSession
from ..ml import synthetic
from ..schemas import DemoRunOut, DemoScenarioInfo, MessageOut
from ..seed import get_demo_accounts
from ..services import demo_service
from ..services.audit import log_audit

router = APIRouter(prefix="/demo", tags=["guided demo"])


@router.get("/scenarios", response_model=list[DemoScenarioInfo])
def list_scenarios(user: CurrentUser) -> list[DemoScenarioInfo]:
    return demo_service.list_scenarios()


@router.get("/accounts")
def demo_accounts() -> dict:
    if not settings.demo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demo accounts are disabled")
    return {
        "accounts": get_demo_accounts(),
        "notice": (
            "Seeded demo accounts for local hackathon demonstration only. Never reuse these credentials "
            "or expose demo account listings in a production deployment."
        ),
    }


@router.get("/window-template/{kind}")
def window_template(
    kind: str,
    user: CurrentUser,
    seed: int = Query(default=42, ge=0, le=100000),
) -> dict:
    if kind not in synthetic.WINDOW_KINDS:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown window kind '{kind}'. Available: {', '.join(synthetic.WINDOW_KINDS)}",
        )
    window = synthetic.generate_window(kind, seed=seed)
    return {
        **window,
        "seed": seed,
        "note": f"Synthetic '{kind}' window template (seed {seed}) — simulated signal, not a real recording.",
        "disclaimer": "Synthetic window for demonstration only; not recorded from a real device or crash.",
    }


@router.post("/run/{scenario_id}", response_model=DemoRunOut)
def run_scenario(scenario_id: str, db: DbSession, user: CurrentUser) -> DemoRunOut:
    try:
        result = demo_service.run_scenario(db, user, scenario_id)
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    db.commit()
    return result


@router.post("/reset", response_model=MessageOut)
def reset_demo(db: DbSession, admin: AdminUser) -> MessageOut:
    actor_email = admin.email
    counts = demo_service.reset_demo(db)
    log_audit(
        db,
        action="demo.reset",
        actor=actor_email,
        entity_type="workspace",
        entity_id="demo",
        detail=f"Workspace reset and reseeded: {counts}",
    )
    db.commit()
    return MessageOut(
        detail="Demo workspace reset and reseeded with synthetic data. Re-run demo logins if your session looks stale.",
        ok=True,
        meta={"counts": counts},
    )
