"""PROTECT: near-miss pattern classifier (synthetic-trained Random Forest)."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split

from ..utils import utcnow
from .registry import load_bundle, load_registry, save_bundle, save_registry

MODEL_NAME = "near_miss_model"
MODEL_VERSION = "near-miss-rf-v1.0"

CONTEXTS = [
    "pedestrian_crossing",
    "junction",
    "curve",
    "school_zone",
    "highway_merge",
    "rural_road",
    "market_street",
]
PARTIES = ["two_wheeler", "pedestrian", "cyclist", "car", "bus_truck", "unknown"]
LIGHTING = ["daylight", "dusk", "night", "low_visibility"]
PATTERNS = [
    "pedestrian_conflict",
    "junction_conflict",
    "speeding_conflict",
    "rural_curve_conflict",
    "mixed_traffic_conflict",
]

PATTERN_LABELS = {
    "pedestrian_conflict": "Pedestrian / crossing conflict",
    "junction_conflict": "Junction & merge conflict",
    "speeding_conflict": "Speeding-related conflict",
    "rural_curve_conflict": "Rural road / curve conflict",
    "mixed_traffic_conflict": "Mixed-traffic conflict",
}

CONTEXT_LABELS = {
    "pedestrian_crossing": "Pedestrian crossing",
    "junction": "Junction",
    "curve": "Curve / bend",
    "school_zone": "School zone",
    "highway_merge": "Highway merge",
    "rural_road": "Rural road",
    "market_street": "Market street",
}
PARTY_LABELS = {
    "two_wheeler": "Two-wheeler",
    "pedestrian": "Pedestrian",
    "cyclist": "Cyclist",
    "car": "Car",
    "bus_truck": "Bus / truck",
    "unknown": "Unknown",
}
LIGHTING_LABELS = {
    "daylight": "Daylight",
    "dusk": "Dusk",
    "night": "Night",
    "low_visibility": "Low visibility",
}

DISCLAIMER = "Pattern labels come from a classifier trained on synthetic demonstration data; they are unverified decision support, not ground truth."

FEATURE_NAMES: list[str] = (
    [f"ctx_{c}" for c in CONTEXTS]
    + [f"party_{p}" for p in PARTIES]
    + [f"light_{l}" for l in LIGHTING]
    + [
        "speed_kmh",
        "hour_sin",
        "hour_cos",
        "is_night",
        "speed_over_45",
        "two_wheeler_involved",
        "pedestrian_involved",
    ]
)

_cache: dict[str, Any] = {"bundle": None, "stamp": None}


class NearMissModelMissingError(RuntimeError):
    pass


def clear_cache() -> None:
    _cache["bundle"] = None
    _cache["stamp"] = None


def encode_features(payload: dict[str, Any]) -> np.ndarray:
    def one_hot(value: str, choices: list[str], prefix: str) -> list[float]:
        return [1.0 if value == c else 0.0 for c in choices]

    speed = payload.get("perceived_speed_kmh")
    speed_val = 35.0 if speed is None else float(speed)
    hour = payload.get("hour")
    hour_val = 18 if hour is None else int(hour)
    rad = 2 * math.pi * hour_val / 24.0
    ctx = payload.get("context", "junction")
    party = payload.get("involved_party", "unknown")
    lighting = payload.get("lighting", "daylight")
    vec = (
        one_hot(ctx, CONTEXTS, "ctx")
        + one_hot(party, PARTIES, "party")
        + one_hot(lighting, LIGHTING, "light")
        + [
            speed_val,
            math.sin(rad),
            math.cos(rad),
            1.0 if (hour_val >= 19 or hour_val < 6) else 0.0,
            1.0 if speed_val >= 45 else 0.0,
            1.0 if party == "two_wheeler" else 0.0,
            1.0 if party == "pedestrian" else 0.0,
        ]
    )
    return np.array([vec], dtype=float)


def _softmax(scores: np.ndarray, temp: float = 1.4) -> np.ndarray:
    z = scores * temp
    z = z - np.max(z, axis=1, keepdims=True)
    e = np.exp(z)
    return e / np.sum(e, axis=1, keepdims=True)


def _synthetic_scores(ctx: str, party: str, lighting: str, speed: float, hour: int) -> np.ndarray:
    night = lighting in ("dusk", "night", "low_visibility")
    peak_hour = (8 <= hour <= 11) or (17 <= hour <= 20)
    late_night = hour >= 21 or hour < 6
    ped = 0.25 + 2.6 * (party == "pedestrian") + 1.6 * (ctx in ("pedestrian_crossing", "school_zone")) + 0.9 * (ctx == "market_street") + 0.7 * (party == "two_wheeler") + 0.5 * night + 0.02 * max(0.0, speed - 30.0)
    junc = 0.3 + 2.6 * (ctx == "junction") + 1.6 * (ctx == "highway_merge") + 0.9 * (party in ("car", "bus_truck")) + 0.6 * (party == "two_wheeler") + 0.02 * max(0.0, speed - 25.0) + 0.5 * peak_hour
    speedp = 0.1 + 0.045 * max(0.0, speed - 30.0) + 1.0 * (ctx in ("highway_merge", "rural_road", "curve")) + 0.6 * late_night + 0.5 * (party == "two_wheeler") + 0.3 * (lighting == "low_visibility")
    rural = 0.1 + 2.8 * (ctx == "rural_road") + 2.4 * (ctx == "curve") + 0.8 * (ctx == "highway_merge") + 0.8 * (lighting in ("night", "low_visibility")) + 0.015 * max(0.0, speed - 35.0)
    mixed = 0.2 + 2.2 * (ctx == "market_street") + 1.0 * (ctx == "junction") + 0.8 * (party in ("bus_truck", "cyclist")) + 0.6 * (ctx == "school_zone") + 0.6 * (lighting != "daylight") + 0.03 * max(0.0, speed - 25.0)
    return np.array([ped, junc, speedp, rural, mixed], dtype=float)


def generate_synthetic_dataset(n: int = 6000, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    contexts = rng.choice(CONTEXTS, n)
    parties = rng.choice(PARTIES, n, p=[0.32, 0.22, 0.08, 0.22, 0.1, 0.06])
    speeds = np.clip(rng.normal(42, 16, n), 8, 120)
    hours = rng.integers(0, 24, n)
    lighting_choices = []
    for h in hours:
        if 6 <= h <= 17:
            lighting_choices.append(rng.choice(["daylight", "dusk", "low_visibility"], p=[0.86, 0.09, 0.05]))
        elif h in (18, 19):
            lighting_choices.append(rng.choice(["daylight", "dusk", "night", "low_visibility"], p=[0.12, 0.46, 0.34, 0.08]))
        else:
            lighting_choices.append(rng.choice(["night", "low_visibility", "dusk", "daylight"], p=[0.58, 0.2, 0.12, 0.1]))
    rows: list[np.ndarray] = []
    labels: list[int] = []
    for i in range(n):
        payload = {
            "context": str(contexts[i]),
            "involved_party": str(parties[i]),
            "lighting": str(lighting_choices[i]),
            "perceived_speed_kmh": float(speeds[i]),
            "hour": int(hours[i]),
        }
        rows.append(encode_features(payload)[0])
        scores = _synthetic_scores(payload["context"], payload["involved_party"], payload["lighting"], float(speeds[i]), int(hours[i]))
        probs = _softmax(scores[None, :])[0]
        labels.append(int(rng.choice(len(PATTERNS), p=probs)))
    return np.vstack(rows), np.array(labels)


def train(seed: int = 42, n_samples: int = 6000) -> dict[str, Any]:
    X, y = generate_synthetic_dataset(n_samples, seed)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=seed, stratify=y)
    clf = RandomForestClassifier(
        n_estimators=180,
        max_depth=10,
        min_samples_leaf=3,
        random_state=seed,
        n_jobs=1,
    )
    clf.fit(X_train, y_train)
    pred = clf.predict(X_test)
    proba = clf.predict_proba(X_test)
    report = classification_report(y_test, pred, target_names=PATTERNS, output_dict=True, zero_division=0)
    metrics = {
        "accuracy": round(float(accuracy_score(y_test, pred)), 4),
        "macro_f1": round(float(f1_score(y_test, pred, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_test, pred, average="weighted", zero_division=0)), 4),
        "per_class": {name: {k: round(float(v), 3) for k, v in report[name].items()} for name in PATTERNS},
        "confusion_matrix": confusion_matrix(y_test, pred).tolist(),
        "class_order": PATTERNS,
        "test_samples": int(len(y_test)),
        "train_samples": int(len(y_train)),
    }
    bundle = {
        "model": clf,
        "feature_names": FEATURE_NAMES,
        "classes": PATTERNS,
        "version": MODEL_VERSION,
        "seed": seed,
        "n_samples": n_samples,
        "trained_at": utcnow().strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save_bundle(MODEL_NAME, bundle)
    clear_cache()

    registry = load_registry()
    models = registry.get("models", {})
    models["near_miss"] = {
        "name": "Near-Miss Pattern Classifier",
        "version": MODEL_VERSION,
        "algorithm": "Random Forest Classifier (180 trees, max depth 10, scikit-learn)",
        "purpose": "Classifies user-reported near-misses into five conflict patterns and returns class probabilities.",
        "features": FEATURE_NAMES,
        "training": {
            "dataset": "synthetic_demo",
            "samples": n_samples,
            "train_samples": metrics["train_samples"],
            "test_samples": metrics["test_samples"],
            "label": "conflict pattern (synthetic probabilistic generator)",
            "seed": seed,
        },
        "metrics": metrics,
        "notes": "Synthetic hold-out metrics only; labels were generated from rule-like probabilities plus sampling noise.",
    }
    registry["models"] = models
    save_registry(registry)
    return {"bundle": bundle, "metrics": metrics, "model_version": MODEL_VERSION}


def _load() -> dict[str, Any]:
    from .registry import artifact_path

    path = artifact_path(MODEL_NAME)
    if not path.exists():
        raise NearMissModelMissingError("Near-miss model is not trained. Run: python -m app.ml.train")
    stamp = path.stat().st_mtime
    if _cache["bundle"] is None or _cache["stamp"] != stamp:
        _cache["bundle"] = load_bundle(MODEL_NAME)
        _cache["stamp"] = stamp
    return _cache["bundle"]


def _rule_fallback(payload: dict[str, Any]) -> dict[str, Any]:
    speed = float(payload.get("perceived_speed_kmh") or 35)
    scores = _synthetic_scores(payload["context"], payload["involved_party"], payload["lighting"], speed, int(payload.get("hour") or 18))
    probs = _softmax(scores[None, :])[0]
    idx = int(np.argmax(probs))
    return {
        "pattern": PATTERNS[idx],
        "pattern_label": PATTERN_LABELS[PATTERNS[idx]],
        "confidence": round(float(probs[idx]), 3),
        "probabilities": {PATTERNS[i]: round(float(probs[i]), 4) for i in range(len(PATTERNS))},
        "model_version": "near-miss-rules-fallback",
        "mode": "fallback",
    }


def build_key_factors(payload: dict[str, Any]) -> list[str]:
    factors: list[str] = []
    ctx = payload.get("context", "")
    party = payload.get("involved_party", "")
    lighting = payload.get("lighting", "daylight")
    speed = payload.get("perceived_speed_kmh")
    hour = payload.get("hour")
    if party == "pedestrian" or ctx in ("pedestrian_crossing", "school_zone"):
        factors.append("Pedestrian / child crossing exposure")
    if speed is not None and speed >= 45:
        factors.append(f"High estimated speed (~{speed:.0f} km/h)")
    elif speed is not None and speed >= 35:
        factors.append(f"Moderate estimated speed (~{speed:.0f} km/h)")
    if lighting in ("night", "low_visibility", "dusk"):
        factors.append(f"Reduced visibility ({LIGHTING_LABELS[lighting].lower()})")
    if ctx in ("junction", "highway_merge"):
        factors.append("Junction / merge conflict point")
    if ctx in ("rural_road", "curve"):
        factors.append("Rural road or curve geometry")
    if party == "two_wheeler":
        factors.append("Two-wheeler involved")
    if party in ("bus_truck", "cyclist"):
        factors.append("Mixed traffic with heavy or vulnerable vehicle")
    if hour is not None and (hour >= 21 or hour < 6):
        factors.append("Late-night exposure")
    if not factors:
        factors.append(f"{CONTEXT_LABELS.get(ctx, ctx)} context with {PARTY_LABELS.get(party, party).lower()}")
    return factors[:4]


def classify(payload: dict[str, Any]) -> dict[str, Any]:
    factors = build_key_factors(payload)
    try:
        bundle = _load()
        x = encode_features(payload)
        model: RandomForestClassifier = bundle["model"]
        proba = model.predict_proba(x)[0]
        classes = list(bundle.get("classes", PATTERNS))
        probs = {cls: round(float(p), 4) for cls, p in zip(classes, proba)}
        idx = int(np.argmax(proba))
        pattern = classes[idx]
        return {
            "pattern": pattern,
            "pattern_label": PATTERN_LABELS.get(pattern, pattern),
            "confidence": round(float(proba[idx]), 3),
            "probabilities": probs,
            "key_factors": factors,
            "model_version": bundle.get("version", MODEL_VERSION),
            "mode": "ml",
            "disclaimer": DISCLAIMER,
        }
    except NearMissModelMissingError:
        result = _rule_fallback(payload)
        result["key_factors"] = factors
        result["disclaimer"] = DISCLAIMER
        return result
