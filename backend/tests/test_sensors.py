from __future__ import annotations

from tests.conftest import get_segments
from tests.helpers import make_window, near_point, start_sim_session


def _start_sim(client, headers, mode: str = "two_wheeler") -> str:
    return start_sim_session(client, headers, mode=mode)


def test_live_session_requires_consent(client, login, arjun_headers, rider_headers, register_user):
    blocked = client.post("/api/sensors/sessions", json={"mode": "two_wheeler", "source": "live"}, headers=arjun_headers)
    assert blocked.status_code == 403
    assert "consent" in blocked.json()["detail"].lower()

    # Seeded rider has consent + ack -> live session allowed.
    allowed = client.post("/api/sensors/sessions", json={"mode": "two_wheeler", "source": "live"}, headers=rider_headers)
    assert allowed.status_code == 201
    assert allowed.json()["source"] == "live"

    headers, _ = register_user("consent@example.com")
    denied_alone = client.patch("/api/users/me/settings", json={"sensor_monitoring_consent": True}, headers=headers)
    assert denied_alone.status_code == 400
    granted = client.patch(
        "/api/users/me/settings",
        json={"sensor_monitoring_consent": True, "location_permission_ack": True},
        headers=headers,
    )
    assert granted.status_code == 200
    assert client.post("/api/sensors/sessions", json={"mode": "car", "source": "live"}, headers=headers).status_code == 201


def test_live_gps_requires_location_ack(client, register_user):
    headers, _ = register_user("ack@example.com")
    client.patch(
        "/api/users/me/settings",
        json={"sensor_monitoring_consent": True, "location_permission_ack": True},
        headers=headers,
    )
    client.patch("/api/users/me/settings", json={"location_permission_ack": False}, headers=headers)
    session_id = client.post(
        "/api/sensors/sessions", json={"mode": "two_wheeler", "source": "live"}, headers=headers
    ).json()["session_id"]

    with_gps = make_window(session_id, "normal", 1, latitude=12.95, longitude=80.09, source="live")
    blocked = client.post("/api/sensors/events", json=with_gps, headers=headers)
    assert blocked.status_code == 403
    assert "location" in blocked.json()["detail"].lower()

    without_gps = make_window(session_id, "normal", 1, source="live")
    ok = client.post("/api/sensors/events", json=without_gps, headers=headers)
    assert ok.status_code == 201, ok.text
    event = ok.json()["event"]
    assert event["gps_available"] is False
    assert event["location_source"] == "unavailable"


def test_unusual_motion_requires_confirmation_without_incident(client, arjun_headers, rider_headers):
    seg2 = get_segments(client, rider_headers)["SEG-002"]
    lat, lon = near_point(seg2, 0.0002, 0.0001)
    session_id = _start_sim(client, arjun_headers)
    payload = make_window(session_id, "unusual_motion", 42, latitude=lat, longitude=lon, client_event_id="test-unusual-0001")
    resp = client.post("/api/sensors/events", json=payload, headers=arjun_headers)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    event = body["event"]
    assert event["classification"] == "impact_strong"
    assert abs(event["suspicion_score"] - 0.32) < 0.02
    assert event["needs_confirmation"] is True
    assert body["incident"] is None
    assert body["alert"]["level"] == "warning"
    assert body["alert"]["requires_confirmation"] is True
    assert "112" in body["alert"]["message"]
    assert body["alert"]["call_emergency_number"] == "112"

    replay = client.post("/api/sensors/events", json=payload, headers=arjun_headers)
    assert replay.status_code == 201
    assert replay.json()["duplicate"] is True
    assert replay.json()["event"]["public_id"] == event["public_id"]


def test_crash_window_creates_incident_and_false_alarm_suppresses_next(client, arjun_headers, rider_headers):
    seg8 = get_segments(client, rider_headers)["SEG-008"]
    lat, lon = near_point(seg8, 0.0003, -0.0001)
    session_id = _start_sim(client, arjun_headers)
    payload = make_window(session_id, "crash_impact", 42, latitude=lat, longitude=lon, client_event_id="test-crash-0001")
    resp = client.post("/api/sensors/events", json=payload, headers=arjun_headers)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    event = body["event"]
    incident = body["incident"]
    assert event["classification"] == "impact_strong"
    assert event["suspicion_score"] >= 0.9
    assert event["needs_confirmation"] is True
    assert incident is not None
    assert incident["status"] == "awaiting_confirmation"
    assert incident["priority"] == "P1"
    assert incident["trigger"] == "sensor_fusion"
    assert incident["is_simulation"] is True
    assert incident["sensor_event_public_id"] == event["public_id"]
    assert body["alert"]["level"] == "danger"
    assert body["alert"]["incident_public_id"] == incident["public_id"]

    notifications = client.get("/api/notifications", headers=arjun_headers)
    assert any(n["type"] == "incident_confirmation" for n in notifications.json()["items"])

    cancel = client.post(f"/api/incidents/{incident['public_id']}/cancel", json={"note": "Phone fell; I am safe"}, headers=arjun_headers)
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled_false_alarm"

    follow_up = make_window(session_id, "crash_impact", 43, latitude=lat, longitude=lon, client_event_id="test-crash-0002")
    suppressed = client.post("/api/sensors/events", json=follow_up, headers=arjun_headers)
    assert suppressed.status_code == 201, suppressed.text
    sbody = suppressed.json()
    assert sbody["incident"] is None
    assert sbody["event"]["needs_confirmation"] is False
    assert sbody["event"]["explanation"]["suppressed_by_recent_false_alarm"] is True
    assert sbody["alert"] is not None and sbody["alert"]["requires_confirmation"] is False


def test_feedback_safe_false_alarm_sets_suppression_and_access_control(client, arjun_headers, rider_headers, priya_headers):
    seg6 = get_segments(client, rider_headers)["SEG-006"]
    lat, lon = near_point(seg6, 0.0001, 0.0001)
    session_id = _start_sim(client, arjun_headers)
    payload = make_window(session_id, "device_drop", 42, latitude=lat, longitude=lon)
    event = client.post("/api/sensors/events", json=payload, headers=arjun_headers).json()["event"]
    assert event["suspicion_score"] <= 0.30

    other = client.get(f"/api/sensors/events/{event['public_id']}", headers=rider_headers)
    assert other.status_code == 404
    admin_view = client.get(f"/api/sensors/events/{event['public_id']}", headers=rider_headers)
    assert admin_view.status_code == 404

    fb = client.post(
        f"/api/sensors/events/{event['public_id']}/feedback",
        json={"feedback": "safe_false_alarm"},
        headers=arjun_headers,
    )
    assert fb.status_code == 200
    assert fb.json()["user_feedback"] == "safe_false_alarm"
    assert fb.json()["explanation"]["user_feedback"] == "safe_false_alarm"

    other_fb = client.post(
        f"/api/sensors/events/{event['public_id']}/feedback",
        json={"feedback": "dismissed"},
        headers=priya_headers,
    )
    assert other_fb.status_code == 404

    session = client.get(f"/api/sensors/sessions/{session_id}", headers=arjun_headers).json()
    assert session["window_count"] == 1

    crash = make_window(session_id, "crash_impact", 42, latitude=lat, longitude=lon)
    after = client.post("/api/sensors/events", json=crash, headers=arjun_headers).json()
    assert after["incident"] is None
    assert after["event"]["explanation"]["suppressed_by_recent_false_alarm"] is True


def test_sessions_lifecycle_listing_and_ended_session(client, arjun_headers, rider_headers):
    session_id = _start_sim(client, arjun_headers, mode="car")
    stopped = client.post(f"/api/sensors/sessions/{session_id}/stop", headers=arjun_headers)
    assert stopped.status_code == 200
    assert stopped.json()["session"]["status"] == "ended"
    assert stopped.json()["summary"]["mode"] == "car"

    ended_payload = make_window(session_id, "normal", 1, latitude=12.95, longitude=80.09)
    ended = client.post("/api/sensors/events", json=ended_payload, headers=arjun_headers)
    assert ended.status_code == 409

    listed = client.get("/api/sensors/sessions?mine=true", headers=arjun_headers)
    assert listed.status_code == 200
    assert any(s["session_id"] == session_id for s in listed.json()["items"])
    not_mine = client.get(f"/api/sensors/sessions/{session_id}", headers=rider_headers)
    assert not_mine.status_code == 404


def test_last_known_position_fallback(client, arjun_headers, rider_headers):
    seg6 = get_segments(client, rider_headers)["SEG-006"]
    lat, lon = near_point(seg6, 0.0001, 0.0001)
    session_id = _start_sim(client, arjun_headers)
    first = make_window(session_id, "normal", 3, latitude=lat, longitude=lon)
    assert client.post("/api/sensors/events", json=first, headers=arjun_headers).status_code == 201
    second = make_window(session_id, "pothole_jolt", 2)  # no GPS
    resp = client.post("/api/sensors/events", json=second, headers=arjun_headers)
    assert resp.status_code == 201, resp.text
    event = resp.json()["event"]
    assert event["location_source"] == "last_known_session_position"
    assert event["gps_available"] is False
    assert event["latitude"] == lat and event["longitude"] == lon
