"""Shared test setup.

Since the auth work (Dec 17) the RAG endpoint requires a signed-in user and
checks project ownership. Tests that call it with a fake database get a fake
active user and skip the ownership lookup, so they keep testing the RAG and
security pipeline rather than failing with 401. Tests that need real auth
behavior can override these again inside the test.
"""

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
    role="end_user",
)


@pytest.fixture(autouse=True)
def signed_in_test_user(monkeypatch):
    async def fake_current_user():
        return TEST_USER

    async def fake_owned_project(db, project_id, owner_id):
        return SimpleNamespace(id=project_id, owner_id=owner_id)

    app.dependency_overrides[get_current_user] = fake_current_user
    monkeypatch.setattr(rag_endpoint, "get_owned_project", fake_owned_project)
    yield TEST_USER
    app.dependency_overrides.pop(get_current_user, None)
