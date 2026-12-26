from __future__ import annotations


def test_health_is_public(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["models_available"] is True
    assert "112" in body["simulation_notice"]


def test_demo_accounts_listing(client):
    resp = client.get("/api/demo/accounts")
    assert resp.status_code == 200
    accounts = resp.json()["accounts"]
    assert {a["email"] for a in accounts} == {
        "admin@roadguard.ai",
        "rider@roadguard.ai",
        "priya@roadguard.ai",
        "arjun@roadguard.ai",
    }
    assert all(a["password"] for a in accounts)


def test_openapi_docs_available(client):
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 200


def test_register_login_and_duplicate(client):
    payload = {"email": "Tester@Example.com", "name": "  Test   User ", "password": "StrongPass1"}
    resp = client.post("/api/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["user"]["email"] == "tester@example.com"
    assert body["user"]["name"] == "Test User"
    assert body["user"]["role"] == "user"
    headers = {"Authorization": f"Bearer {body['access_token']}"}

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["settings"]["sensor_monitoring_consent"] is False

    dup = client.post("/api/auth/register", json=payload)
    assert dup.status_code == 409

    bad_login = client.post("/api/auth/login", json={"email": "tester@example.com", "password": "wrong"})
    assert bad_login.status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_register_validation(client):
    weak = client.post("/api/auth/register", json={"email": "a@b.co", "name": "Valid Name", "password": "onlyletters"})
    assert weak.status_code == 422
    bad_email = client.post("/api/auth/register", json={"email": "not-an-email", "name": "Valid Name", "password": "Passw0rd"})
    assert bad_email.status_code == 422


def test_settings_consent_requires_location_ack(client, register_user):
    headers, _ = register_user()
    resp = client.patch("/api/users/me/settings", json={"sensor_monitoring_consent": True}, headers=headers)
    assert resp.status_code == 400
    both = client.patch(
        "/api/users/me/settings",
        json={"sensor_monitoring_consent": True, "location_permission_ack": True, "share_reports_anonymously": True},
        headers=headers,
    )
    assert both.status_code == 200
    assert both.json()["sensor_monitoring_consent"] is True
    assert both.json()["location_permission_ack"] is True
    only_ack = client.patch("/api/users/me/settings", json={"location_permission_ack": False}, headers=headers)
    assert only_ack.status_code == 200
    assert only_ack.json()["sensor_monitoring_consent"] is True
    assert only_ack.json()["location_permission_ack"] is False


def test_profile_update(client, rider_headers):
    resp = client.patch("/api/users/me", json={"name": "Meera  R."}, headers=rider_headers)
    assert resp.status_code == 200
    assert resp.json()["user"]["name"] == "Meera R."
    too_short = client.patch("/api/users/me", json={"name": " "}, headers=rider_headers)
    assert too_short.status_code == 422


def test_contacts_crud_and_isolation(client, rider_headers, priya_headers):
    initial = client.get("/api/users/me/contacts", headers=rider_headers)
    assert initial.status_code == 200
    assert len(initial.json()) == 2
    created = client.post(
        "/api/users/me/contacts",
        json={"name": "Anita Friend", "phone": "+91 98400-55555", "relation": "Friend", "notify_on_incident": False},
        headers=rider_headers,
    )
    assert created.status_code == 201, created.text
    contact_id = created.json()["id"]
    assert created.json()["notify_on_incident"] is False

    bad_phone = client.post(
        "/api/users/me/contacts",
        json={"name": "Bad Phone", "phone": "abc", "relation": "Friend"},
        headers=rider_headers,
    )
    assert bad_phone.status_code == 422

    stolen = client.delete(f"/api/users/me/contacts/{contact_id}", headers=priya_headers)
    assert stolen.status_code == 404
    deleted = client.delete(f"/api/users/me/contacts/{contact_id}", headers=rider_headers)
    assert deleted.status_code == 200
    assert client.delete(f"/api/users/me/contacts/{contact_id}", headers=rider_headers).status_code == 404


def test_contacts_limit(client, rider_headers):
    for i in range(8):
        resp = client.post(
            "/api/users/me/contacts",
            json={"name": f"Contact {i}", "phone": "+919840000000", "relation": "Friend"},
            headers=rider_headers,
        )
        assert resp.status_code == 201, resp.text
    overflow = client.post(
        "/api/users/me/contacts",
        json={"name": "Contact Extra", "phone": "+919840000001", "relation": "Friend"},
        headers=rider_headers,
    )
    assert overflow.status_code == 400


def test_export_contains_own_data_only(client, rider_headers, priya_headers):
    resp = client.get("/api/users/me/export", headers=rider_headers)
    assert resp.status_code == 200
    assert "attachment" in resp.headers["content-disposition"]
    body = resp.json()
    assert body["user"]["email"] == "rider@roadguard.ai"
    assert len(body["emergency_contacts"]) == 2
    assert len(body["incidents"]) >= 1
    assert all(inc["public_id"].startswith("RG-INC-") for inc in body["incidents"])
    priya = client.get("/api/users/me/export", headers=priya_headers).json()
    assert priya["user"]["email"] == "priya@roadguard.ai"
    assert len(priya["emergency_contacts"]) == 1


def test_delete_account_and_last_admin_guard(client, admin_headers, register_user):
    headers, body = register_user("delete-me@example.com")
    wrong = client.request("DELETE", "/api/users/me", json={"password": "wrong"}, headers=headers)
    assert wrong.status_code == 401
    ok = client.request("DELETE", "/api/users/me", json={"password": "Passw0rd!23"}, headers=headers)
    assert ok.status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    blocked = client.request("DELETE", "/api/users/me", json={"password": "Admin@2026"}, headers=admin_headers)
    assert blocked.status_code == 400


def test_spa_and_unknown_api_paths(client):
    root = client.get("/")
    assert root.status_code == 200
    content_type = root.headers.get("content-type", "")
    if "application/json" in content_type:
        assert root.json()["app"] == "ROADGUARD AI"
    else:
        assert "ROADGUARD" in root.text.upper()
    assert client.get("/map").status_code in (200, 404)
    missing = client.get("/api/definitely-not-a-route")
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/json")
