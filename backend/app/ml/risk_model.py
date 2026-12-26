"""PREVENT: explainable hybrid road-risk model.

Two transparent parts are combined:
1. A deterministic additive heuristic index with seven weighted factors.
2. A logistic-regression "pattern prior" trained on a clearly-labelled synthetic
   demonstration dataset. Its per-feature logit contributions are exposed.

The output is a composite 0-100 risk index, NOT a crash probability.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, log_loss, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ..utils import clamp, utcnow
from .registry import load_bundle, save_bundle, save_registry

MODEL_NAME = "risk_model"
MODEL_VERSION = "risk-logreg-v1.0"
METHODOLOGY = "hybrid-explainable-v1"

RISK_FEATURES = [
    "hazard_pressure",
    "near_miss_pressure",
    "speed_pressure",
    "visibility_pressure",
    "surface_pressure",
    "incident_pressure",
    "speed_limit_norm",
    "surface_quality",
    "lighting_quality",
    "exposure",
]

FEATURE_LABELS = {
    "hazard_pressure": "Hazard report pressure",
    "near_miss_pressure": "Near-miss pressure",
    "speed_pressure": "Speed-risk pressure",
    "visibility_pressure": "Visibility pressure",
    "surface_pressure": "Surface damage pressure",
    "incident_pressure": "Incident history pressure",
    "speed_limit_norm": "Speed limit (normalised)",
    "surface_quality": "Surface quality",
    "lighting_quality": "Lighting quality",
    "exposure": "Traffic exposure proxy",
}

HEURISTIC_SPECS: dict[str, dict[str, Any]] = {
    "road_surface": {
        "label": "Road surface condition",
        "feature": "surface_pressure",
        "k": 5.0,
        "weight": 0.16,
        "explanation": "Saturating score from pothole / damaged-road / waterlogging reports and static surface quality.",
    },
    "visibility": {
        "label": "Visibility & lighting",
        "feature": "visibility_pressure",
        "k": 3.5,
        "weight": 0.13,
        "explanation": "Streetlight / poor-visibility reports combined with static lighting quality.",
    },
    "hazard_activity": {
        "label": "Hazard activity",
        "feature": "hazard_pressure",
        "k": 6.0,
        "weight": 0.17,
        "explanation": "Recency-weighted community hazard reports (severity and corroboration adjusted).",
    },
    "near_miss_activity": {
        "label": "Near-miss activity",
        "feature": "near_miss_pressure",
        "k": 5.5,
        "weight": 0.18,
        "explanation": "Recency-weighted near-miss reports at this segment.",
    },
    "speed_risk": {
        "label": "Speed risk",
        "feature": "speed_pressure",
        "k": 4.5,
        "weight": 0.14,
        "explanation": "Speeding concerns plus sensor windows above the segment speed limit.",
    },
    "incident_history": {
        "label": "Incident history",
        "feature": "incident_pressure",
        "k": 4.0,
        "weight": 0.14,
        "explanation": "Suspected, confirmed and escalated incidents on this segment (false alarms excluded).",
    },
    "exposure": {
        "label": "Exposure & speed limit",
        "feature": "__exposure_composite__",
        "k": None,
        "weight": 0.08,
        "explanation": "Static exposure proxy for road type blended with the posted speed limit.",
    },
}

DISCLAIMER = (
    "Composite risk index (0-100) from explainable heuristics and a synthetic-trained pattern prior. "
    "It is not a validated crash probability and must not be used for enforcement or life-safety decisions."
)

_cache: dict[str, Any] = {"bundle": None, "stamp": None}


class RiskModelMissingError(RuntimeError):
    pass


def clear_cache() -> None:
    _cache["bundle"] = None
    _cache["stamp"] = None


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def risk_level(score: float) -> str:
    if score < 25:
        return "low"
    if score < 50:
        return "moderate"
    if score < 75:
        return "high"
    return "critical"


def _load() -> dict[str, Any]:
    from .registry import artifact_path

    path = artifact_path(MODEL_NAME)
    if not path.exists():
        raise RiskModelMissingError("Risk model is not trained. Run: python -m app.ml.train")
    stamp = path.stat().st_mtime
    if _cache["bundle"] is None or _cache["stamp"] != stamp:
        _cache["bundle"] = load_bundle(MODEL_NAME)
        _cache["stamp"] = stamp
    return _cache["bundle"]


# ---------------------------------------------------------------------------
# Synthetic dataset
# ---------------------------------------------------------------------------


def generate_synthetic_risk_dataset(n: int = 6000, seed: int = 42) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate a clearly synthetic tabular dataset. Returns X, y, latent_p."""
    rng = np.random.default_rng(seed)
    surface_quality = np.clip(rng.beta(2.2, 2.0, n), 0.15, 0.98)
    lighting_quality = np.clip(rng.beta(2.0, 2.0, n), 0.10, 0.98)
    speed_limit_norm = np.clip(rng.choice([0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0], n, p=[0.12, 0.2, 0.22, 0.18, 0.13, 0.1, 0.05]), 0.3, 1.0)
    exposure = np.clip(rng.beta(3.0, 2.2, n) * 0.7 + 0.35, 0.35, 1.0)

    hazard_pressure = np.clip(rng.gamma(1.2, 1.4, n) * (0.5 + 1.2 * exposure), 0, 12)
    near_miss_pressure = np.clip(rng.gamma(1.0, 1.1, n) * (0.5 + 1.1 * exposure), 0, 12)
    speed_pressure = np.clip(rng.gamma(1.1, 1.4, n) + 3.0 * (speed_limit_norm > 0.65), 0, 12)
    visibility_pressure = np.clip(3.0 * (1 - lighting_quality) + rng.gamma(1.0, 0.9, n), 0, 10)
    surface_pressure = np.clip(2.5 * (1 - surface_quality) + rng.gamma(1.1, 0.9, n), 0, 10)
    incident_pressure = np.clip(rng.gamma(0.8, 0.7, n), 0, 8)

    X = np.column_stack(
        [
            hazard_pressure,
            near_miss_pressure,
            speed_pressure,
            visibility_pressure,
            surface_pressure,
            incident_pressure,
            speed_limit_norm,
            surface_quality,
            lighting_quality,
            exposure,
        ]
    )
    z = (
        -6.0
        + 0.34 * hazard_pressure
        + 0.48 * near_miss_pressure
        + 0.30 * speed_pressure
        + 0.36 * visibility_pressure
        + 0.30 * surface_pressure
        + 0.55 * incident_pressure
        + 1.25 * speed_limit_norm
        + 1.5 * (1 - surface_quality)
        + 1.1 * (1 - lighting_quality)
        + 0.9 * exposure
        + rng.normal(0, 0.55, n)
    )
    p = 1.0 / (1.0 + np.exp(-z))
    y = (rng.random(n) < p).astype(int)
    return X, y, p


def train(seed: int = 42, n_samples: int = 6000) -> dict[str, Any]:
    X, y, p = generate_synthetic_risk_dataset(n_samples, seed)
    X_train, X_test, y_train, y_test, p_train, p_test = train_test_split(
        X, y, p, test_size=0.2, random_state=seed, stratify=y
    )
    pipeline = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("logreg", LogisticRegression(C=1.0, max_iter=2000, random_state=seed)),
        ]
    )
    pipeline.fit(X_train, y_train)
    proba = pipeline.predict_proba(X_test)[:, 1]
    pred = (proba >= 0.5).astype(int)
    metrics = {
        "accuracy": round(float(accuracy_score(y_test, pred)), 4),
        "precision": round(float(precision_score(y_test, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_test, pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, proba)), 4),
        "log_loss": round(float(log_loss(y_test, proba)), 4),
        "positive_rate_test": round(float(y_test.mean()), 4),
        "test_samples": int(len(y_test)),
        "train_samples": int(len(y_train)),
    }
    scaler: StandardScaler = pipeline.named_steps["scaler"]
    logreg: LogisticRegression = pipeline.named_steps["logreg"]
    bundle = {
        "model": pipeline,
        "feature_names": RISK_FEATURES,
        "version": MODEL_VERSION,
        "seed": seed,
        "n_samples": n_samples,
        "trained_at": utcnow().strftime("%Y-%m-%dT%H:%M:%S"),
        "coefficients": {name: round(float(c), 4) for name, c in zip(RISK_FEATURES, logreg.coef_[0])},
        "intercept": round(float(logreg.intercept_[0]), 4),
    }
    save_bundle(MODEL_NAME, bundle)
    clear_cache()

    from .registry import load_registry

    registry = load_registry()
    models = registry.get("models", {})
    models["risk"] = {
        "name": "Road Risk Pattern Prior",
        "version": MODEL_VERSION,
        "algorithm": "StandardScaler + Logistic Regression (scikit-learn)",
        "purpose": "Secondary pattern prior blended at 20% with a 7-factor transparent heuristic index.",
        "features": RISK_FEATURES,
        "training": {
            "dataset": "synthetic_demo",
            "samples": n_samples,
            "train_samples": metrics["train_samples"],
            "test_samples": metrics["test_samples"],
            "label": "elevated_risk_tier (synthetic probabilistic ground truth with noise)",
            "seed": seed,
        },
        "metrics": metrics,
        "coefficients": bundle["coefficients"],
        "notes": "Metrics reflect a synthetic hold-out set only. They are not evidence of real-world predictive performance.",
    }
    registry.setdefault("models", models)
    registry["dataset"] = {
        "type": "synthetic_demo",
        "disclaimer": "All ML models in this prototype are trained and evaluated on generated synthetic data. They have NOT been validated on real crash, sensor or road datasets.",
    }
    save_registry(registry)
    return {"bundle": bundle, "metrics": metrics, "model_version": MODEL_VERSION}


# ---------------------------------------------------------------------------
# Inference
# ---------------------------------------------------------------------------


def heuristic_risk(features: dict[str, float], evidence: dict[str, Any]) -> tuple[list[dict[str, Any]], float]:
    factors: list[dict[str, Any]] = []
    total = 0.0
    for key, spec in HEURISTIC_SPECS.items():
        if spec["feature"] == "__exposure_composite__":
            raw = 0.45 * float(features["exposure"]) + 0.55 * float(features["speed_limit_norm"])
            norm = clamp(raw, 0.0, 1.0)
            ev_count = 1
            explanation = spec["explanation"]
        else:
            raw = max(0.0, float(features[spec["feature"]]))
            norm = 1.0 - math.exp(-raw / float(spec["k"]))
            ev_count = int(evidence.get(f"{key}_count", 0))
            explanation = spec["explanation"]
        points = spec["weight"] * norm * 100.0
        total += points
        factors.append(
            {
                "key": key,
                "label": spec["label"],
                "raw_value": round(raw, 3),
                "normalized": round(norm * 100.0, 1),
                "weight": spec["weight"],
                "points": round(points, 2),
                "evidence_count": ev_count,
                "explanation": explanation,
            }
        )
    return factors, round(total, 2)


def _confidence(features: dict[str, float], evidence: dict[str, Any], heuristic: float, ml: float) -> float:
    active = int(evidence.get("active_signals", 0))
    categories = int(evidence.get("categories_present", 0))
    recency = float(evidence.get("recency_index", 0.0))
    agreement = 1.0 - min(1.0, abs(heuristic - ml) / 40.0)
    conf = (
        0.22
        + 0.14 * min(1.0, active / 3.0)
        + 0.14 * min(1.0, active / 10.0)
        + 0.16 * min(1.0, categories / 5.0)
        + 0.14 * clamp(recency, 0.0, 1.0)
        + 0.10 * agreement
    )
    if active == 0:
        conf = min(conf, 0.30)
    return round(clamp(conf, 0.2, 0.95), 2)


def predict_risk(features: dict[str, float], evidence: dict[str, Any]) -> dict[str, Any]:
    bundle = _load()
    x = np.array([[float(features.get(name, 0.0)) for name in RISK_FEATURES]], dtype=float)
    pipeline: Pipeline = bundle["model"]
    scaler: StandardScaler = pipeline.named_steps["scaler"]
    logreg: LogisticRegression = pipeline.named_steps["logreg"]
    ml_prob = float(pipeline.predict_proba(x)[0, 1])
    ml_prior = round(ml_prob * 100.0, 2)

    z = (x[0] - scaler.mean_) / np.where(scaler.scale_ == 0, 1.0, scaler.scale_)
    coef = logreg.coef_[0]
    intercept = float(logreg.intercept_[0])
    raw_contrib = coef * z
    logit = intercept + float(np.sum(raw_contrib))
    contributions = []
    for i, name in enumerate(RISK_FEATURES):
        contributions.append(
            {
                "feature": name,
                "label": FEATURE_LABELS[name],
                "value": round(float(x[0, i]), 3),
                "logit_contribution": round(float(raw_contrib[i]), 4),
                "direction": "increases" if raw_contrib[i] >= 0 else "decreases",
            }
        )
    contributions.sort(key=lambda c: abs(c["logit_contribution"]), reverse=True)

    factors, heuristic = heuristic_risk(features, evidence)
    score = round(clamp(0.8 * heuristic + 0.2 * ml_prior, 0.0, 100.0), 1)
    level = risk_level(score)
    confidence = _confidence(features, evidence, heuristic, ml_prior)

    top = sorted(factors, key=lambda f: f["points"], reverse=True)[:2]
    summary = (
        f"Composite risk {score}/100 ({level}) = 80% transparent heuristic ({heuristic}) + "
        f"20% synthetic-trained pattern prior ({ml_prior}). Main drivers: {top[0]['label'].lower()} "
        f"({top[0]['points']:.1f} pts) and {top[1]['label'].lower()} ({top[1]['points']:.1f} pts)."
    )

    return {
        "score": score,
        "level": level,
        "confidence": confidence,
        "heuristic_score": heuristic,
        "ml_prior": ml_prior,
        "factors": factors,
        "ml_details": {
            "version": bundle.get("version", MODEL_VERSION),
            "probability": round(ml_prob, 4),
            "logit": round(logit, 4),
            "intercept": round(intercept, 4),
            "contributions": contributions[:6],
            "note": "Logit contributions (coefficient x standardized feature) from a logistic model trained on synthetic demonstration data.",
        },
        "summary": summary,
        "methodology": METHODOLOGY,
        "model_version": bundle.get("version", MODEL_VERSION),
        "disclaimer": DISCLAIMER,
    }
