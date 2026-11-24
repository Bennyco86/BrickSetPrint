"""The desktop app needs no login from this computer; other computers (or AUTH_REQUIRED) still do."""
from fastapi.testclient import TestClient

from backend.config import settings
from backend.main import app


def test_this_computer_needs_no_login(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", False)
    local = TestClient(app, client=("127.0.0.1", 5000))
    response = local.get("/api/verify")
    assert response.status_code == 200 and response.json()["login_required"] is False
    assert TestClient(app).get("/api/verify").status_code == 401          # not from this computer


def test_login_can_be_switched_back_on(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    assert TestClient(app, client=("127.0.0.1", 5000)).get("/api/verify").status_code == 401
