"""Shared request fixtures for tests that exercise authenticated route dependencies."""

from types import SimpleNamespace
from uuid import UUID

import pytest

from app.api.v1.endpoints import rag as rag_endpoint
from app.core.security import get_current_user
from app.main import app


TEST_USER = SimpleNamespace(
    id=UUID("99999999-9999-4999-8999-999999999999"),
    email="tester@example.com",
    is_active=True,
    status="active",
    role="CLIENT_ADMIN",
)


@pytest.fixture(autouse=True)
def signed_in_test_user(monkeypatch):
    """Give legacy route tests a fake user without connecting to auth storage."""
    async def fake_current_user():
        return TEST_USER

    async def fake_owned_project(_db, project_id, owner_id):
        return SimpleNamespace(id=project_id, owner_id=owner_id)

    async def fake_project(_db, project_id):
        return SimpleNamespace(id=project_id)

    app.dependency_overrides[get_current_user] = fake_current_user
    monkeypatch.setattr(rag_endpoint, "get_owned_project", fake_owned_project)
    monkeypatch.setattr(rag_endpoint, "get_project", fake_project)
    yield TEST_USER
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def public_rag_project(monkeypatch):
    """Provide an existing project for public-mode RAG endpoint tests."""
    app.dependency_overrides[get_current_user] = lambda: TEST_USER

    async def existing_project(_db, project_id):
        return SimpleNamespace(id=project_id)

    monkeypatch.setattr(rag_endpoint, "get_project", existing_project)
    yield existing_project
    app.dependency_overrides.pop(get_current_user, None)
