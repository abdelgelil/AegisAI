"""HTTP endpoints for direct gateway execution and telemetry."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import require_roles
from app.models.audit import AuditLog
router = APIRouter()


@router.get("/audit/logs")
async def get_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_roles("CLIENT_ADMIN", "SECURITY_AUDITOR")),
) -> list[dict[str, object]]:
    result = await db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    return [
        {
            "request_id": str(row.request_id),
            "requested_mode": row.requested_mode,
            "enforced_mode": row.enforced_mode,
            "auto_rerouted": row.auto_rerouted,
            "threat_category": row.threat_category,
            "model_used": row.model_used,
            "provider_used": row.provider_used,
            "faithfulness_score": row.faithfulness_score,
            "latency_ms": row.latency_ms,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in result.scalars().all()
    ]
