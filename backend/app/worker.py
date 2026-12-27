"""Celery worker for metadata-only background audit writes."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from celery import Celery
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import normalize_database_url
from app.models.audit import AuditLog


celery_app = Celery(
    "aegis_ai",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)
celery_app.conf.update(
    accept_content=["json"],
    task_serializer="json",
    result_serializer="json",
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    result_expires=3600,
)


def _safe_audit_fields(event: dict[str, Any]) -> dict[str, Any]:
    """Whitelist metadata columns; prompt, context, keys, and unknown fields are dropped."""
    allowed = {
        "request_id", "requested_mode", "enforced_mode", "auto_rerouted",
        "threat_category", "model_used", "provider_used", "faithfulness_score", "latency_ms",
    }
    safe = {key: value for key, value in event.items() if key in allowed}
    safe["request_id"] = str(uuid.UUID(str(safe["request_id"])))
    for key, minimum, maximum in (("faithfulness_score", 0.0, 1.0), ("latency_ms", 0.0, None)):
        if safe.get(key) is not None:
            number = float(safe[key])
            if number < minimum or (maximum is not None and number > maximum):
                raise ValueError(f"invalid audit metadata: {key}")
            safe[key] = number
    return safe


async def _persist_audit_metadata(event: dict[str, Any]) -> None:
    url, connect_args = normalize_database_url(settings.DATABASE_URL)
    task_engine = create_async_engine(url, connect_args=connect_args, poolclass=NullPool, pool_pre_ping=True)
    session_factory = async_sessionmaker(task_engine, expire_on_commit=False)
    try:
        async with session_factory() as session:
            row_data = {**event, "request_id": uuid.UUID(event["request_id"])}
            session.add(AuditLog(**row_data))
            await session.commit()
    finally:
        await task_engine.dispose()


@celery_app.task(name="aegis.audit.persist_metadata")
def persist_audit_metadata(**event: Any) -> dict[str, str]:
    """Persist only whitelisted request metadata; no user text is accepted as a field."""
    safe_event = _safe_audit_fields(event)
    asyncio.run(_persist_audit_metadata(safe_event))
    return {"status": "stored", "request_id": safe_event["request_id"]}


@celery_app.task(name="aegis.worker.ping")
def ping() -> str:
    """Simple worker health task, independent of the database."""
    return "pong"
