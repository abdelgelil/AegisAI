import asyncio
from types import SimpleNamespace

from httpx import ASGITransport, AsyncClient

from app import main


class FakeConnection:
    async def execute(self, statement):
        if "pg_extension" in str(statement):
            return SimpleNamespace(scalar=lambda: True)
        return SimpleNamespace(scalar=lambda: 1)


class FakeConnectionContext:
    async def __aenter__(self):
        return FakeConnection()

    async def __aexit__(self, *args):
        return False


class FakeEngine:
    def connect(self):
        return FakeConnectionContext()


class FakeRedis:
    async def ping(self):
        return True


def test_healthz_checks_database_pgvector_and_redis(monkeypatch):
    monkeypatch.setattr(main, "engine", FakeEngine())
    monkeypatch.setattr(main.app.state, "redis", FakeRedis(), raising=False)

    async def request():
        async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
            return await client.get("/healthz")

    response = asyncio.run(request())
    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "database": "healthy",
        "pgvector": "healthy",
        "redis": "healthy",
    }


def test_healthz_returns_503_when_redis_is_unavailable(monkeypatch):
    class OfflineRedis:
        async def ping(self):
            raise ConnectionError("offline")

    monkeypatch.setattr(main, "engine", FakeEngine())
    monkeypatch.setattr(main.app.state, "redis", OfflineRedis(), raising=False)

    async def request():
        async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
            return await client.get("/healthz")

    response = asyncio.run(request())
    assert response.status_code == 503
