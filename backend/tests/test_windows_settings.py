"""Private key persistence and actual path display for the native Windows port."""
import os
from pathlib import Path
from unittest.mock import Mock

import pytest
from dotenv import dotenv_values
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.api.routes import settings as settings_routes
from backend.auth import get_current_user
from backend.config import settings
from backend.database import AppSettings


@pytest.fixture
def local_key_route(tmp_path, monkeypatch):
    environment_file = tmp_path / ".env"
    environment_file.write_text("OTHER_SETTING=preserved\nREBRICKABLE_API_KEY='test-before'\n", encoding="utf-8")
    monkeypatch.setattr(settings_routes, "API_KEY_ENV_FILE", environment_file)
    monkeypatch.setattr(settings, "rebrickable_api_key", "test-before")
    monkeypatch.setenv("REBRICKABLE_API_KEY", "test-before")
    app = FastAPI()
    app.include_router(settings_routes.router, prefix="/api")
    return app, environment_file


@pytest.mark.asyncio
async def test_api_key_requires_authentication(local_key_route):
    app, environment_file = local_key_route
    original = environment_file.read_text(encoding="utf-8")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/settings/api-key", json={"api_key": "test-after"})
    assert response.status_code in (401, 403)
    assert environment_file.read_text(encoding="utf-8") == original


@pytest.mark.asyncio
async def test_api_key_persists_privately_and_preserves_settings(local_key_route, caplog):
    app, environment_file = local_key_route
    app.dependency_overrides[get_current_user] = lambda: "test-user"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/settings/api-key", json={"api_key": "  test-after  "})
    assert response.status_code == 200
    assert response.json() == {"message": "API key saved locally", "success": True}
    assert dotenv_values(environment_file)["REBRICKABLE_API_KEY"] == "test-after"
    assert dotenv_values(environment_file)["OTHER_SETTING"] == "preserved"
    assert settings.rebrickable_api_key == "test-after"
    assert os.environ["REBRICKABLE_API_KEY"] == "test-after"
    assert "test-after" not in response.text
    assert "test-after" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid_key", ["", "  ", "line1\nline2", "has space", "has\x00null"])
async def test_invalid_key_does_not_change_local_file(local_key_route, invalid_key):
    app, environment_file = local_key_route
    app.dependency_overrides[get_current_user] = lambda: "test-user"
    original = environment_file.read_text(encoding="utf-8")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/settings/api-key", json={"api_key": invalid_key})
    assert response.status_code == 400
    assert environment_file.read_text(encoding="utf-8") == original


@pytest.mark.asyncio
async def test_persistence_error_does_not_expose_key_or_change_runtime(local_key_route, monkeypatch, caplog):
    app, _ = local_key_route
    app.dependency_overrides[get_current_user] = lambda: "test-user"

    def fail_save(*args, **kwargs):
        raise OSError("test-after-sensitive")

    monkeypatch.setattr(settings_routes, "set_key", fail_save)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/settings/api-key", json={"api_key": "test-after-sensitive"})
    assert response.status_code == 500
    assert settings.rebrickable_api_key == "test-before"
    assert "test-after-sensitive" not in response.text
    assert "test-after-sensitive" not in caplog.text


@pytest.mark.asyncio
async def test_settings_paths_match_configuration_with_and_without_database_row(tmp_path, monkeypatch):
    expected = {}
    for field in ("ldraw_library_path", "cache_dir", "database_path", "output_dir"):
        value = tmp_path / field
        monkeypatch.setattr(settings, field, value)
        expected[field] = str(value.resolve())
    db = Mock()
    db.query.return_value.filter.return_value.first.return_value = None
    default_response = await settings_routes.get_settings(db=db, current_user="test-user")
    row_response = settings_routes._row_to_response(AppSettings())
    for response in (default_response, row_response):
        payload = response.model_dump()
        assert all(payload[field] == value for field, value in expected.items())
        assert "rebrickable_api_key" not in payload
