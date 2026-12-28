"""Routes that expose project data or spend model time must require a session."""

import asyncio
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.core import config
from app.core.database import get_db
from app.core.security import get_current_user
from app.main import app

ROUTES = [
    ("GET", f"/api/v1/documents/?projectId={uuid.uuid4()}", None),
    ("GET", "/api/v1/audit/logs", None),
    ("POST", "/api/v1/llm/execute", {"prompt": "hi", "mode": "local", "model": "m"}),
    ("POST", "/api/v1/llm/validate-key", {"provider": "openai", "model": "m", "api_key": "k"}),
    ("POST", "/api/v1/llm-playground/prompt", {"prompt": "hi", "projectId": str(uuid.uuid4())}),
]


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_route_rejects_anonymous_requests(monkeypatch, method, path, body):
    monkeypatch.setattr(config.settings, "AUTH_REQUIRED", True)
    monkeypatch.delitem(app.dependency_overrides, get_current_user, raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: None)

    async def request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(method, path, json=body)

    assert asyncio.run(request()).status_code == 401
