"""Train and evaluate all ROADGUARD AI models on the synthetic demonstration pipeline.

Run from the backend directory:
    python -m app.ml.train

All datasets are generated synthetically with a fixed seed and are clearly labelled.
Metrics produced here are synthetic hold-out metrics, NOT real-world validation.
"""
from __future__ import annotations

import time
from typing import Any

from ..utils import utcnow
from . import motion_model, near_miss_model, risk_model, suspicion_model
from .registry import clear_caches, load_registry, registry_path, save_registry


def train_all(seed: int = 42) -> dict[str, Any]:
    started = time.time()
    results: dict[str, Any] = {}
    results["risk"] = risk_model.train(seed=seed)
    results["near_miss"] = near_miss_model.train(seed=seed)
    results["motion_anomaly"] = motion_model.train(seed=seed)
    results["suspicion"] = suspicion_model.train(seed=seed)
    clear_caches()

    registry = load_registry()
    registry["dataset"] = {
        "type": "synthetic_demo",
        "generator": "app/ml/synthetic.py + model-specific tabular generators (fixed seeds)",
        "disclaimer": (
            "All models are trained and evaluated on generated synthetic data for hackathon demonstration. "
            "They have NOT been validated on real crash, near-miss, road or smartphone-sensor datasets."
        ),
        "trained_at": utcnow().strftime("%Y-%m-%dT%H:%M:%S"),
        "training_seconds": round(time.time() - started, 2),
    }
    registry["methodology_doc"] = "docs/AI_METHODOLOGY.md"
    registry["disclaimer"] = (
        "Synthetic-only training and evaluation. Real-world performance is unknown until validated on ethically sourced, "
        "labelled field data."
    )
    save_registry(registry)

    return {
        "metrics": {
            "risk": results["risk"]["metrics"],
            "near_miss": results["near_miss"]["metrics"],
            "motion_anomaly": results["motion_anomaly"]["metrics"],
            "suspicion": results["suspicion"]["metrics"],
        },
        "seconds": round(time.time() - started, 2),
        "registry_path": str(registry_path()),
    }


if __name__ == "__main__":
    summary = train_all()
    import json

    print(json.dumps(summary, indent=2))
