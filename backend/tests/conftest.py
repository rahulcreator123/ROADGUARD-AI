from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_TMP_DIR = Path(tempfile.mkdtemp(prefix="roadguard_tests_"))
os.environ["ROADGUARD_DB_URL"] = f"sqlite:///{(_TMP_DIR / 'test.db').as_posix()}"

from fastapi.testclient import TestClient  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.services.demo_service import reset_demo  # noqa: E402

DEMO_PASSWORDS = {
    "admin@roadguard.ai": "Admin@2026",
    "rider@roadguard.ai": "Rider@2026",
    "priya@roadguard.ai": "Priya@2026",
    "arjun@roadguard.ai": "Arjun@2026",
}


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def fresh_workspace(client):
    db = SessionLocal()
    try:
        reset_demo(db)
        db.commit()
    finally:
        db.close()
    yield


@pytest.fixture
def login(client):
    def _login(email: str, password: str | None = None) -> dict[str, str]:
        resp = client.post(
            "/api/auth/login",
            json={"email": email, "password": password or DEMO_PASSWORDS[email]},
        )
        assert resp.status_code == 200, resp.text
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    return _login


@pytest.fixture
def admin_headers(login):
    return login("admin@roadguard.ai")


@pytest.fixture
def rider_headers(login):
    return login("rider@roadguard.ai")


@pytest.fixture
def priya_headers(login):
    return login("priya@roadguard.ai")


@pytest.fixture
def arjun_headers(login):
    return login("arjun@roadguard.ai")


@pytest.fixture
def register_user(client):
    def _register(email: str = "newuser@example.com", password: str = "Passw0rd!23", name: str = "New User"):
        resp = client.post("/api/auth/register", json={"email": email, "password": password, "name": name})
        assert resp.status_code == 201, resp.text
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}, resp.json()

    return _register


def get_segments(client, headers) -> dict[str, dict]:
    resp = client.get("/api/risk/segments", headers=headers)
    assert resp.status_code == 200, resp.text
    return {s["code"]: s for s in resp.json()["items"]}
