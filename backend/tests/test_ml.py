from __future__ import annotations

import numpy as np

from app.ml import features as feature_mod
from app.ml import motion_model, near_miss_model, registry, risk_model, suspicion_model, synthetic


def test_artifacts_and_registry_metrics_present():
    assert registry.models_available() is True
    data = registry.load_registry()
    assert data["available"] is True
    models = data["models"]
    for name in ("risk", "near_miss", "motion_anomaly", "suspicion"):
        assert name in models
        assert "metrics" in models[name]
    assert "synthetic" in data["disclaimer"].lower()
    assert data["dataset"]["type"] == "synthetic_demo"
    assert models["risk"]["metrics"]["roc_auc"] >= 0.80
    assert models["suspicion"]["metrics"]["roc_auc"] >= 0.90
    assert models["near_miss"]["metrics"]["accuracy"] >= 0.60
    assert models["motion_anomaly"]["metrics"]["f1"] >= 0.90


def test_synthetic_generator_is_deterministic():
    a = synthetic.generate_window("crash_impact", seed=42)
    b = synthetic.generate_window("crash_impact", seed=42)
    c = synthetic.generate_window("crash_impact", seed=43)
    assert a["samples"] == b["samples"]
    assert a["samples"] != c["samples"]
    x_nm, y_nm = near_miss_model.generate_synthetic_dataset(n=60, seed=1)
    assert x_nm.shape[0] == 60 and len(y_nm) == 60
    x_risk, y_risk, p_risk = risk_model.generate_synthetic_risk_dataset(n=50, seed=1)
    assert x_risk.shape[0] == 50 and len(y_risk) == 50 and len(p_risk) == 50


def test_near_miss_classifier_outputs_valid_distribution():
    result = near_miss_model.classify(
        {
            "context": "school_zone",
            "involved_party": "pedestrian",
            "lighting": "daylight",
            "perceived_speed_kmh": 45,
            "hour": 8,
        }
    )
    assert result["pattern"] in near_miss_model.PATTERNS
    assert abs(sum(result["probabilities"].values()) - 1.0) < 0.02
    assert result["pattern"] == max(result["probabilities"], key=result["probabilities"].get)
    assert result["key_factors"]
    assert "synthetic" in result["disclaimer"].lower()


def test_risk_model_hybrid_scoring_shape():
    x, _, _ = risk_model.generate_synthetic_risk_dataset(n=5, seed=3)
    for row in x:
        features = {name: float(row[i]) for i, name in enumerate(risk_model.RISK_FEATURES)}
        evidence = {"hazards_total": 2, "near_misses_total": 1, "categories_present": 2, "recency_index": 0.4}
        result = risk_model.predict_risk(features, evidence)
        assert 0.0 <= result["score"] <= 100.0
        assert result["level"] in ("low", "moderate", "high", "critical")
        assert result["heuristic_score"] >= 0.0
        assert 0.0 <= result["ml_prior"] <= 100.0
        assert len(result["factors"]) == 7
        assert result["summary"]
        assert "not a validated crash probability" in result["disclaimer"].lower()
    assert risk_model.risk_level(10) == "low"
    assert risk_model.risk_level(30) == "moderate"
    assert risk_model.risk_level(60) == "high"
    assert risk_model.risk_level(90) == "critical"


def _features(kind: str, seed: int) -> dict:
    window = synthetic.generate_window(kind, seed=seed)
    features = feature_mod.extract_window_features(
        window["samples"],
        speed_kmh=window["speed_kmh"],
        prev_speed_kmh=window["prev_speed_kmh"],
        post_immobility_s=window["post_immobility_s"],
        gps_available=True,
    )
    features["speed_kmh"] = window["speed_kmh"]
    features["gps_available"] = True
    return features


def test_motion_and_suspicion_scoring_behaviour():
    normal = _features("normal", 3)
    crash = _features("crash_impact", 42)
    normal_motion = motion_model.score_anomaly(normal, classification="normal")
    crash_motion = motion_model.score_anomaly(crash, classification="impact_strong")
    assert 0.0 <= normal_motion["anomaly_score"] <= 100.0
    assert crash_motion["anomaly_score"] > normal_motion["anomaly_score"]

    crash_assess = suspicion_model.assess(crash, mode="two_wheeler", hour=10, corroboration_count=0, gps_available=True)
    assert crash_assess["classification"] == "impact_strong"
    assert crash_assess["suspicion_score"] >= 0.9
    assert crash_assess["needs_confirmation"] is True
    assert crash_assess["auto_incident_eligible"] is True
    assert "not proof of a crash" in crash_assess["disclaimer"].lower()
    assert "simulated" in crash_assess["disclaimer"].lower()

    normal_assess = suspicion_model.assess(normal, mode="two_wheeler", hour=10, corroboration_count=0, gps_available=True)
    assert normal_assess["auto_incident_eligible"] is False
    assert normal_assess["suspicion_score"] < 0.2

    corroborated = suspicion_model.assess(crash, mode="two_wheeler", hour=10, corroboration_count=3, gps_available=True)
    assert corroborated["suspicion_score"] >= crash_assess["suspicion_score"]
    assert np.isfinite(corroborated["suspicion_score"])
