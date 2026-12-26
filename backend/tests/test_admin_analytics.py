from __future__ import annotations


def test_admin_user_management_guards(client, admin_headers, rider_headers, register_user):
    listed = client.get("/api/admin/users", headers=admin_headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 4
    admin_id = next(u["id"] for u in listed.json()["items"] if u["email"] == "admin@roadguard.ai")

    self_demote = client.patch(f"/api/admin/users/{admin_id}", json={"role": "user"}, headers=admin_headers)
    assert self_demote.status_code == 400
    self_deactivate = client.patch(f"/api/admin/users/{admin_id}", json={"is_active": False}, headers=admin_headers)
    assert self_deactivate.status_code == 400

    forbidden = client.get("/api/admin/users", headers=rider_headers)
    assert forbidden.status_code == 403

    registered_headers, registered = register_user("promote@example.com")
    user_id = registered["user"]["id"]
    promoted = client.patch(f"/api/admin/users/{user_id}", json={"role": "admin"}, headers=admin_headers)
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"

    # New admin can now act as admin; deactivating a normal user blocks their token.
    deactivated = client.patch(f"/api/admin/users/{user_id}", json={"role": "user", "is_active": False}, headers=admin_headers)
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    login_blocked = client.post("/api/auth/login", json={"email": "promote@example.com", "password": "Passw0rd!23"})
    assert login_blocked.status_code == 403
    me_blocked = client.get("/api/auth/me", headers=registered_headers)
    assert me_blocked.status_code == 401

    search = client.get("/api/admin/users?search=rider", headers=admin_headers)
    assert search.status_code == 200
    assert search.json()["total"] == 1
    assert search.json()["items"][0]["email"] == "rider@roadguard.ai"
    assert client.patch("/api/admin/users/999999", json={"role": "user"}, headers=admin_headers).status_code == 404


def test_audit_logs_capture_actions(client, admin_headers, rider_headers):
    client.post("/api/risk/recompute", headers=admin_headers)
    resp = client.get("/api/admin/audit?limit=50", headers=admin_headers)
    assert resp.status_code == 200
    actions = {item["action"] for item in resp.json()["items"]}
    assert "risk.recompute" in actions
    filtered = client.get("/api/admin/audit?action=auth.login", headers=admin_headers)
    assert filtered.status_code == 200
    assert all(item["action"] == "auth.login" for item in filtered.json()["items"])
    assert client.get("/api/admin/audit", headers=rider_headers).status_code == 403


def test_system_and_ml_registry(client, admin_headers, rider_headers):
    system = client.get("/api/admin/system", headers=admin_headers)
    assert system.status_code == 200
    body = system.json()
    counts = body["counts"]
    assert counts["users"] == 4
    assert counts["segments"] == 12
    assert counts["hazards"] == 44
    assert counts["near_misses"] == 16
    assert counts["incidents"] == 3
    assert counts["responders"] == 7
    assert body["models"]["available"] is True
    assert "simulated" in body["simulation_notice"].lower()
    assert client.get("/api/admin/system", headers=rider_headers).status_code == 403

    ml = client.get("/api/admin/ml", headers=admin_headers)
    assert ml.status_code == 200
    data = ml.json()
    assert data["artifacts_present"] is True
    models = data["registry"]["models"]
    assert {"risk", "near_miss", "motion_anomaly", "suspicion"} <= set(models.keys())
    assert models["risk"]["metrics"]["roc_auc"] > 0.75
    assert models["suspicion"]["metrics"]["roc_auc"] > 0.85
    assert "synthetic" in data["notice"].lower()
    assert client.get("/api/admin/ml", headers=rider_headers).status_code == 403


def test_analytics_scopes_and_content(client, admin_headers, rider_headers):
    assert client.get("/api/analytics/overview", headers=rider_headers).status_code == 403
    assert client.get("/api/analytics/reports", headers=rider_headers).status_code == 403

    overview = client.get("/api/analytics/overview", headers=admin_headers)
    assert overview.status_code == 200
    body = overview.json()
    assert body["risk"]["summary"]["segment_count"] == 12
    assert body["reports"]["hazards"]["total"] == 44
    assert body["reports"]["near_misses"]["total"] == 16
    assert body["incidents"]["total"] == 3
    assert body["incidents"]["by_status"]["escalated_simulated"] == 1
    assert body["sensors"]["sessions_total"] == 3
    assert len(body["incidents"]["daily_14d"]) == 14
    assert body["hotspots"]["count"] >= 1

    reports = client.get("/api/analytics/reports?days=14", headers=admin_headers)
    assert reports.status_code == 200
    rbody = reports.json()
    assert len(rbody["daily"]) == 14
    assert rbody["hazards"]["by_type"]["pothole"] >= 1
    assert rbody["moderation"]["hazards_verified"] >= 1
    assert rbody["data_source"]

    rider = client.get("/api/analytics/rider", headers=rider_headers)
    assert rider.status_code == 200
    rdata = rider.json()
    assert rdata["user"]["email"] == "rider@roadguard.ai"
    assert rdata["incidents"]["total"] >= 2
    assert rdata["sensors"]["sessions_total"] == 2
    assert rdata["sensors"]["events_last_30d"] >= 5
    assert rdata["emergency_contacts"] == 2
    assert rdata["safety_settings"]["sensor_monitoring_consent"] is True


def test_exports_json_and_csv(client, admin_headers, rider_headers):
    assert client.get("/api/analytics/export", headers=rider_headers).status_code == 403
    for dataset in ("summary", "hazards", "near_misses", "incidents", "risk"):
        as_json = client.get(f"/api/analytics/export?dataset={dataset}&format=json", headers=admin_headers)
        assert as_json.status_code == 200, as_json.text
        assert "attachment" in as_json.headers["content-disposition"]
        body = as_json.json()
        assert body["dataset"] == dataset
        assert body["columns"] and body["rows"]
        as_csv = client.get(f"/api/analytics/export?dataset={dataset}&format=csv", headers=admin_headers)
        assert as_csv.status_code == 200
        assert as_csv.headers["content-type"].startswith("text/csv")
        lines = as_csv.text.strip().splitlines()
        assert len(lines) == len(body["rows"]) + 1
        assert lines[0].split(",")[0] == body["columns"][0]
    risk_csv = client.get("/api/analytics/export?dataset=risk&format=csv", headers=admin_headers).text
    assert "SEG-001" in risk_csv
    bad = client.get("/api/analytics/export?dataset=unknown", headers=admin_headers)
    assert bad.status_code == 422
