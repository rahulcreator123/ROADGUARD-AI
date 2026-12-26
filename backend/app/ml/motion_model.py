"""PROTECT: unsupervised motion anomaly detector (Isolation Forest, synthetic normal riding)."""
from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.ensemble import IsolationForest

from ..utils import clamp, utcnow
from .features import extract_window_features
from .registry import load_bundle, load_registry, save_bundle, save_registry
from .synthetic import generate_window

MODEL_NAME = "motion_anomaly"
MODEL_VERSION = "motion-iforest-v1.0"

MOTION_FEATURES = [
    "peak_accel_g",
    "peak_dynamic_g",
    "accel_rms_dynamic_g",
    "jerk_peak_g_s",
    "gyro_peak_dps",
    "gyro_rms_dps",
    "tilt_change_deg",
    "accel_spike_count",
    "free_fall_present",
]

ANOMALY_KINDS = ["pothole_jolt", "hard_braking", "harsh_cornering", "unusual_motion", "crash_impact", "device_drop"]

DISCLAIMER = "Unsupervised anomaly score trained only on synthetic normal-riding windows. Not validated on real devices."

_cache: dict[str, Any] = {"bundle": None, "stamp": None}


class MotionModelMissingError(RuntimeError):
    pass


def clear_cache() -> None:
    _cache["bundle"] = None
    _cache["stamp"] = None


def motion_vector(features: dict[str, Any]) -> np.ndarray:
    return np.array(
        [
            float(features.get("peak_accel_g", 0.0)),
            float(features.get("peak_dynamic_g", 0.0)),
            float(features.get("accel_rms_dynamic_g", 0.0)),
            float(features.get("jerk_peak_g_s", 0.0)),
            float(features.get("gyro_peak_dps", 0.0)),
            float(features.get("gyro_rms_dps", 0.0)),
            float(features.get("tilt_change_deg", 0.0)),
            float(features.get("accel_spike_count", 0.0)),
            1.0 if features.get("free_fall_present") else 0.0,
        ],
        dtype=float,
    )


def _features_for_kind(kind: str, seeds: range) -> list[dict[str, Any]]:
    out = []
    for seed in seeds:
        w = generate_window(kind, seed=seed)
        f = extract_window_features(
            w["samples"],
            speed_kmh=w["speed_kmh"],
            prev_speed_kmh=w["prev_speed_kmh"],
            post_immobility_s=w["post_immobility_s"],
            gps_available=True,
        )
        f["_kind"] = kind
        out.append(f)
    return out


def _raw_scores(model: IsolationForest, X: np.ndarray) -> np.ndarray:
    return -model.score_samples(X)


def train(seed: int = 42, n_normal: int = 2400) -> dict[str, Any]:
    normal_feats = _features_for_kind("normal", range(n_normal))
    X_normal = np.vstack([motion_vector(f) for f in normal_feats])
    model = IsolationForest(n_estimators=200, contamination=0.08, random_state=seed, n_jobs=1)
    model.fit(X_normal)
    raw_train = _raw_scores(model, X_normal)
    raw_median = float(np.median(raw_train))
    raw_p995 = float(np.percentile(raw_train, 99.5))
    spread = max(raw_p995 - raw_median, 1e-4)
    threshold = 55.0

    def score(features: dict[str, Any]) -> float:
        raw = float(_raw_scores(model, motion_vector(features)[None, :])[0])
        return round(clamp(100.0 * (raw - raw_median) / spread, 0.0, 120.0), 2)

    # Synthetic hold-out evaluation
    eval_normal = [f for f in _features_for_kind("normal", range(90000, 90400))]
    normal_scores = [score(f) for f in eval_normal]
    fpr = float(np.mean([s >= threshold for s in normal_scores]))
    per_kind_recall: dict[str, float] = {}
    per_kind_mean: dict[str, float] = {}
    all_flag: list[bool] = []
    all_true: list[bool] = []
    for j, kind in enumerate(ANOMALY_KINDS):
        feats = _features_for_kind(kind, range(91000 + j * 1000, 91000 + j * 1000 + 70))
        scores = [score(f) for f in feats]
        per_kind_recall[kind] = round(float(np.mean([s >= threshold for s in scores])), 3)
        per_kind_mean[kind] = round(float(np.mean(scores)), 1)
        all_flag.extend([s >= threshold for s in scores])
        all_true.extend([True] * len(scores))
    all_flag = [s >= threshold for s in normal_scores] + all_flag
    all_true = [False] * len(normal_scores) + all_true
    tp = sum(1 for p, t in zip(all_flag, all_true) if p and t)
    fp = sum(1 for p, t in zip(all_flag, all_true) if p and not t)
    fn = sum(1 for p, t in zip(all_flag, all_true) if not p and t)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    metrics = {
        "threshold": threshold,
        "normal_false_positive_rate": round(fpr, 4),
        "overall_recall": round(recall, 4),
        "precision": round(precision, 4),
        "f1": round(f1, 4),
        "recall_by_kind": per_kind_recall,
        "mean_anomaly_score_by_kind": per_kind_mean,
        "mean_anomaly_score_normal": round(float(np.mean(normal_scores)), 2),
        "eval_normal_windows": len(normal_scores),
        "eval_anomaly_windows": len(ANOMALY_KINDS) * 70,
        "train_normal_windows": n_normal,
    }
    bundle = {
        "model": model,
        "feature_names": MOTION_FEATURES,
        "raw_median": raw_median,
        "raw_p995": raw_p995,
        "threshold": threshold,
        "version": MODEL_VERSION,
        "seed": seed,
        "trained_at": utcnow().strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save_bundle(MODEL_NAME, bundle)
    clear_cache()

    registry = load_registry()
    models = registry.get("models", {})
    models["motion_anomaly"] = {
        "name": "Motion Anomaly Detector",
        "version": MODEL_VERSION,
        "algorithm": "Isolation Forest (200 trees, contamination=0.08, scikit-learn)",
        "purpose": "Unsupervised anomaly score for sensor windows; combined with deterministic physics rules and fusion model.",
        "features": MOTION_FEATURES,
        "training": {
            "dataset": "synthetic_demo (normal riding windows only)",
            "train_normal_windows": n_normal,
            "label": "unsupervised; evaluated against synthetic anomaly classes",
            "seed": seed,
        },
        "metrics": metrics,
        "notes": "Synthetic evaluation only. Real-device false-positive rates must be measured in field trials.",
    }
    registry["models"] = models
    save_registry(registry)
    return {"bundle": bundle, "metrics": metrics, "model_version": MODEL_VERSION}


def _load() -> dict[str, Any]:
    from .registry import artifact_path

    path = artifact_path(MODEL_NAME)
    if not path.exists():
        raise MotionModelMissingError("Motion anomaly model is not trained. Run: python -m app.ml.train")
    stamp = path.stat().st_mtime
    if _cache["bundle"] is None or _cache["stamp"] != stamp:
        _cache["bundle"] = load_bundle(MODEL_NAME)
        _cache["stamp"] = stamp
    return _cache["bundle"]


def score_anomaly(features: dict[str, Any], classification: str | None = None) -> dict[str, Any]:
    try:
        bundle = _load()
        model: IsolationForest = bundle["model"]
        raw = float(_raw_scores(model, motion_vector(features)[None, :])[0])
        spread = max(float(bundle["raw_p995"]) - float(bundle["raw_median"]), 1e-4)
        score = round(clamp(100.0 * (raw - float(bundle["raw_median"])) / spread, 0.0, 120.0), 2)
        threshold = float(bundle.get("threshold", 55.0))
        is_anomaly = bool(score >= threshold)
        return {
            "anomaly_score": round(min(score, 100.0), 2),
            "raw_anomaly_score": round(raw, 3),
            "model_flagged": is_anomaly,
            "is_anomaly": bool(is_anomaly or (classification not in (None, "normal"))),
            "model_version": bundle.get("version", MODEL_VERSION),
            "mode": "ml",
        }
    except MotionModelMissingError:
        base = 5.0 if classification in (None, "normal") else 70.0
        return {
            "anomaly_score": base,
            "raw_anomaly_score": 0.0,
            "model_flagged": classification not in (None, "normal"),
            "is_anomaly": classification not in (None, "normal"),
            "model_version": "motion-rules-fallback",
            "mode": "fallback",
        }
