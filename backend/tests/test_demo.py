from __future__ import annotations

from tests.conftest import get_segments


def test_scenarios_listing(client, rider_headers):
    resp = client.get("/api/demo/scenarios", headers=rider_headers)
    assert resp.status_code == 200
    items = resp.json()
    assert [s["id"] for s in items] == [
        "s1-rising-risk",
        "s2-unusual-motion",
        "s3-school-zone-hotspot",
        "s4-crash-workflow",
    ]
    assert [s["layer"] for s in items] == ["PREVENT", "PROTECT", "PREVENT", "RESCUE"]
    assert all(s["steps"] for s in items)
    assert client.get("/api/demo/scenarios").status_code == 401


def test_s1_rising_risk_scenario(client, rider_headers):
    before = get_segments(client, rider_headers)["SEG-001"]["risk"]["score"]
    assert abs(before - 49.1) <= 0.15
    resp = client.post("/api/demo/run/s1-rising-risk", headers=rider_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    data = body["data"]
    assert data["before"]["score"] < data["after"]["score"]
    assert abs(data["before"]["score"] - 49.1) <= 0.15
    assert abs(data["after"]["score"] - 67.4) <= 0.2
    assert data["risk_rose"] is True
    assert data["after"]["level"] == "high"
    assert data["after"]["trend"] == "rising"
    assert len(data["added_hazards"]) == 4
    assert len(data["added_near_misses"]) == 2
    assert data["segment"]["code"] == "SEG-001"
    after = get_segments(client, rider_headers)["SEG-001"]["risk"]
    assert after["trend"] == "rising"
    assert abs(after["score"] - data["after"]["score"]) <= 0.1


def test_s2_unusual_motion_scenario(client, rider_headers):
    resp = client.post("/api/demo/run/s2-unusual-motion", headers=rider_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["incident_created"] is False
    assert data["incident"] is None
    event = data["event"]
    assert event["classification"] == "impact_strong"
    assert abs(event["suspicion_score"] - 0.3184) < 0.01
    assert event["needs_confirmation"] is True
    assert data["alert"]["level"] == "warning"
    assert "112" in data["alert"]["message"]
    assert data["session"]["status"] == "ended"


def test_s3_hotspot_scenario(client, admin_headers, rider_headers):
    before_hotspots = client.get("/api/risk/hotspots?days=45", headers=rider_headers).json()["items"]
    focus_before = next(
        (h for h in before_hotspots if abs(h["centroid_lat"] - 13.0067) < 0.02 and abs(h["centroid_lon"] - 80.2205) < 0.02),
        None,
    )
    resp = client.post("/api/demo/run/s3-school-zone-hotspot", headers=rider_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["after"]["risk_score"] > data["before"]["risk_score"]
    assert data["after"]["hotspot_report_count"] == data["before"]["hotspot_report_count"] + 4
    assert abs(data["before"]["risk_score"] - 57.8) <= 0.15
    assert data["after"]["risk_level"] == "high"
    assert data["focus_hotspot"] is not None
    assert data["focus_hotspot"]["report_count"] == data["after"]["hotspot_report_count"]
    assert len(data["added_near_misses"]) == 4
    hotspots = client.get("/api/risk/hotspots?days=45", headers=admin_headers).json()["items"]
    seg_lat, seg_lon = data["segment"]["lat"], data["segment"]["lon"]
    focus_after = next(
        (h for h in hotspots if abs(h["centroid_lat"] - seg_lat) < 0.02 and abs(h["centroid_lon"] - seg_lon) < 0.02),
        None,
    )
    assert focus_after is not None
    assert focus_after["report_count"] == data["after"]["hotspot_report_count"]


def test_s4_crash_workflow_then_confirm_and_dispatch(client, rider_headers, admin_headers):
    resp = client.post("/api/demo/run/s4-crash-workflow", headers=rider_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    incident = data["incident"]
    assert incident is not None
    assert incident["status"] == "awaiting_confirmation"
    assert incident["priority"] == "P1"
    assert incident["trigger"] == "sensor_fusion"
    assert incident["suspicion_score"] >= 0.9
    assert data["event"]["classification"] == "impact_strong"
    assert data["alert"]["level"] == "danger"
    assert data["session"]["status"] == "ended"
    assert data["next_steps"]

    pid = incident["public_id"]
    confirm = client.post(f"/api/incidents/{pid}/confirm", headers=rider_headers)
    assert confirm.status_code == 200
    escalate = client.post(
        f"/api/incidents/{pid}/escalate",
        json={"reason": "operator", "note": "Demo dispatch"},
        headers=rider_headers,
    )
    assert escalate.status_code == 200
    assert escalate.json()["status"] == "escalated_simulated"
    assert len(escalate.json()["assignments"]) >= 1


def test_window_template_endpoint(client, rider_headers):
    resp = client.get("/api/demo/window-template/crash_impact?seed=42", headers=rider_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["kind"] == "crash_impact"
    assert len(body["samples"]) == 100
    assert body["post_immobility_s"] is not None
    assert "synthetic" in body["note"].lower()
    assert client.get("/api/demo/window-template/crash_impact").status_code == 401
    unknown = client.get("/api/demo/window-template/explosion", headers=rider_headers)
    assert unknown.status_code == 422


def test_unknown_scenario_and_reset(client, admin_headers, rider_headers):
    missing = client.post("/api/demo/run/not-a-scenario", headers=rider_headers)
    assert missing.status_code == 404

    client.post("/api/demo/run/s1-rising-risk", headers=rider_headers)
    client.post("/api/demo/run/s4-crash-workflow", headers=rider_headers)
    assert len(get_segments(client, rider_headers)["SEG-001"]["risk"]["score"] and client.get("/api/risk/segments", headers=rider_headers).json()["items"]) == 12

    forbidden = client.post("/api/demo/reset", headers=rider_headers)
    assert forbidden.status_code == 403
    reset = client.post("/api/demo/reset", headers=admin_headers)
    assert reset.status_code == 200, reset.text
    counts = reset.json()["meta"]["counts"]
    assert counts["users"] == 4
    assert counts["segments"] == 12
    assert counts["hazards"] == 44
    assert counts["near_misses"] == 16
    assert counts["incidents"] == 3
    assert counts["sensor_events"] == 14
    assert counts["notifications"] == 5
    assert counts["risk_history_snapshots"] == 240
    after = get_segments(client, rider_headers)["SEG-001"]["risk"]["score"]
    assert abs(after - 49.1) <= 0.15
