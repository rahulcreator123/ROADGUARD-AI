"""Runtime configuration for ROADGUARD AI backend.

All values can be overridden with environment variables. No paid services or
external API keys are required; the app runs fully local/offline.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = Path(os.getenv("ROADGUARD_DATA_DIR", str(BACKEND_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_or_create_secret() -> str:
    """Use ROADGUARD_SECRET_KEY if set, otherwise a persisted local random key."""
    env_key = os.getenv("ROADGUARD_SECRET_KEY")
    if env_key:
        return env_key
    key_file = DATA_DIR / ".secret_key"
    if key_file.exists():
        value = key_file.read_text(encoding="utf-8").strip()
        if value:
            return value
    value = secrets.token_urlsafe(48)
    key_file.write_text(value, encoding="utf-8")
    return value


def _db_url() -> str:
    env_url = os.getenv("ROADGUARD_DB_URL")
    if env_url:
        return env_url
    db_path = DATA_DIR / "roadguard.db"
    return f"sqlite:///{db_path.as_posix()}"


class Settings:
    app_name: str = "ROADGUARD AI"
    tagline: str = "Prevent. Protect. Rescue."
    version: str = "1.0.0"
    api_prefix: str = "/api"
    db_url: str = _db_url()
    secret_key: str = _load_or_create_secret()
    token_ttl_minutes: int = int(os.getenv("ROADGUARD_TOKEN_TTL_MINUTES", "720"))
    password_iterations: int = 210_000
    model_dir: Path = Path(os.getenv("ROADGUARD_MODEL_DIR", str(BACKEND_DIR / "app" / "ml" / "artifacts")))
    frontend_dist: Path = Path(os.getenv("ROADGUARD_FRONTEND_DIST", str(PROJECT_ROOT / "frontend" / "dist")))
    cors_origins: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "ROADGUARD_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000",
        ).split(",")
        if origin.strip()
    ]
    confirmation_timeout_s: int = int(os.getenv("ROADGUARD_CONFIRMATION_TIMEOUT_S", "60"))
    false_alarm_suppression_s: int = int(os.getenv("ROADGUARD_FALSE_ALARM_SUPPRESSION_S", "120"))
    auto_incident_threshold: float = float(os.getenv("ROADGUARD_AUTO_INCIDENT_THRESHOLD", "0.58"))
    needs_confirmation_threshold: float = float(os.getenv("ROADGUARD_NEEDS_CONFIRMATION_THRESHOLD", "0.15"))
    demo: bool = True


settings = Settings()
