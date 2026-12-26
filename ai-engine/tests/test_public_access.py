import asyncio
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.core import config
from app.core.database import get_db
from app.core.security import get_current_user
from app.main import app


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class FakeDatabase:
    def __init__(self, admin):
        self.admin = admin

    async def execute(self, _statement):
        return FakeResult(self.admin)


def test_public_mode_resolves_bootstrap_admin_without_a_session(monkeypatch):
    monkeypatch.setattr(config.settings, "AUTH_REQUIRED", False)
    admin = SimpleNamespace(
        id=UUID("55555555-5555-4555-8555-555555555555"),
        role="CLIENT_ADMIN",
        status="active",
        is_active=True,
    )

    user = asyncio.run(get_current_user(SimpleNamespace(), FakeDatabase(admin)))

    assert user is admin


def test_required_auth_mode_rejects_a_missing_session(monkeypatch):
    monkeypatch.setattr(config.settings, "AUTH_REQUIRED", True)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            get_current_user(
                SimpleNamespace(cookies={}, headers={}),
                FakeDatabase(None),
            )
        )

    assert exc.value.status_code == 401


def test_public_mode_requires_bootstrap_before_private_database_operations(monkeypatch):
    monkeypatch.setattr(config.settings, "AUTH_REQUIRED", False)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(get_current_user(SimpleNamespace(), FakeDatabase(None)))

    assert exc.value.status_code == 503
    assert "bootstrap" in exc.value.detail.lower()


def test_me_is_public_and_reports_no_session_when_auth_is_disabled(monkeypatch):
    monkeypatch.setattr(config.settings, "AUTH_REQUIRED", False)
    admin = SimpleNamespace(
        id=UUID("55555555-5555-4555-8555-555555555555"),
        role="CLIENT_ADMIN",
        status="active",
        is_active=True,
    )
    app.dependency_overrides[get_db] = lambda: FakeDatabase(admin)

    async def request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.get("/api/v1/auth/me")

    try:
        response = asyncio.run(request())
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert response.json() == {"user": None}
