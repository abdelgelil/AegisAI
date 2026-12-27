import asyncio
import hashlib
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from app import main
from app.api.v1.endpoints import documents, llm_playground, rag
from app.core.rate_limit import enforce_email_limit, rate_limit_ip, rate_limit_user
from app.core.security import get_current_user
from app.core.database import get_db


class FakePipe:
    def __init__(self, store):
        self.store = store
        self.key = None

    def incr(self, key):
        self.key = key
        self.store[key] = self.store.get(key, 0) + 1

    def expire(self, *args, **kwargs):
        pass

    def ttl(self, *args, **kwargs):
        pass

    async def execute(self):
        return [self.store[self.key], True, 30]


class FakeRedis:
    def __init__(self):
        self.store = {}

    def pipeline(self):
        return FakePipe(self.store)


class BrokenRedis:
    def pipeline(self):
        raise ConnectionError("redis is down")


def make_request(redis, ip="1.2.3.4"):
    app = SimpleNamespace(state=SimpleNamespace(redis=redis))
    return SimpleNamespace(app=app, client=SimpleNamespace(host=ip))


def test_ip_limit_blocks_after_limit_with_retry_after():
    dep = rate_limit_ip("t", 3)
    request = make_request(FakeRedis())

    async def run():
        for _ in range(3):
            await dep(request)
        await dep(request)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(run())
    assert exc.value.status_code == 429
    assert exc.value.headers["Retry-After"] == "30"


def test_ip_limit_is_per_ip():
    dep = rate_limit_ip("t", 1)
    redis = FakeRedis()

    async def run():
        await dep(make_request(redis, "1.1.1.1"))
        await dep(make_request(redis, "2.2.2.2"))

    asyncio.run(run())


def test_user_limit_is_per_user():
    dep = rate_limit_user("t", 1)
    redis = FakeRedis()
    request = make_request(redis)
    alice = SimpleNamespace(id="alice")
    bob = SimpleNamespace(id="bob")

    async def run():
        await dep(request, alice)
        await dep(request, bob)
        await dep(request, alice)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(run())
    assert exc.value.status_code == 429


def test_email_limit_ignores_case_and_never_stores_the_email():
    redis = FakeRedis()
    request = make_request(redis)

    async def run():
        await enforce_email_limit(request, "login", "Bob@Example.com", 2)
        await enforce_email_limit(request, "login", " bob@example.com ", 2)
        await enforce_email_limit(request, "login", "BOB@EXAMPLE.COM", 2)

    with pytest.raises(HTTPException):
        asyncio.run(run())
    assert len(redis.store) == 1
    assert all("@" not in key and "bob" not in key.lower() for key in redis.store)


def test_fails_open_without_redis():
    dep = rate_limit_ip("t", 1)
    request = make_request(None)
    asyncio.run(dep(request))
    asyncio.run(dep(request))


def test_fails_open_when_redis_errors():
    dep = rate_limit_ip("t", 1)
    request = make_request(BrokenRedis())
    asyncio.run(dep(request))
    asyncio.run(dep(request))


def test_can_be_disabled_with_env(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    dep = rate_limit_ip("t", 1)
    request = make_request(FakeRedis())

    async def run():
        for _ in range(5):
            await dep(request)

    asyncio.run(run())


def test_user_limit_works_through_fastapi_and_runs_auth_once():
    calls = {"auth": 0}
    app = FastAPI()
    app.state.redis = FakeRedis()

    async def fake_user():
        calls["auth"] += 1
        return SimpleNamespace(id="u1")

    app.dependency_overrides[get_current_user] = fake_user

    @app.get("/x", dependencies=[Depends(rate_limit_user("x", 2))])
    async def x(current_user=Depends(get_current_user)):
        return {"ok": True}

    async def request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return [await client.get("/x") for _ in range(3)]

    first, second, third = asyncio.run(request())
    assert (first.status_code, second.status_code, third.status_code) == (200, 200, 429)
    assert "retry-after" in third.headers
    assert calls["auth"] == 3  # once per request, not twice


def test_login_is_limited_before_touching_the_database(monkeypatch):
    redis = FakeRedis()
    monkeypatch.setattr(main.app.state, "redis", redis, raising=False)
    digest = hashlib.sha256(b"victim@example.com").hexdigest()[:32]
    redis.store[f"rl:login:email:{digest}"] = 10  # already at the limit

    async def no_db():
        yield SimpleNamespace()

    main.app.dependency_overrides[get_db] = no_db
    try:
        async def request():
            async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
                return await client.post(
                    "/api/v1/auth/login",
                    json={"email": "Victim@Example.com", "password": "whatever"},
                )

        response = asyncio.run(request())
    finally:
        main.app.dependency_overrides.pop(get_db, None)
    assert response.status_code == 429


@pytest.mark.parametrize(
    "router, path",
    [
        (rag.router, "/query"),
        (documents.router, "/upload"),
        (llm_playground.execution_router, "/llm/execute"),
        (llm_playground.execution_router, "/llm/validate-key"),
        (llm_playground.router, "/prompt"),
    ],
)
def test_expensive_routes_carry_a_rate_limit(router, path):
    routes = [r for r in router.routes if getattr(r, "path", None) == path and "POST" in r.methods]
    assert routes, f"route {path} not found"
    names = [getattr(d.dependency, "__qualname__", "") for d in routes[0].dependencies]
    assert any(name.startswith("rate_limit_") for name in names), names
