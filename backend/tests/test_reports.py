from __future__ import annotations

from tests.conftest import get_segments
from tests.helpers import near_point


def _hazard_payload(segment: dict, **overrides) -> dict:
    lat, lon = near_point(segment, 0.0004, 0.0004)
    payload = {
        "type": "pothole",
        "severity": "high",
        "description": "Deep pothole forcing two-wheelers into traffic",
        "location_text": "GST Road near Chromepet bus stop",
        "latitude": lat,
        "longitude": lon,
        "accuracy_m": 8.0,
    }
    payload.update(overrides)
    return payload


def test_hazard_create_raises_segment_risk_and_dedupes(client, rider_headers, priya_headers):
    seg1 = get_segments(client, rider_headers)["SEG-001"]
    before = seg1["risk"]["score"]
    payload = _hazard_payload(seg1, client_event_id="test-hazard-0001")
    created = client.post("/api/reports", json=payload, headers=rider_headers)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["duplicate"] is False
    assert body["item"]["segment_id"] == seg1["id"]
    assert body["item"]["is_mine"] is True
    assert body["risk_delta"] is not None and body["risk_delta"] > 0
    assert body["segment_risk"]["score"] > before
    assert body["segment_risk"]["score"] == round(body["segment_risk"]["score"], 1)
    public_id = body["item"]["public_id"]
    assert public_id.startswith("RG-HZ-")

    replay = client.post("/api/reports", json=payload, headers=rider_headers)
    assert replay.status_code == 201
    assert replay.json()["duplicate"] is True
    assert replay.json()["item"]["public_id"] == public_id

    conflict = client.post("/api/reports", json=payload, headers=priya_headers)
    assert conflict.status_code == 409

    after = get_segments(client, rider_headers)["SEG-001"]
    assert after["risk"]["score"] == body["segment_risk"]["score"]


def test_hazard_requires_location(client, rider_headers):
    no_location = client.post(
        "/api/reports",
        json={"type": "pothole", "severity": "medium", "description": "No geo", "location_text": "Somewhere on GST Road"},
        headers=rider_headers,
    )
    assert no_location.status_code == 422
    half = client.post(
        "/api/reports",
        json={"type": "pothole", "location_text": "Half coords", "latitude": 12.95},
        headers=rider_headers,
    )
    assert half.status_code == 422


def test_hazard_list_filters_and_moderation(client, admin_headers, rider_headers, priya_headers):
    seg3 = get_segments(client, rider_headers)["SEG-003"]
    created = client.post("/api/reports", json=_hazard_payload(seg3, severity="medium"), headers=rider_headers)
    assert created.status_code == 201
    public_id = created.json()["item"]["public_id"]

    mine = client.get("/api/reports?mine=true", headers=rider_headers)
    assert mine.status_code == 200
    assert all(item["is_mine"] for item in mine.json()["items"])
    assert any(item["public_id"] == public_id for item in mine.json()["items"])

    filtered = client.get(f"/api/reports?segment_id={seg3['id']}&type=pothole&severity=medium", headers=rider_headers)
    assert filtered.status_code == 200
    assert any(item["public_id"] == public_id for item in filtered.json()["items"])

    forbidden = client.patch(f"/api/reports/{public_id}/status", json={"status": "verified"}, headers=rider_headers)
    assert forbidden.status_code == 403

    verified = client.patch(f"/api/reports/{public_id}/status", json={"status": "verified"}, headers=admin_headers)
    assert verified.status_code == 200
    assert verified.json()["status"] == "verified"

    rejected = client.patch(f"/api/reports/{public_id}/status", json={"status": "rejected"}, headers=admin_headers)
    assert rejected.status_code == 200
    hidden_from_others = client.get(f"/api/reports/{public_id}", headers=priya_headers)
    assert hidden_from_others.status_code == 404
    owner_can_see = client.get(f"/api/reports/{public_id}", headers=rider_headers)
    assert owner_can_see.status_code == 200
    others_list = client.get("/api/reports?days=365", headers=priya_headers)
    assert all(item["public_id"] != public_id for item in others_list.json()["items"])
    denied_list = client.get("/api/reports?status=rejected", headers=priya_headers)
    assert denied_list.status_code == 403


def test_near_miss_classification_and_dedupe(client, admin_headers, rider_headers):
    seg1 = get_segments(client, rider_headers)["SEG-001"]
    lat, lon = near_point(seg1, 0.0003, 0.0003)
    payload = {
        "context": "pedestrian_crossing",
        "involved_party": "pedestrian",
        "severity": "high",
        "perceived_speed_kmh": 52,
        "hour": 9,
        "lighting": "daylight",
        "description": "Pedestrian stepped onto the road near the bus stop",
        "location_text": "GST Road near Chromepet",
        "latitude": lat,
        "longitude": lon,
        "client_event_id": "test-near-miss-0001",
    }
    resp = client.post("/api/near-miss", json=payload, headers=rider_headers)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["duplicate"] is False
    classifier = body["classifier"]
    assert classifier["pattern"] in {
        "pedestrian_conflict",
        "junction_conflict",
        "speeding_conflict",
        "rural_curve_conflict",
        "mixed_traffic_conflict",
    }
    assert 0.0 < classifier["confidence"] <= 1.0
    assert abs(sum(classifier["probabilities"].values()) - 1.0) < 0.02
    assert classifier["pattern_label"]
    assert "synthetic" in classifier["disclaimer"].lower()
    nm = body["item"]
    assert nm["pattern"] == classifier["pattern"]
    assert nm["segment_id"] == seg1["id"]

    replay = client.post("/api/near-miss", json=payload, headers=rider_headers)
    assert replay.status_code == 201
    assert replay.json()["duplicate"] is True
    assert replay.json()["item"]["public_id"] == nm["public_id"]
    assert replay.json()["classifier"]["mode"] == "stored"

    listed = client.get("/api/near-miss?context=pedestrian_crossing&mine=true&days=365", headers=rider_headers)
    assert listed.status_code == 200
    assert any(item["public_id"] == nm["public_id"] for item in listed.json()["items"])

    verified = client.patch(f"/api/near-miss/{nm['public_id']}/status", json={"status": "verified"}, headers=admin_headers)
    assert verified.status_code == 200
    assert verified.json()["status"] == "verified"
    forbidden = client.patch(f"/api/near-miss/{nm['public_id']}/status", json={"status": "resolved"}, headers=rider_headers)
    assert forbidden.status_code == 403
