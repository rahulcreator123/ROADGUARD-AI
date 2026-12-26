"""RESCUE: sensor-fusion accident suspicion model, rule layer and false-positive filters.

A single acceleration spike never proves an accident. The prototype combines:
- physics/rule classification of the window,
- an unsupervised motion anomaly score (see motion_model),
- a logistic suspicion model trained on a synthetic demonstration dataset,
- deterministic safety caps for known false-positive patterns,
- GPS-loss / last-known-location context handled by the sensor service.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ..config import settings
from ..utils import clamp, utcnow
from .features import extract_window_features
from .registry import load_bundle, load_registry, save_bundle, save_registry
from .synthetic import generate_window

MODEL_NAME = "suspicion_model"
MODEL_VERSION = "suspicion-logreg-v1.0"

SUSPICION_FEATURES = [
    "peak_accel_g",
    "peak_dynamic_g",
    "gyro_peak_dps",
    "tilt_change_deg",
    "jerk_peak_g_s",
    "accel_rms_dynamic_g",
    "speed_drop_kmh",
    "post_immobility_s",
    "free_fall_present",
    "moving_context",
    "gps_lost",
    "isolated_spike",
    "vulnerable_mode",
    "night_time",
    "corroboration_count",
    "impact_x_immobility",
    "impact_x_speed_drop",
    "gyro_x_immobility",
    "freefall_stationary",
]

FEATURE_LABELS = {
    "peak_accel_g": "Peak acceleration",
    "peak_dynamic_g": "Dynamic acceleration spike",
    "gyro_peak_dps": "Peak rotation rate",
    "tilt_change_deg": "Device orientation change",
    "jerk_peak_g_s": "Jerk (acceleration change rate)",
    "accel_rms_dynamic_g": "Sustained vibration energy",
    "speed_drop_kmh": "Speed drop",
    "post_immobility_s": "Post-event immobility",
    "free_fall_present": "Free-fall signature",
    "moving_context": "Moving-vehicle context",
    "gps_lost": "GPS signal lost",
    "isolated_spike": "Single isolated spike",
    "vulnerable_mode": "Vulnerable road-user mode",
    "night_time": "Night-time",
    "corroboration_count": "Nearby community signals",
    "impact_x_immobility": "Impact × immobility interaction",
    "impact_x_speed_drop": "Impact × speed-drop interaction",
    "gyro_x_immobility": "Rotation × immobility interaction",
    "freefall_stationary": "Free-fall while stationary",
}

CLASSIFICATIONS = [
    "normal",
    "pothole_jolt",
    "hard_braking",
    "harsh_cornering",
    "device_drop",
    "impact_possible",
    "impact_strong",
]

CLASSIFICATION_LABELS = {
    "normal": "Normal motion",
    "pothole_jolt": "Pothole / road jolt",
    "hard_braking": "Hard braking",
    "harsh_cornering": "Harsh cornering",
    "device_drop": "Possible phone drop",
    "impact_possible": "Unusual impact-like motion",
    "impact_strong": "Strong impact-like motion",
}

DISCLAIMER = (
    "Accident suspicion is a probabilistic signal from synthetic-trained models and physics heuristics. "
    "It is NOT proof of a crash. Incidents require human confirmation; dispatch is simulated only."
)

_cache: dict[str, Any] = {"bundle": None, "stamp": None}


class SuspicionModelMissingError(RuntimeError):
    pass


def clear_cache() -> None:
    _cache["bundle"] = None
    _cache["stamp"] = None


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


# ---------------------------------------------------------------------------
# Rule layer
# ---------------------------------------------------------------------------


def rule_classify(features: dict[str, Any]) -> str:
    peak = float(features.get("peak_accel_g", 0.0))
    drop = float(features.get("speed_drop_kmh", 0.0))
    gyro = float(features.get("gyro_peak_dps", 0.0))
    tilt = float(features.get("tilt_change_deg", 0.0))
    immob = float(features.get("post_immobility_s", 0.0))
    free_fall = bool(features.get("free_fall_present", False))

    if free_fall and peak >= 3.0 and drop < 8.0:
        return "device_drop"
    if peak >= 4.0:
        strong_support = (drop >= 12.0) or (immob >= 2.0) or (gyro >= 180.0 and tilt >= 20.0)
        return "impact_strong" if strong_support else "impact_possible"
    if peak >= 2.0:
        return "pothole_jolt"
    if drop >= 12.0:
        return "hard_braking"
    if gyro >= 90.0 and tilt >= 12.0:
        return "harsh_cornering"
    return "normal"


# ---------------------------------------------------------------------------
# Feature builder
# ---------------------------------------------------------------------------


def build_suspicion_inputs(
    features: dict[str, Any],
    *,
    mode: str | None = None,
    hour: int | None = None,
    corroboration_count: int = 0,
    gps_available: bool | None = None,
) -> dict[str, float]:
    peak = float(features.get("peak_accel_g", 0.0))
    drop = float(features.get("speed_drop_kmh", 0.0))
    gyro = float(features.get("gyro_peak_dps", 0.0))
    immob = float(features.get("post_immobility_s", 0.0))
    speed = float(features.get("speed_kmh", 0.0) or 0.0)
    free_fall = 1.0 if features.get("free_fall_present") else 0.0
    gps_lost = 1.0 if (not features.get("gps_available", True) if gps_available is None else not gps_available) else 0.0

    moving_context = 1.0 if (drop > 8.0 or speed > 8.0) else 0.0
    isolated_spike = (
        1.0
        if (
            float(features.get("peak_dynamic_g", 0.0)) >= 1.2
            and int(features.get("accel_spike_count", 0)) <= 4
            and float(features.get("accel_rms_dynamic_g", 0.0)) < 0.45
            and gyro < 110.0
            and drop < 8.0
        )
        else 0.0
    )
    vulnerable_mode = 1.0 if mode in ("two_wheeler", "bicycle", "pedestrian") else 0.0
    night = 1.0 if (hour is not None and (hour >= 19 or hour < 6)) else 0.0

    impact_norm = min(peak, 10.0) / 10.0
    immob_norm = min(immob, 8.0) / 8.0
    drop_norm = min(drop, 60.0) / 60.0
    gyro_norm = min(gyro, 400.0) / 400.0

    return {
        "peak_accel_g": round(min(peak, 20.0), 4),
        "peak_dynamic_g": round(min(float(features.get("peak_dynamic_g", 0.0)), 20.0), 4),
        "gyro_peak_dps": round(min(gyro, 600.0), 3),
        "tilt_change_deg": round(float(features.get("tilt_change_deg", 0.0)), 3),
        "jerk_peak_g_s": round(min(float(features.get("jerk_peak_g_s", 0.0)), 400.0), 3),
        "accel_rms_dynamic_g": round(float(features.get("accel_rms_dynamic_g", 0.0)), 4),
        "speed_drop_kmh": round(min(drop, 150.0), 3),
        "post_immobility_s": round(min(immob, 60.0), 3),
        "free_fall_present": free_fall,
        "moving_context": moving_context,
        "gps_lost": gps_lost,
        "isolated_spike": isolated_spike,
        "vulnerable_mode": vulnerable_mode,
        "night_time": night,
        "corroboration_count": float(min(int(corroboration_count), 5)),
        "impact_x_immobility": round(impact_norm * immob_norm, 5),
        "impact_x_speed_drop": round(impact_norm * drop_norm, 5),
        "gyro_x_immobility": round(gyro_norm * immob_norm, 5),
        "freefall_stationary": round(free_fall * (1.0 - moving_context), 3),
    }


def _ground_truth_probability(x: dict[str, float], noise: float = 0.0) -> float:
    impact = min(x["peak_accel_g"], 10.0) / 10.0
    gyro = min(x["gyro_peak_dps"], 400.0) / 400.0
    drop = min(x["speed_drop_kmh"], 60.0) / 60.0
    corr = x["corroboration_count"]
    z = (
        -4.4
        + 3.0 * impact
        + 4.0 * x["impact_x_immobility"]
        + 3.5 * x["impact_x_speed_drop"]
        + 2.2 * x["gyro_x_immobility"]
        + 1.2 * gyro * drop
        + 0.8 * x["vulnerable_mode"]
        + 0.4 * x["night_time"]
        + 0.5 * min(corr, 1.0)
        + 0.35 * max(0.0, min(corr, 3.0) - 1.0)
        - 2.6 * x["freefall_stationary"]
        - 1.8 * x["isolated_spike"]
        + noise
    )
    return _sigmoid(z)


# ---------------------------------------------------------------------------
# Training
# ---------------------------------------------------------------------------

_TRAIN_PLAN = {
    "normal": 1400,
    "pothole_jolt": 650,
    "hard_braking": 550,
    "harsh_cornering": 450,
    "unusual_motion": 750,
    "crash_impact": 900,
    "device_drop": 500,
}


def _build_training_matrix(seed: int) -> tuple[np.ndarray, np.ndarray, list[str]]:
    rng = np.random.default_rng(seed + 7)
    X_rows: list[list[float]] = []
    y_rows: list[int] = []
    kinds: list[str] = []
    seed_cursor = 0
    for kind, count in _TRAIN_PLAN.items():
        for _ in range(count):
            seed_cursor += 1
            w = generate_window(kind, seed=seed_cursor)
            features = extract_window_features(
                w["samples"],
                speed_kmh=w["speed_kmh"],
                prev_speed_kmh=w["prev_speed_kmh"],
                post_immobility_s=w["post_immobility_s"],
                gps_available=True,
            )
            corroboration = int(rng.choice([0, 1, 2, 3], p=[0.86, 0.10, 0.03, 0.01]))
            hour = int(rng.integers(0, 24)) if rng.random() > 0.35 else int(rng.integers(21, 24))
            inputs = build_suspicion_inputs(features, mode=w["mode"], hour=hour, corroboration_count=corroboration)
            p = _ground_truth_probability(inputs, noise=float(rng.normal(0, 0.45)))
            label = 1 if rng.random() < p else 0
            X_rows.append([inputs[name] for name in SUSPICION_FEATURES])
            y_rows.append(label)
            kinds.append(kind)
    return np.array(X_rows, dtype=float), np.array(y_rows, dtype=int), kinds


def train(seed: int = 42) -> dict[str, Any]:
    X, y, kinds = _build_training_matrix(seed)
    idx = np.arange(len(y))
    X_train, X_test, y_train, y_test, idx_train, idx_test = train_test_split(
        X, y, idx, test_size=0.22, random_state=seed, stratify=y
    )
    pipeline = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("logreg", LogisticRegression(C=1.0, max_iter=3000, random_state=seed)),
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
        "brier_score": round(float(brier_score_loss(y_test, proba)), 4),
        "positive_rate_test": round(float(y_test.mean()), 4),
        "test_samples": int(len(y_test)),
        "train_samples": int(len(y_train)),
    }
    by_kind: dict[str, dict[str, float]] = {}
    kinds_arr = np.array(kinds)
    for kind in _TRAIN_PLAN:
        mask = kinds_arr[idx_test] == kind
        if mask.any():
            by_kind[kind] = {
                "mean_suspicion": round(float(np.mean(proba[mask])), 3),
                "synthetic_label_rate": round(float(np.mean(y_test[mask])), 3),
            }
    metrics["mean_suspicion_by_scenario"] = by_kind

    scaler: StandardScaler = pipeline.named_steps["scaler"]
    logreg: LogisticRegression = pipeline.named_steps["logreg"]
    bundle = {
        "model": pipeline,
        "feature_names": SUSPICION_FEATURES,
        "version": MODEL_VERSION,
        "seed": seed,
        "n_samples": int(len(y)),
        "trained_at": utcnow().strftime("%Y-%m-%dT%H:%M:%S"),
        "coefficients": {name: round(float(c), 4) for name, c in zip(SUSPICION_FEATURES, logreg.coef_[0])},
    }
    save_bundle(MODEL_NAME, bundle)
    clear_cache()

    registry = load_registry()
    models = registry.get("models", {})
    models["suspicion"] = {
        "name": "Sensor-Fusion Accident Suspicion Model",
        "version": MODEL_VERSION,
        "algorithm": "StandardScaler + Logistic Regression with engineered interaction features (scikit-learn)",
        "purpose": "Estimates accident suspicion from a sensor window; gated by physics rules, anomaly score, deterministic false-positive caps and user confirmation.",
        "features": SUSPICION_FEATURES,
        "training": {
            "dataset": "synthetic_demo (synthetic sensor windows across 7 motion scenarios)",
            "windows": int(len(y)),
            "train_samples": metrics["train_samples"],
            "test_samples": metrics["test_samples"],
            "label": "accident_suspected (synthetic noisy ground truth)",
            "seed": seed,
        },
        "metrics": metrics,
        "coefficients": bundle["coefficients"],
        "operating_thresholds": {
            "needs_confirmation": settings.needs_confirmation_threshold,
            "auto_create_awaiting_confirmation_incident": settings.auto_incident_threshold,
        },
        "notes": "Synthetic metrics only; real-world sensitivity and false-positive rate are unknown until field validation.",
    }
    registry["models"] = models
    save_registry(registry)
    return {"bundle": bundle, "metrics": metrics, "model_version": MODEL_VERSION}


# ---------------------------------------------------------------------------
# Inference
# ---------------------------------------------------------------------------


def _load() -> dict[str, Any]:
    from .registry import artifact_path

    path = artifact_path(MODEL_NAME)
    if not path.exists():
        raise SuspicionModelMissingError("Suspicion model is not trained. Run: python -m app.ml.train")
    stamp = path.stat().st_mtime
    if _cache["bundle"] is None or _cache["stamp"] != stamp:
        _cache["bundle"] = load_bundle(MODEL_NAME)
        _cache["stamp"] = stamp
    return _cache["bundle"]


def suspicion_level(score: float) -> str:
    if score < 0.15:
        return "low"
    if score < 0.40:
        return "moderate"
    if score < 0.70:
        return "high"
    return "very_high"


def _fallback_probability(inputs: dict[str, float]) -> float:
    return _ground_truth_probability(inputs, noise=0.0)


def assess(
    features: dict[str, Any],
    *,
    mode: str | None,
    hour: int | None,
    corroboration_count: int = 0,
    gps_available: bool = True,
    now_hour: int | None = None,
) -> dict[str, Any]:
    """Assess a sensor window and return classification, suspicion and explanations."""
    classification = rule_classify(features)
    inputs = build_suspicion_inputs(
        features,
        mode=mode,
        hour=hour if hour is not None else now_hour,
        corroboration_count=corroboration_count,
        gps_available=gps_available,
    )

    contributions: list[dict[str, Any]] = []
    model_version = "suspicion-rules-fallback"
    mode_used = "fallback"
    try:
        bundle = _load()
        pipeline: Pipeline = bundle["model"]
        x = np.array([[inputs[name] for name in SUSPICION_FEATURES]], dtype=float)
        proba = float(pipeline.predict_proba(x)[0, 1])
        scaler: StandardScaler = pipeline.named_steps["scaler"]
        logreg: LogisticRegression = pipeline.named_steps["logreg"]
        z = (x[0] - scaler.mean_) / np.where(scaler.scale_ == 0, 1.0, scaler.scale_)
        coefs = logreg.coef_[0]
        raw_contrib = coefs * z
        for i, name in enumerate(SUSPICION_FEATURES):
            contributions.append(
                {
                    "feature": name,
                    "label": FEATURE_LABELS[name],
                    "value": round(float(x[0, i]), 4),
                    "logit_contribution": round(float(raw_contrib[i]), 4),
                }
            )
        contributions.sort(key=lambda c: abs(c["logit_contribution"]), reverse=True)
        model_version = bundle.get("version", MODEL_VERSION)
        mode_used = "ml"
    except SuspicionModelMissingError:
        proba = _fallback_probability(inputs)

    raw_probability = float(clamp(proba, 0.0, 1.0))
    suspicion = raw_probability
    reasons: list[dict[str, str]] = []
    applied_filters: list[str] = []

    # Deterministic false-positive filters / safety caps
    if classification == "device_drop" or (inputs["free_fall_present"] and inputs["moving_context"] == 0):
        if suspicion > 0.12:
            suspicion = 0.12
        applied_filters.append("device_drop")
        reasons.append(
            {
                "type": "mitigating",
                "text": "Free-fall followed by impact with no vehicle speed drop is consistent with a dropped phone, not a crash.",
            }
        )
    elif classification == "pothole_jolt":
        if suspicion > 0.12:
            suspicion = 0.12
        if inputs["isolated_spike"]:
            applied_filters.append("isolated_spike")
        reasons.append(
            {
                "type": "mitigating",
                "text": "Short jolt with limited rotation and no meaningful speed drop is typical of a pothole or handling bump.",
            }
        )
    elif classification in ("normal", "hard_braking", "harsh_cornering"):
        if suspicion > 0.30:
            suspicion = 0.30
        applied_filters.append(f"non_impact:{classification}")
        reasons.append(
            {
                "type": "mitigating",
                "text": f"Window matches a non-impact riding pattern ({CLASSIFICATION_LABELS[classification].lower()}).",
            }
        )
    elif inputs["isolated_spike"] == 1.0 and suspicion > 0.40:
        suspicion = 0.40
        applied_filters.append("isolated_spike")

    suspicion = round(float(clamp(suspicion, 0.0, 1.0)), 4)
    level = suspicion_level(suspicion)

    # Rule-based supporting evidence
    peak = float(features.get("peak_accel_g", 0.0))
    drop = float(features.get("speed_drop_kmh", 0.0))
    gyro = float(features.get("gyro_peak_dps", 0.0))
    immob = float(features.get("post_immobility_s", 0.0))
    if peak >= 4.0:
        reasons.append({"type": "supporting", "text": f"High peak acceleration ({peak:.1f} g) exceeds normal riding range."})
    if drop >= 12.0:
        reasons.append({"type": "supporting", "text": f"Reported speed dropped by {drop:.0f} km/h around the event."})
    if immob >= 2.0:
        reasons.append({"type": "supporting", "text": f"No movement for about {immob:.1f} s after the event."})
    if gyro >= 180.0:
        reasons.append({"type": "supporting", "text": f"High rotation rate ({gyro:.0f} deg/s) suggests tumbling or abrupt orientation change."})
    if inputs["free_fall_present"] and inputs["moving_context"] == 1:
        reasons.append({"type": "supporting", "text": "Free-fall signature occurred while the vehicle was moving."})
    if corroboration_count > 0:
        reasons.append(
            {
                "type": "supporting",
                "text": f"{corroboration_count} nearby community safety signal(s) exist within 200 m in the last 30 minutes.",
            }
        )
    if inputs["gps_lost"]:
        reasons.append({"type": "context", "text": "GPS fix was missing in this window; last known session location is used if available."})

    # Top model contributions as explanation
    for c in contributions[:3]:
        if abs(c["logit_contribution"]) < 0.05:
            continue
        direction = "supporting" if c["logit_contribution"] > 0 else "mitigating"
        sign = "+" if c["logit_contribution"] > 0 else ""
        reasons.insert(
            0,
            {
                "type": direction,
                "text": f"{c['label']} = {c['value']:.2f} ({sign}{c['logit_contribution']:.2f} logit contribution)",
            },
        )

    completeness = 0.5
    if gps_available:
        completeness += 0.12
    if features.get("speed_reported"):
        completeness += 0.12
    if float(features.get("post_immobility_s", 0.0)) > 0:
        completeness += 0.1
    if corroboration_count > 0:
        completeness += 0.06
    confidence = round(clamp(completeness, 0.35, 0.9), 2)

    auto_eligible = bool(
        suspicion >= settings.auto_incident_threshold and classification in ("impact_possible", "impact_strong")
    )
    needs_confirmation = bool(suspicion >= settings.needs_confirmation_threshold)

    return {
        "classification": classification,
        "classification_label": CLASSIFICATION_LABELS[classification],
        "anomaly_related": classification != "normal",
        "suspicion_score": suspicion,
        "raw_model_probability": round(raw_probability, 4),
        "suspicion_level": level,
        "needs_confirmation": needs_confirmation,
        "auto_incident_eligible": auto_eligible,
        "confidence": confidence,
        "inputs": inputs,
        "contributions": contributions[:8],
        "reasons": reasons[:8],
        "applied_filters": applied_filters,
        "deterministic_caps_applied": bool(applied_filters),
        "model_version": model_version,
        "mode": mode_used,
        "thresholds": {
            "needs_confirmation": settings.needs_confirmation_threshold,
            "auto_incident_eligible": settings.auto_incident_threshold,
        },
        "disclaimer": DISCLAIMER,
    }
