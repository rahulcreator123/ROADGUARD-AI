from __future__ import annotations

from tests.conftest import get_segments


def test_seeded_segment_scores_and_explanations(client, rider_headers):
    resp = client.get("/api/risk/segments", headers=rider_headers)
    assert resp.status_code == 200
    body = resp.json()
    items = body["items"]
    assert len(items) == 12
    by_code = {s["code"]: s for s in items}

    expected = {
        "SEG-001": (49.1, "moderate"),
        "SEG-002": (36.2, "moderate"),
        "SEG-003": (57.8, "high"),
        "SEG-007": (15.7, "low"),
        "SEG-011": (11.9, "low"),
    }
    for code, (score, level) in expected.items():
        risk = by_code[code]["risk"]
        assert abs(risk["score"] - score) <= 0.15, (code, risk["score"])
        assert risk["level"] == level
        assert risk["methodology"] == "hybrid-explainable-v1"
        assert len(risk["factors"]) == 7
        assert abs(sum(f["weight"] for f in risk["factors"]) - 1.0) < 1e-6
        assert risk["disclaimer"]
        blended = round(0.8 * risk["heuristic_score"] + 0.2 * risk["ml_prior"], 1)
        assert abs(blended - risk["score"]) <= 0.11, (code, blended, risk["score"])
        assert "ml_details" in risk and risk["ml_details"].get("contributions")

    scores = [s["risk"]["score"] for s in items]
    assert scores == sorted(scores, reverse=True)
    summary = body["summary"]
    assert summary["segment_count"] == 12
    assert summary["highest_score"] == max(scores)
    assert sum(summary["by_level"].values()) == 12
    assert body["generated_at"]
    assert "not a validated crash probability" in body["disclaimer"]


def test_segment_detail_and_404(client, rider_headers):
    segment = get_segments(client, rider_headers)["SEG-003"]
    detail = client.get(f"/api/risk/segments/{segment['id']}", headers=rider_headers)
    assert detail.status_code == 200
    assert detail.json()["code"] == "SEG-003"
    evidence = detail.json()["risk"]["evidence"]
    assert evidence["hazard_activity_count"] >= 0
    assert "active_signals" in evidence
    missing = client.get("/api/risk/segments/99999", headers=rider_headers)
    assert missing.status_code == 404


def test_recompute_requires_admin(client, admin_headers, rider_headers):
    forbidden = client.post("/api/risk/recompute", headers=rider_headers)
    assert forbidden.status_code == 403
    ok = client.post("/api/risk/recompute", headers=admin_headers)
    assert ok.status_code == 200
    assert len(ok.json()["items"]) == 12
    audit = client.get("/api/admin/audit?action=risk.recompute", headers=admin_headers)
    assert audit.status_code == 200
    assert audit.json()["total"] >= 1


def test_hotspots_and_forecast(client, admin_headers, rider_headers):
    hotspots = client.get("/api/risk/hotspots?days=45&eps_km=0.25&min_samples=2", headers=rider_headers)
    assert hotspots.status_code == 200
    body = hotspots.json()
    assert len(body["items"]) >= 1
    first = body["items"][0]
    assert first["report_count"] >= 2
    assert first["risk_score"] > 0
    assert first["disclaimer"]
    assert body["params"]["algorithm"].startswith("DBSCAN")
    bad_params = client.get("/api/risk/hotspots?days=0", headers=rider_headers)
    assert bad_params.status_code == 422

    seg1 = get_segments(client, rider_headers)["SEG-001"]
    overall = client.get("/api/risk/forecast?horizon_days=7", headers=rider_headers)
    assert overall.status_code == 200
    overall_body = overall.json()
    assert overall_body["scope"] == "citywide_average"
    assert len(overall_body["history"]) >= 14
    assert len(overall_body["forecast"]) == 7
    assert all(p["lower"] <= p["predicted"] <= p["upper"] for p in overall_body["forecast"])

    single = client.get(f"/api/risk/forecast?segment_id={seg1['id']}&horizon_days=14", headers=rider_headers)
    assert single.status_code == 200
    assert single.json()["scope"] == "segment"
    assert single.json()["code"] == "SEG-001"
    assert len(single.json()["forecast"]) == 14
    missing = client.get("/api/risk/forecast?segment_id=99999", headers=rider_headers)
    assert missing.status_code == 404
    too_long = client.get("/api/risk/forecast?horizon_days=30", headers=rider_headers)
    assert too_long.status_code == 422


def test_methodology_endpoint(client, rider_headers):
    resp = client.get("/api/risk/methodology", headers=rider_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["features"]) == 7
    assert set(body["levels"]) == {"low", "moderate", "high", "critical"}
    assert body["disclaimer"]
