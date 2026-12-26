from __future__ import annotations

from tests.conftest import get_segments
from tests.helpers import make_window, near_point, start_sim_session


def test_manual_incident_full_workflow(client, priya_headers, rider_headers, admin_headers):
    created = client.post(
        "/api/incidents",
        json={
            "description": "Two-wheeler skidded near the signal",
            "location_text": "Velachery main road",
            "latitude": 12.978,
            "longitude": 80.221,
            "mode": "two_wheeler",
            "priority": "P2",
        },
        headers=priya_headers,
    )
    assert created.status_code == 201, created.text
    incident = created.json()
    pid = incident["public_id"]
    assert pid.startswith("RG-INC-")
    assert incident["status"] == "awaiting_confirmation"
    assert incident["priority"] == "P2"
    assert incident["is_simulation"] is True
    assert incident["confirmation_required"] is True
    assert incident["confirmation_deadline"] is not None
    assert incident["events"][0]["event_type"] == "incident_created"

    early_escalate = client.post(f"/api/incidents/{pid}/escalate", json={"reason": "operator"}, headers=priya_headers)
    assert early_escalate.status_code == 409
    early_resolve = client.post(f"/api/incidents/{pid}/resolve", headers=priya_headers)
    assert early_resolve.status_code == 409
    early_advance = client.post(f"/api/incidents/{pid}/assignments/1/advance", json={"status": "accepted"}, headers=priya_headers)
    assert early_advance.status_code == 404

    confirmed = client.post(f"/api/incidents/{pid}/confirm", json={"note": "Rider confirmed"}, headers=priya_headers)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["confirmed_at"] is not None

    escalated = client.post(
        f"/api/incidents/{pid}/escalate",
        json={"reason": "operator", "note": "Start simulated dispatch"},
        headers=priya_headers,
    )
    assert escalated.status_code == 200, escalated.text
    edata = escalated.json()
    assert edata["status"] == "escalated_simulated"
    assert len(edata["assignments"]) >= 1
    assert all(a["is_simulated"] is True for a in edata["assignments"])
    assert any(a["responder_kind"] == "ambulance" for a in edata["assignments"])
    escalated_events = [e for e in edata["events"] if e["event_type"] == "escalated_simulated"]
    assert len(escalated_events) == 1
    assert "SIMULATION ONLY" in escalated_events[0]["note"]
    assert edata["events"][-1]["event_type"] == "simulated_dispatch_started"

    first = edata["assignments"][0]
    assert first["status"] == "notified"
    advanced = client.post(
        f"/api/incidents/{pid}/assignments/{first['id']}/advance",
        json={"status": "en_route", "note": "Unit moving (simulation)"},
        headers=priya_headers,
    )
    assert advanced.status_code == 200, advanced.text
    backward = client.post(
        f"/api/incidents/{pid}/assignments/{first['id']}/advance",
        json={"status": "accepted"},
        headers=priya_headers,
    )
    assert backward.status_code == 409
    missing_assignment = client.post(
        f"/api/incidents/{pid}/assignments/99999/advance",
        json={"status": "on_scene"},
        headers=priya_headers,
    )
    assert missing_assignment.status_code == 404

    resolved = client.post(f"/api/incidents/{pid}/resolve", json={"note": "Scene cleared"}, headers=priya_headers)
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"
    again = client.post(f"/api/incidents/{pid}/resolve", headers=priya_headers)
    assert again.status_code == 409

    detail = client.get(f"/api/incidents/{pid}", headers=priya_headers)
    assert detail.status_code == 200
    types = [e["event_type"] for e in detail.json()["events"]]
    assert "incident_created" in types and "confirmed" in types and "escalated_simulated" in types and "resolved" in types


def test_cancel_false_alarm_flow(client, priya_headers):
    created = client.post(
        "/api/incidents",
        json={"description": "Rider pressed SOS by mistake", "location_text": "Marina Beach Road"},
        headers=priya_headers,
    )
    assert created.status_code == 201
    pid = created.json()["public_id"]
    assert created.json()["location_source"] == "unavailable"
    cancelled = client.post(f"/api/incidents/{pid}/cancel", json={"note": "False alarm"}, headers=priya_headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled_false_alarm"
    assert cancelled.json()["false_alarm"] is True
    confirm_after = client.post(f"/api/incidents/{pid}/confirm", headers=priya_headers)
    assert confirm_after.status_code == 409


def test_incident_privacy_and_admin_scope(client, priya_headers, rider_headers, admin_headers):
    created = client.post(
        "/api/incidents",
        json={"description": "Private test incident", "location_text": "Anna Salai", "latitude": 13.0604, "longitude": 80.2496},
        headers=priya_headers,
    )
    pid = created.json()["public_id"]
    assert client.get(f"/api/incidents/{pid}", headers=rider_headers).status_code == 404
    assert client.post(f"/api/incidents/{pid}/confirm", headers=rider_headers).status_code == 404
    assert client.get(f"/api/incidents/{pid}", headers=admin_headers).status_code == 200
    admin_confirm = client.post(f"/api/incidents/{pid}/confirm", headers=admin_headers)
    assert admin_confirm.status_code == 200

    priya_list = client.get("/api/incidents?mine=true", headers=priya_headers).json()
    assert priya_list["scope"] == "mine"
    assert all(i["public_id"] != pid or True for i in priya_list["items"])
    assert any(i["public_id"] == pid for i in priya_list["items"])
    rider_list = client.get("/api/incidents?mine=true", headers=rider_headers).json()
    assert all(i["public_id"] != pid for i in rider_list["items"])
    admin_all = client.get("/api/incidents?mine=false", headers=admin_headers).json()
    assert admin_all["scope"] == "all"
    assert any(i["public_id"] == pid for i in admin_all["items"])
    rider_all_attempt = client.get("/api/incidents?mine=false", headers=rider_headers).json()
    assert rider_all_attempt["scope"] == "mine"
    assert all(i["public_id"] != pid for i in rider_all_attempt["items"])


def test_incident_map_is_privacy_rounded(client, priya_headers, admin_headers):
    created = client.post(
        "/api/incidents",
        json={
            "description": "Map privacy check",
            "location_text": "Guindy",
            "latitude": 13.006712,
            "longitude": 80.220123,
        },
        headers=priya_headers,
    )
    assert created.status_code == 201
    pid = created.json()["public_id"]
    resp = client.get("/api/incidents/map?days=30", headers=priya_headers)
    assert resp.status_code == 200
    body = resp.json()
    item = next(i for i in body["items"] if i["public_id"] == pid)
    assert item["lat"] == 13.007
    assert item["lon"] == 80.22
    assert item["lat"] != created.json()["latitude"]
    assert "simulated" in body["disclaimer"].lower()
    assert body["total"] == len(body["items"])
    admin_map = client.get("/api/incidents/map?days=30&mine=false", headers=admin_headers).json()
    assert any(i["public_id"] == pid for i in admin_map["items"])


def test_manual_incident_from_sensor_event(client, arjun_headers, rider_headers):
    session_id = start_sim_session(client, arjun_headers)
    seg6 = get_segments(client, rider_headers)["SEG-006"]
    lat, lon = near_point(seg6, 0.0001, 0.0001)
    event = client.post(
        "/api/sensors/events",
        json=make_window(session_id, "unusual_motion", 42, latitude=lat, longitude=lon),
        headers=arjun_headers,
    ).json()["event"]
    assert event["incident_id"] is None

    link_with_other_user = client.post(
        "/api/incidents",
        json={"description": "Trying to steal link", "sensor_event_id": event["public_id"]},
        headers=rider_headers,
    )
    assert link_with_other_user.status_code == 404

    created = client.post(
        "/api/incidents",
        json={"description": "I need help after that jolt", "sensor_event_id": event["public_id"], "mode": "two_wheeler"},
        headers=arjun_headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["trigger"] == "sensor_event_manual"
    assert body["sensor_event_public_id"] == event["public_id"]
    assert body["location_source"] == "window_gps"
    assert body["status"] == "awaiting_confirmation"

    duplicate_link = client.post(
        "/api/incidents",
        json={"description": "Duplicate link attempt", "sensor_event_id": event["public_id"]},
        headers=arjun_headers,
    )
    assert duplicate_link.status_code == 409
    refreshed = client.get(f"/api/sensors/events/{event['public_id']}", headers=arjun_headers).json()
    assert refreshed["incident_public_id"] == body["public_id"]
    assert refreshed["needs_confirmation"] is True


def test_seeded_incidents_present(client, rider_headers, priya_headers):
    assert client.get("/api/incidents/RG-INC-0001", headers=rider_headers).json()["status"] == "resolved"
    assert client.get("/api/incidents/RG-INC-0002", headers=rider_headers).json()["status"] == "cancelled_false_alarm"
    priya = client.get("/api/incidents/RG-INC-0003", headers=priya_headers).json()
    assert priya["status"] == "escalated_simulated"
    assert len(priya["assignments"]) >= 2
    assert any(a["responder_kind"] == "police" for a in priya["assignments"])
