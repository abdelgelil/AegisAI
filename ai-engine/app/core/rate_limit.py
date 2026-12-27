"""Redis-backed request limits.

Three keys, because the client IP is not enough behind Docker (every caller
arrives from the same gateway address):

* ``rate_limit_user``       signed-in routes, one bucket per user id
* ``enforce_email_limit``   login, signup, bootstrap, one bucket per email (hashed)
* ``rate_limit_ip``         routes with no login, one bucket per client IP

Fixed one-minute window by default. If Redis is missing or fails the request is
allowed and a warning is logged (fail open). Set RATE_LIMIT_ENABLED=false to turn
every limit off, for example during bulk evaluation runs.
"""
import hashlib
import logging
import os

from fastapi import Depends, HTTPException, Request, status

from app.core.security import get_current_user
from app.models.auth import UserModel

logger = logging.getLogger(__name__)


def _enabled() -> bool:
    return os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}


async def _hit(request: Request, bucket: str, limit: int, window: int) -> None:
    if not _enabled():
        return
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return
    key = f"rl:{bucket}"
    try:
        pipe = redis.pipeline()
        pipe.incr(key)
        pipe.expire(key, window, nx=True)
        pipe.ttl(key)
        current, _, ttl = await pipe.execute()
    except Exception:
        logger.warning("Rate limiter unavailable; allowing the request.")
        return
    if current > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Try again shortly.",
            headers={"Retry-After": str(max(int(ttl), 1))},
        )


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def rate_limit_ip(name: str, limit: int, window: int = 60):
    """Dependency for routes with no login. Per client IP."""

    async def dependency(request: Request) -> None:
        await _hit(request, f"{name}:ip:{_client_ip(request)}", limit, window)

    return dependency


def rate_limit_user(name: str, limit: int, window: int = 60):
    """Dependency for signed-in routes. Per user id."""

    async def dependency(
        request: Request,
        current_user: UserModel = Depends(get_current_user),
    ) -> None:
        await _hit(request, f"{name}:user:{current_user.id}", limit, window)

    return dependency


async def enforce_email_limit(
    request: Request, name: str, email: str, limit: int, window: int = 60
) -> None:
    """Call inside a handler once the body is parsed. The email is hashed, never stored."""
    digest = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:32]
    await _hit(request, f"{name}:email:{digest}", limit, window)
