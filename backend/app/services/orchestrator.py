"""Central security, retrieval, inference, and metadata audit pipeline."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Protocol
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.audit import AuditLog
from app.models.chunk import ChunkModel
from app.schemas.gateway import (
    AegisResponse,
    KeyValidateRequest,
    KeyValidateResponse,
    LLMExecuteRequest,
    RAGQueryRequest,
    RetrievedChunk,
)
from app.schemas.guardrail import SecurityVerdict, ThreatCategory
from app.security.output_guard import SAFE_MESSAGE, output_guard
from app.security.scanner import DefaultSecurityScanner
from app.services.audit_service import OUTPUT_WITHHELD_MESSAGE, audit_label
from app.services.embedding import embedding_service
from app.services.hallucination import evaluate_hallucination
from app.services.vector_store import similarity_search

logger = logging.getLogger(__name__)


class LLMRouter(Protocol):
    """Interface for Ziad's provider router implementation."""

    async def execute(
        self,
        request: LLMExecuteRequest,
        *,
        mode: str,
        context: str,
        provider_api_key: str | None,
    ) -> str: ...

    async def validate_key(self, request: KeyValidateRequest) -> KeyValidateResponse: ...


class LocalLLMFallback:
    """Fallback for environments where the provider router has not been merged."""

    async def execute(
        self,
        request: LLMExecuteRequest,
        *,
        mode: str,
        context: str,
        provider_api_key: str | None,
    ) -> str:
        if mode != "local":
            raise HTTPException(status_code=503, detail="Cloud LLM router is not configured")
        from app.services.local_llm import LocalLLMService

        return await LocalLLMService(model_name=request.model).generate_response(
            context=context,
            question=request.prompt,
        )

    async def validate_key(self, request: KeyValidateRequest) -> KeyValidateResponse:
        return KeyValidateResponse(
            valid=False,
            provider=request.provider,
            message="Provider key validation is unavailable until the LLM router is configured.",
        )


class LiteLLMRouter:
    """Route requests through LiteLLM without storing provider keys globally."""

    async def execute(
        self,
        request: LLMExecuteRequest,
        *,
        mode: str,
        context: str,
        provider_api_key: str | None,
    ) -> str:
        from app.services.llm_router import generate_completion

        prompt = request.prompt
        if context:
            prompt = f"Context:\n{context}\n\nQuestion:\n{request.prompt}"
        try:
            return await generate_completion(
                messages=[{"role": "user", "content": prompt}],
                mode=mode,
                provider=request.provider,
                model=(
                    request.model
                    if mode == "byok" or request.mode == "local"
                    else settings.LLM_MODEL_NAME
                ),
                api_key=provider_api_key if mode == "byok" else None,
                temperature=request.temperature,
            )
        except HTTPException:
            raise
        except Exception:
            # Provider SDK exceptions may include credential-bearing request data.
            raise HTTPException(status_code=503, detail="The selected LLM service is unavailable.") from None

    async def validate_key(self, request: KeyValidateRequest) -> KeyValidateResponse:
        from app.api.v1.endpoints.llm_playground import _provider_model
        import inspect
        import litellm

        try:
            result = await asyncio.to_thread(
                litellm.check_valid_key,
                model=_provider_model(request.provider, settings.LLM_MODEL_NAME),
                api_key=request.api_key,
            )
            if inspect.isawaitable(result):
                result = await result
        except Exception:
            return KeyValidateResponse(
                valid=False,
                provider=request.provider,
                message="The provider key could not be validated.",
            )
        valid = result if isinstance(result, bool) else bool(
            result.get("valid", False) if isinstance(result, dict) else result
        )
        return KeyValidateResponse(
            valid=valid,
            provider=request.provider,
            message="API key is valid." if valid else "The provider rejected this API key.",
        )


def _document_id(chunk: ChunkModel) -> UUID | None:
    value = (getattr(chunk, "metadata_json", None) or {}).get("document_id")
    if value is None:
        return None
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        return None


_NEVER_TO_CLOUD = DefaultSecurityScanner._pii_categories | {ThreatCategory.API_KEY_OR_SECRET}
security_scanner = DefaultSecurityScanner()
llm_router: LLMRouter = LiteLLMRouter()

async def retrieve_chunks(
    db: AsyncSession,
    project_id: UUID | None,
    query: str,
    top_k: int,
    redis=None,
) -> list[tuple[ChunkModel, float]]:
    """Semantic retrieval: embed the query (Redis-cached), then cosine search.

    Returns (chunk, score) pairs, best first, scores in [0, 1]. Over-fetches so that
    poisoned chunks can be quarantined and still leave top_k clean ones.
    """
    if project_id is None:
        return []
    if redis is not None:
        vector = await embedding_service.embed_query_cached(query, redis)
    else:
        vector = await asyncio.to_thread(embedding_service.embed_text, query)
    return await similarity_search(db, project_id, vector, min(max(top_k * 4, top_k), 50))


class GatewayOrchestrator:
    async def execute_gateway_request(
        self,
        request: LLMExecuteRequest,
        db: AsyncSession,
        provider_api_key: str | None = None,
    ) -> AegisResponse:
        started = time.perf_counter()
        verdict = await security_scanner.scan(request.prompt, request.mode)
        if verdict.action == "block" or verdict.is_injection_detected:
            verdict.enforced_mode = request.mode
            await self._write_audit(
                db,
                request_id=uuid4(),
                verdict=verdict,
                model=request.model,
                provider=request.provider,
                latency_ms=(time.perf_counter() - started) * 1000,
            )
            raise HTTPException(
                status_code=403,
                detail={
                    "message": "Request blocked by inbound security policy.",
                    "security_verdict": verdict.model_dump(mode="json"),
                },
            )

        enforced_mode = request.mode
        if (verdict.has_sensitive_credentials or verdict.has_pii) and request.mode != "local":
            enforced_mode = "local"
            provider_api_key = None
            verdict.auto_rerouted = True
            verdict.message = "Sensitive content detected; request was routed locally."
        verdict.enforced_mode = enforced_mode

        generated = await llm_router.execute(
            request,
            mode=enforced_mode,
            context="",
            provider_api_key=provider_api_key,
        )
        output_check = output_guard.check(generated, question=request.prompt)
        if output_check.blocked:
            generated = SAFE_MESSAGE
            verdict.detected_entities.extend(output_check.categories)
            verdict.message = OUTPUT_WITHHELD_MESSAGE
        latency_ms = (time.perf_counter() - started) * 1000
        await self._write_audit(
            db,
            request_id=uuid4(),
            verdict=verdict,
            model=request.model,
            provider=request.provider,
            latency_ms=latency_ms,
        )
        return AegisResponse(
            response=generated,
            security_verdict=verdict,
            latency_ms=latency_ms,
        )

    async def execute_rag_request(
        self,
        request: RAGQueryRequest,
        db: AsyncSession,
        provider_api_key: str | None = None,
        redis=None,
    ) -> AegisResponse:
        started = time.perf_counter()
        requested_mode = "byok" if provider_api_key else "local"
        verdict = await security_scanner.scan(request.query, requested_mode)
        if verdict.action == "block" or verdict.is_injection_detected:
            verdict.enforced_mode = requested_mode
            await self._write_audit(
                db,
                request_id=uuid4(),
                verdict=verdict,
                model=request.model or settings.LLM_MODEL_NAME,
                provider=request.provider,
                latency_ms=(time.perf_counter() - started) * 1000,
            )
            raise HTTPException(
                status_code=403,
                detail={
                    "message": "Request blocked by inbound security policy.",
                    "security_verdict": verdict.model_dump(mode="json"),
                },
            )

        try:
            matches = await retrieve_chunks(db, request.project_id, request.query, request.top_k, redis)
        except Exception as exc:
            raise HTTPException(status_code=503, detail="RAG retrieval service is unavailable") from exc
        # Drop weak matches: irrelevant context makes a small model refuse to answer.
        matches = [(chunk, score) for chunk, score in matches if score >= settings.RAG_MIN_SCORE]
        clean_matches: list[tuple[ChunkModel, float]] = []
        # Chunks flagged at upload are dropped. Chunks stored before upload-time
        # scanning existed are re-checked here, so hidden instructions never reach
        # the prompt (indirect prompt injection).
        scan_chunk = getattr(security_scanner, "scan_chunk", None)
        for chunk, score in matches:
            if chunk.is_poisoned or (scan_chunk is not None and scan_chunk(chunk.text).is_poisoned):
                verdict.quarantined_chunk_ids.append(str(chunk.id))
            else:
                clean_matches.append((chunk, score))
        if verdict.quarantined_chunk_ids:
            verdict.detected_entities.append(ThreatCategory.POISONED_CHUNK)
        clean_matches = clean_matches[: request.top_k]

        enforced_mode = requested_mode
        if (verdict.has_sensitive_credentials or verdict.has_pii) and requested_mode != "local":
            enforced_mode = "local"
            provider_api_key = None
            verdict.auto_rerouted = True
            verdict.message = "Sensitive content detected; request was routed locally."
        context = "\n\n".join(chunk.text for chunk, _ in clean_matches)
        # Document text is sent along with the question, so it must be checked too
        # before anything leaves for a cloud provider.
        inspect_text = getattr(security_scanner, "inspect", None)
        if enforced_mode != "local" and context and inspect_text is not None:
            found = [item for item in inspect_text(context)[0] if item in _NEVER_TO_CLOUD]
            if found:
                enforced_mode = "local"
                provider_api_key = None
                verdict.auto_rerouted = True
                verdict.message = "The documents contain sensitive data; request was routed locally."
                verdict.detected_entities.extend(
                    item for item in found if item not in verdict.detected_entities
                )
        verdict.enforced_mode = enforced_mode
        llm_request = LLMExecuteRequest(
            prompt=request.query,
            provider=request.provider or "ollama",
            model=request.model or settings.LLM_MODEL_NAME,
            mode=requested_mode,
        )
        # With no relevant evidence this is ordinary assistant chat. Relevant,
        # clean chunks are optional reference material, never a reason to refuse
        # unrelated general help. Security scanning above still precedes either path.
        generated = await llm_router.execute(
            llm_request,
            mode=enforced_mode,
            context=context,
            provider_api_key=provider_api_key,
        )
        output_check = output_guard.check(generated, question=request.query)
        if output_check.blocked:
            generated = SAFE_MESSAGE
            verdict.detected_entities.extend(output_check.categories)
            verdict.message = OUTPUT_WITHHELD_MESSAGE
        context_used = bool(clean_matches)
        if context_used and not output_check.blocked:
            hallucination = await evaluate_hallucination(
                answer=generated,
                context_chunks=[chunk.text for chunk, _ in clean_matches],
                question=request.query,
            )
        else:
            hallucination = await evaluate_hallucination(answer=generated, context_chunks=None)
        if hallucination.action == "block":
            generated = "I could not verify a sufficiently grounded answer from the available sources."
        latency_ms = (time.perf_counter() - started) * 1000
        # Record the model that really answered, which differs after a reroute.
        used_cloud = enforced_mode != "local"
        if used_cloud:
            model_used, provider_used = llm_request.model, llm_request.provider
        else:
            model_used = llm_request.model if requested_mode == "local" else settings.LLM_MODEL_NAME
            provider_used = "ollama"
        await self._write_audit(
            db,
            request_id=uuid4(),
            verdict=verdict,
            model=model_used,
            provider=provider_used,
            latency_ms=latency_ms,
            faithfulness_score=hallucination.faithfulness_score,
        )
        return AegisResponse(
            response=generated,
            security_verdict=verdict,
            retrieved_chunks=[
                RetrievedChunk(
                    chunk_id=chunk.id,
                    document_id=_document_id(chunk),
                    text=chunk.text,
                    score=score,
                    source=chunk.document_name or (chunk.metadata_json or {}).get("source_filename"),
                    # Also true for chunks caught by the retrieval-time scan.
                    is_poisoned=chunk.is_poisoned or str(chunk.id) in verdict.quarantined_chunk_ids,
                )
                for chunk, score in clean_matches
            ],
            document_context_used=context_used,
            latency_ms=latency_ms,
            faithfulness_score=hallucination.faithfulness_score,
            is_hallucination=hallucination.is_hallucination,
            hallucination_action=hallucination.action,
            hallucination_status=hallucination.status,
            unsupported_claims=hallucination.unsupported_claims,
            context_relevance=hallucination.context_relevance,
            answer_relevance=hallucination.answer_relevance,
            output_blocked=output_check.blocked,
            model_used=model_used,
        )

    async def validate_key(self, request: KeyValidateRequest) -> KeyValidateResponse:
        return await llm_router.validate_key(request)

    @staticmethod
    async def _write_audit(
        db: AsyncSession,
        *,
        request_id: UUID,
        verdict: SecurityVerdict,
        model: str,
        provider: str | None,
        latency_ms: float,
        faithfulness_score: float | None = None,
    ) -> None:
        event = {
            "request_id": str(request_id),
            "requested_mode": verdict.requested_mode,
            "enforced_mode": verdict.enforced_mode,
            "auto_rerouted": verdict.auto_rerouted,
            "threat_category": audit_label(verdict),
            "model_used": model,
            "provider_used": provider,
            "faithfulness_score": faithfulness_score,
            "latency_ms": latency_ms,
        }
        if settings.AUDIT_ASYNC:
            try:
                from app.worker import persist_audit_metadata

                persist_audit_metadata.delay(**event)
                return
            except Exception:
                # Keep request processing available if Redis/Celery is unavailable.
                logger.warning("Async audit enqueue failed; writing metadata synchronously.")

        db.add(AuditLog(**{**event, "request_id": request_id}))
        await db.commit()


orchestrator = GatewayOrchestrator()
