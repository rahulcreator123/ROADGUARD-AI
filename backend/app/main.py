from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .config import settings
from .database import SessionLocal
from .ml import registry
from .routers import (
    admin,
    analytics,
    auth,
    demo,
    incidents,
    near_miss,
    notifications,
    reports,
    risk,
    sensors,
    users,
)
from .services.incident_service import IncidentStateError
from .services.sensor_service import SensorServiceError
from .utils import iso, utcnow


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .seed import initialize_database

    initialize_database()
    yield


app = FastAPI(
    title="ROADGUARD AI API",
    description=(
        "PREVENT. PROTECT. RESCUE. Camera-independent road safety platform: explainable road-segment risk, "
        "hazard and near-miss reporting, smartphone sensor-fusion incident suspicion and a simulated emergency "
        "dispatch workflow. All emergency dispatch is simulated; call 112 in a real emergency."
    ),
    version=settings.version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(IncidentStateError)
async def _incident_state_handler(request: Request, exc: IncidentStateError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(SensorServiceError)
async def _sensor_error_handler(request: Request, exc: SensorServiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(LookupError)
async def _lookup_handler(request: Request, exc: LookupError) -> JSONResponse:
    if isinstance(exc, (KeyError, IndexError)):
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})
    return JSONResponse(status_code=404, content={"detail": str(exc) or "Resource not found"})


PREFIX = settings.api_prefix

for module in (
    auth,
    users,
    reports,
    near_miss,
    sensors,
    risk,
    incidents,
    notifications,
    analytics,
    admin,
    demo,
):
    app.include_router(module.router, prefix=PREFIX)


@app.get(f"{PREFIX}/health", tags=["system"])
def health() -> dict:
    db_ok = False
    try:
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
            db_ok = True
        finally:
            db.close()
    except Exception:  # pragma: no cover - defensive health probe
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "tagline": settings.tagline,
        "version": settings.version,
        "time": iso(utcnow()),
        "database": "ok" if db_ok else "unavailable",
        "models_available": registry.models_available(),
        "demo_mode": settings.demo,
        "simulation_notice": (
            "Emergency dispatch, responders and contact notifications are simulated. Call 112 in a real emergency."
        ),
    }


DIST: Path = settings.frontend_dist


def _spa_response(full_path: str) -> FileResponse | JSONResponse:
    if full_path.startswith("api") or full_path.startswith("docs") or full_path.startswith("openapi.json"):
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    if not DIST.is_dir():
        return JSONResponse(
            status_code=200,
            content={
                "app": settings.app_name,
                "message": "Backend is running, but the frontend build was not found.",
                "expected_frontend_dist": str(DIST),
                "next_step": "Build the frontend (npm install && npm run build in frontend/) or run the dev server on port 5173.",
                "docs": "/docs",
            },
        )
    if full_path:
        try:
            candidate = (DIST / full_path).resolve()
            dist_root = DIST.resolve()
            if candidate.is_file() and candidate.is_relative_to(dist_root):
                return FileResponse(candidate)
        except (OSError, ValueError):
            pass
    index = DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return JSONResponse(status_code=404, content={"detail": "Frontend build is missing index.html"})


if DIST.is_dir() and (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(DIST / "assets")), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str):
    return _spa_response(full_path)
