"""Strict API contracts for document-backed RAG queries."""

from datetime import datetime, timezone
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.guardrail import SecurityVerdict


class RAGQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    project_id: UUID | None = Field(
        default=None,
        alias="projectId",
        description="Optional existing project UUID from GET /api/v1/projects/. Omit for general chat.",
    )
    query: str = Field(min_length=1, max_length=8000)
    top_k: int = Field(default=5, alias="topK", ge=1, le=50)
    provider: str | None = Field(default=None, min_length=1, max_length=80)
    model: str | None = Field(default=None, min_length=1, max_length=200)


class EvaluationScores(BaseModel):
    context_relevance: float | None = Field(default=None, ge=0, le=1)
    faithfulness: float | None = Field(default=None, ge=0, le=1)
    answer_relevance: float | None = Field(default=None, ge=0, le=1)


class Citation(BaseModel):
    chunk_id: UUID
    source_filename: str
    page_number: Optional[int] = None
    section_header: Optional[str] = None
    text: str
    score: float = Field(ge=0, le=1)


class RAGQueryResponse(BaseModel):
    project_id: UUID | None = Field(default=None, serialization_alias="projectId")
    query: str
    answer: str
    citations: list[Citation]
    evaluation: EvaluationScores
    gate_decision: str = Field(serialization_alias="gateDecision")
    block_reason: str | None = Field(default=None, serialization_alias="blockReason")
    correction_attempts: int = Field(serialization_alias="correctionAttempts")
    model_name: str = Field(serialization_alias="modelName")
    latency_ms: float = Field(serialization_alias="latencyMs")
    created_at: datetime = Field(serialization_alias="createdAt")


class RAGRetrievedChunk(BaseModel):
    """A retrieved chunk with ranking and quarantine metadata."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    chunk_id: UUID
    document_id: UUID | None = None
    text: str
    similarity_score: float = Field(ge=0, le=1)
    is_poisoned: bool
    source: str | None = None


class SecurityTelemetry(BaseModel):
    """Guardrail result and the execution mode selected for this request."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    guardrail_status: Literal["passed", "rerouted", "blocked"]
    blocked: bool
    requested_execution_mode: Literal["local", "byok"]
    effective_execution_mode: Literal["local", "byok"]
    auto_rerouted: bool = False
    detected_entities: list[str] = Field(default_factory=list)
    message: str = ""


class RAGAPIResponse(BaseModel):
    """Notebook and frontend response for a guarded RAG query."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    answer: str
    response: str
    retrieved_chunks: list[RAGRetrievedChunk] = Field(default_factory=list)
    security_telemetry: SecurityTelemetry
    security_verdict: SecurityVerdict
    project_id: UUID | None = Field(default=None, serialization_alias="projectId")
    query: str
    latency_ms: float = Field(ge=0)
    citations: list[Citation] = Field(default_factory=list)
    evaluation: dict[str, float | None] = Field(default_factory=dict)
    gate_decision: str = Field(default="NOT_EVALUATED", serialization_alias="gateDecision")
    block_reason: str | None = Field(default=None, serialization_alias="blockReason")
    correction_attempts: int = Field(default=0, serialization_alias="correctionAttempts")
    model_name: str = Field(default="unknown", serialization_alias="modelName")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), serialization_alias="createdAt"
    )
    document_context_used: bool = False
    faithfulness_score: float | None = Field(default=None, ge=0, le=1)
    is_hallucination: bool = False
    hallucination_action: Literal["allow", "flag", "block"] = "allow"
    hallucination_status: Literal["evaluated", "skipped", "timeout", "error"] = "skipped"
    unsupported_claims: list[str] = Field(default_factory=list)
