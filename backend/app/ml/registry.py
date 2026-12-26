"""Artifact paths and model registry helpers."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import sklearn

from ..config import settings
from ..utils import utcnow

MODEL_DIR: Path = settings.model_dir
REGISTRY_FILE = "model_registry.json"


def ensure_model_dir() -> Path:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    return MODEL_DIR


def artifact_path(name: str) -> Path:
    return MODEL_DIR / f"{name}.joblib"


def registry_path() -> Path:
    return MODEL_DIR / REGISTRY_FILE


def save_bundle(name: str, bundle: dict[str, Any]) -> Path:
    ensure_model_dir()
    path = artifact_path(name)
    joblib.dump(bundle, path)
    return path


def load_bundle(name: str) -> dict[str, Any]:
    path = artifact_path(name)
    if not path.exists():
        raise FileNotFoundError(f"Model artifact '{name}' is missing. Run: python -m app.ml.train")
    return joblib.load(path)


def load_registry() -> dict[str, Any]:
    path = registry_path()
    if not path.exists():
        return {"generated_at": None, "models": {}, "dataset": {}, "available": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["available"] = True
        return data
    except (OSError, json.JSONDecodeError):
        return {"generated_at": None, "models": {}, "dataset": {}, "available": False}


def runtime_versions() -> dict[str, str]:
    return {
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "numpy": np.__version__,
        "scikit_learn": sklearn.__version__,
        "joblib": joblib.__version__,
    }


def save_registry(data: dict[str, Any]) -> None:
    ensure_model_dir()
    data = dict(data)
    data["generated_at"] = utcnow().strftime("%Y-%m-%dT%H:%M:%S")
    data["library_versions"] = runtime_versions()
    data["available"] = True
    registry_path().write_text(json.dumps(data, indent=2), encoding="utf-8")


def clear_caches() -> None:
    """Clear in-process model caches (after retraining)."""
    from . import motion_model, near_miss_model, risk_model, suspicion_model

    for module in (risk_model, near_miss_model, motion_model, suspicion_model):
        module.clear_cache()


def models_available() -> bool:
    return all(
        artifact_path(name).exists() for name in ("risk_model", "near_miss_model", "motion_anomaly", "suspicion_model")
    )


def ensure_models_trained() -> bool:
    """Train all models if artifacts are missing or incompatible with this runtime. Returns True if training ran."""
    registry = load_registry()
    if models_available() and registry.get("library_versions") == runtime_versions():
        return False
    from .train import train_all

    train_all()
    clear_caches()
    return True
