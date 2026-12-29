"""Interactive prompt endpoint for testing local LLMs from Swagger UI."""

import time
import asyncio
import inspect
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status
import litellm
from litellm.exceptions import AuthenticationError, RateLimitError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.config import settings
from app.core.rate_limit import rate_limit_ip
from app.core.security import get_current_user
from app.models.auth import UserModel
from app.security.output_guard import SAFE_MESSAGE, output_guard
from app.services.orchestrator import security_scanner
from app.services.project_service import get_owned_project, get_project
from app.schemas.rag import Citation, EvaluationScores, RAGQueryResponse
from app.schemas.gateway import LLMExecuteRequest
from app.schemas.playground import (
    HybridExecutionRequest,
    HybridExecutionResponse,
    ExecutionMetadata,
    KeyValidationRequest,
    KeyValidationResponse,
    PromptRequest,
    PromptResponse,
)
from app.services.evaluator import EvaluationError
from app.services.local_llm import LocalLLMService
from app.services.orchestrator import orchestrator
from app.services.rag_workflow import RAGWorkflow
from app.services.vector_store import VectorStoreError


router = APIRouter()
execution_router = APIRouter()
rag_workflow = RAGWorkflow()

def _provider_model(provider: str, model: str) -> str:
    """Qualify bare models for LiteLLM while accepting already-qualified names."""
    aliases = {"google": "gemini", "google_ai": "gemini", "together": "together_ai"}
    provider = aliases.get(provider.strip().lower(), provider.strip().lower())
    return model if model.startswith(f"{provider}/") else f"{provider}/{model}"


@execution_router.post(
    "/llm/execute",
    response_model=HybridExecutionResponse,
    dependencies=[Depends(get_current_user), Depends(rate_limit_ip("llm_execute", 30))],
)
async def execute_hybrid(
    payload: HybridExecutionRequest,
    db: AsyncSession = Depends(get_db),
    provider_api_key: str | None = Header(default=None, alias="X-Provider-Api-Key"),
) -> HybridExecutionResponse:
    """Execute a guarded local or BYOK prompt; keys are never logged or returned."""
    requested_mode = "byok" if payload.mode == "cloud" else payload.mode
    result = await orchestrator.execute_gateway_request(
        LLMExecuteRequest(
            prompt=payload.prompt,
            mode=requested_mode,
            provider=payload.provider or "ollama",
            model=payload.model,
            temperature=payload.temperature,
        ),
        db,
        provider_api_key,
    )
    verdict = result.security_verdict

    return HybridExecutionResponse(
        response=result.response,
        security_verdict=verdict,
        latency_ms=result.latency_ms,
        metadata=ExecutionMetadata(
            requested_mode=requested_mode,
            execution_mode=verdict.enforced_mode or requested_mode,
            auto_rerouted=verdict.auto_rerouted,
            provider=payload.provider if verdict.enforced_mode == "byok" else "ollama",
            model=(
                settings.LLM_MODEL_NAME
                if verdict.enforced_mode == "local" and requested_mode == "byok"
                else payload.model
            ),
        ),
    )


@execution_router.post(
    "/llm/validate-key",
    response_model=KeyValidationResponse,
    dependencies=[Depends(get_current_user), Depends(rate_limit_ip("validate_key", 10))],
)
async def validate_provider_key(payload: KeyValidationRequest) -> KeyValidationResponse:
    """Verify a provider key without storing it or changing LiteLLM global state."""
    model_name = _provider_model(payload.provider, payload.model)
    try:
        result = await asyncio.to_thread(
            litellm.check_valid_key,
            model=model_name,
            api_key=payload.api_key,
        )
        if inspect.isawaitable(result):
            result = await result
    except AuthenticationError:
        return KeyValidationResponse(
            valid=False, provider=payload.provider, message="The provider rejected this API key."
        )
    except RateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="The provider rate limit was reached while validating the key.",
        ) from exc
    except Exception:
        # Keep provider exceptions out of HTTP details and application debug logs;
        # some SDK errors include credential-bearing request data.
        return KeyValidationResponse(
            valid=False, provider=payload.provider, message="The provider key could not be validated."
        )

    valid = result if isinstance(result, bool) else bool(
        result.get("valid", False) if isinstance(result, dict) else result
    )
    return KeyValidationResponse(
        valid=valid,
        provider=payload.provider,
        message="API key is valid." if valid else "The provider rejected this API key.",
    )


@router.post(
    "/prompt",
    response_model=PromptResponse | RAGQueryResponse,
    dependencies=[Depends(rate_limit_ip("prompt", 30))],
    summary="Run a prompt against a local LLM",
    description="Send an ad hoc prompt to an Ollama model and return its response.",
    responses={503: {"description": "The LLM backend is unavailable, timed out, or rejected the request."}},
)
async def run_prompt(
    payload: PromptRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
) -> PromptResponse | RAGQueryResponse:
    """Generate directly, or run project-scoped RAG when project_id is supplied."""
    started = time.perf_counter()
    if payload.project_id is not None:
        if settings.AUTH_REQUIRED:
            await get_owned_project(db, payload.project_id, current_user.id)
        else:
            await get_project(db, payload.project_id)
    verdict = await security_scanner.scan(payload.prompt, "local")
    if verdict.action == "block" or verdict.is_injection_detected:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Request blocked by inbound security policy.",
        )
    try:
        if payload.project_id is not None:
            state = await rag_workflow.run(db, payload.project_id, payload.prompt, payload.top_k)
            scores = EvaluationScores(**state.get("scores", {}))
            citations = [Citation(**item) for item in state.get("retrieved", [])]
            answer = state.get("answer", "")
            if output_guard.check(answer, question=payload.prompt).blocked:
                answer = SAFE_MESSAGE
            return RAGQueryResponse(
                project_id=payload.project_id,
                query=payload.prompt,
                answer=answer,
                citations=citations,
                evaluation=scores,
                gate_decision=state.get("gate_decision", "BLOCK"),
                block_reason=state.get("block_reason"),
                correction_attempts=state.get("retry_count", 0),
                model_name=payload.model,
                latency_ms=(time.perf_counter() - started) * 1000,
                created_at=datetime.now(timezone.utc),
            )
        llm_service = LocalLLMService(model_name=payload.model)
        generated = await llm_service.generate_response(context="", question=payload.prompt)
    except (EvaluationError, VectorStoreError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except Exception as exc:
        # Ollama client errors include connection failures, timeouts, and missing models.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"LLM backend unavailable or unable to generate a response: {exc}",
        ) from exc

    if output_guard.check(generated, question=payload.prompt).blocked:
        generated = SAFE_MESSAGE
    elapsed_ms = (time.perf_counter() - started) * 1000
    return PromptResponse(response=generated, latency_ms=elapsed_ms)
