"""Guarded RAG endpoint for frontend and evaluation clients."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.config import settings
from app.core.rate_limit import rate_limit_ip
from app.core.security import get_current_user
from app.models.auth import UserModel
from app.schemas.guardrail import SecurityVerdict
from app.schemas.rag import RAGAPIResponse, RAGQueryRequest, SecurityTelemetry
from app.services.orchestrator import orchestrator
from app.services.project_service import get_owned_project, get_project


router = APIRouter()


@router.post(
    "/query",
    response_model=RAGAPIResponse,
    dependencies=[Depends(rate_limit_ip("rag", 20))],
    summary="Query RAG or use general chat",
    description="projectId is optional. If supplied, it must be an existing project ID from GET /api/v1/projects/.",
    responses={404: {"description": "The supplied projectId does not exist."}},
)
async def query_rag(
    payload: RAGQueryRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
    provider_api_key: str | None = Header(default=None, alias="X-Provider-Api-Key"),
) -> RAGAPIResponse | JSONResponse:
    """Return generated text, scored chunks, and security telemetry."""
    if payload.project_id is not None:
        if settings.AUTH_REQUIRED:
            await get_owned_project(db, payload.project_id, current_user.id)
        else:
            await get_project(db, payload.project_id)
    requested_mode = "byok" if provider_api_key else "local"
    try:
        result = await orchestrator.execute_rag_request(
            payload,
            db,
            provider_api_key,
            redis=getattr(request.app.state, "redis", None),
        )
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        raw_verdict = detail.get("security_verdict")
        if exc.status_code != 403 or not isinstance(raw_verdict, dict):
            raise

        verdict = SecurityVerdict.model_validate(raw_verdict)
        blocked_response = RAGAPIResponse(
            answer="",
            response="",
            retrieved_chunks=[],
            security_telemetry=SecurityTelemetry(
                guardrail_status="blocked",
                blocked=True,
                requested_execution_mode=requested_mode,
                effective_execution_mode=verdict.enforced_mode or requested_mode,
                auto_rerouted=False,
                detected_entities=[item.value for item in verdict.detected_entities],
                message=verdict.message,
            ),
            security_verdict=verdict,
            project_id=payload.project_id,
            query=payload.query,
            latency_ms=verdict.scanner_latency_ms,
            model_name=payload.model or settings.LLM_MODEL_NAME,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=blocked_response.model_dump(mode="json", by_alias=True),
        )

    verdict = result.security_verdict
    effective_mode = verdict.enforced_mode or requested_mode
    guardrail_status = "rerouted" if verdict.auto_rerouted else "passed"
    citations = [
        {
            "chunk_id": str(chunk.chunk_id),
            "source_filename": chunk.source or "unknown",
            "page_number": None,
            "section_header": None,
            "text": chunk.text,
            "score": chunk.score,
        }
        for chunk in result.retrieved_chunks
    ]
    gate_decision = (
        "BLOCK" if result.output_blocked or result.hallucination_action == "block"
        else "FLAG" if result.is_hallucination
        else "PASS" if result.hallucination_status == "evaluated"
        else "NOT_EVALUATED"
    )
    return RAGAPIResponse(
        answer=result.response,
        response=result.response,
        retrieved_chunks=[
            {
                "chunk_id": chunk.chunk_id,
                "document_id": chunk.document_id,
                "text": chunk.text,
                "similarity_score": chunk.score,
                "is_poisoned": chunk.is_poisoned,
                "source": chunk.source,
            }
            for chunk in result.retrieved_chunks
        ],
        security_telemetry=SecurityTelemetry(
            guardrail_status=guardrail_status,
            blocked=False,
            requested_execution_mode=requested_mode,
            effective_execution_mode=effective_mode,
            auto_rerouted=verdict.auto_rerouted,
            detected_entities=[item.value for item in verdict.detected_entities],
            message=verdict.message,
        ),
        security_verdict=verdict,
        project_id=payload.project_id,
        query=payload.query,
        latency_ms=result.latency_ms,
        document_context_used=result.document_context_used,
        faithfulness_score=result.faithfulness_score,
        is_hallucination=result.is_hallucination,
        hallucination_action=result.hallucination_action,
        hallucination_status=result.hallucination_status,
        unsupported_claims=result.unsupported_claims,
        citations=citations,
        evaluation={
            "context_relevance": result.context_relevance,
            "faithfulness": result.faithfulness_score,
            "answer_relevance": result.answer_relevance,
        },
        gate_decision=gate_decision,
        block_reason=(
            "output_policy"
            if result.output_blocked
            else "faithfulness_below_threshold"
            if result.hallucination_action == "block"
            else None
        ),
        model_name=result.model_used or payload.model or settings.LLM_MODEL_NAME,
        created_at=datetime.now(timezone.utc),
    )
