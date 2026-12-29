import asyncio
from types import SimpleNamespace
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.core import config
from app.core.database import get_db
from app.main import app
from app.services import hallucination, orchestrator as orchestrator_module


def test_evaluate_hallucination_accepts_grounded_answer(monkeypatch):
    monkeypatch.setattr(hallucination, "_worker", lambda answer, context: (1.0, []))
    result = asyncio.run(hallucination.evaluate_hallucination(
        answer="Aegis uses grounded evidence.",
        context_chunks=["Aegis uses grounded evidence for its answers."],
    ))
    assert result.status == "evaluated"
    assert result.faithfulness_score == 1.0
    assert result.is_hallucination is False
    assert result.action == "allow"


def test_evaluate_hallucination_skips_clear_abstention():
    result = asyncio.run(hallucination.evaluate_hallucination(
        answer="I don't know.",
        context_chunks=["Aegis uses grounded evidence for its answers."],
    ))
    assert result.status == "skipped"
    assert result.faithfulness_score is None
    assert result.is_hallucination is False
    assert result.action == "allow"
    assert result.unsupported_claims == []


def test_evaluate_hallucination_skips_abstention_with_source_gap_explanation():
    answer = (
        "I don't know. The context only mentions the deliverables and action items for M6, "
        "but it doesn't explicitly state what should be included in the M6 PDF."
    )
    result = asyncio.run(hallucination.evaluate_hallucination(
        answer=answer,
        context_chunks=["The deliverables and action items for M6 are listed."],
    ))
    assert result.status == "skipped"
    assert result.faithfulness_score is None
    assert result.is_hallucination is False
    assert result.action == "allow"
    assert result.unsupported_claims == []


def test_abstention_prefix_does_not_hide_an_unrelated_claim(monkeypatch):
    monkeypatch.setattr(hallucination, "_worker", lambda answer, context: (0.0, [answer]))
    result = asyncio.run(hallucination.evaluate_hallucination(
        answer="I don't know. The generator was built on Mars.",
        context_chunks=["The deliverables and action items for M6 are listed."],
    ))
    assert result.status == "evaluated"
    assert result.is_hallucination is True


def test_evaluate_hallucination_flags_unsupported_answer(monkeypatch):
    monkeypatch.setattr(
        hallucination,
        "_worker",
        lambda answer, context: (0.0, [answer]),
    )
    result = asyncio.run(hallucination.evaluate_hallucination(
        answer="The system was founded on Mars in 1842.",
        context_chunks=["Aegis uses grounded evidence."],
    ))
    assert result.status == "evaluated"
    assert result.faithfulness_score == 0.0
    assert result.is_hallucination is True
    assert result.action == "flag"
    assert result.unsupported_claims == ["The system was founded on Mars in 1842."]


def test_evaluate_hallucination_blocks_when_strict_mode_is_enabled(monkeypatch):
    monkeypatch.setattr(config.settings, "RAG_STRICT_EVALUATION", True)
    monkeypatch.setattr(hallucination, "_worker", lambda answer, context: (0.0, [answer]))
    result = asyncio.run(hallucination.evaluate_hallucination(
        answer="The system was founded on Mars.",
        context_chunks=["Aegis uses grounded evidence."],
    ))
    assert result.is_hallucination is True
    assert result.action == "block"


def test_evaluate_hallucination_times_out_safely(monkeypatch):
    def slow_worker(answer, context_chunks):
        import time
        time.sleep(0.05)
        return 1.0, []

    monkeypatch.setattr(hallucination, "_worker", slow_worker)
    monkeypatch.setattr(config.settings, "RAG_EVALUATION_TIMEOUT_SECONDS", 0.001)
    result = asyncio.run(hallucination.evaluate_hallucination(
        answer="Grounded statement.", context_chunks=["Grounded statement."],
    ))
    assert result.status == "timeout"
    assert result.faithfulness_score is None
    assert result.action == "allow"


def test_parse_qwen_claim_verdicts():
    score, unsupported = hallucination._parse_judge_result(
        '{"claims":[{"claim":"The report lists M6 deliverables.","verdict":"supported"},'
        '{"claim":"The PDF was published in 2030.","verdict":"not_verifiable"}]}'
    )
    assert score == 0.5
    assert unsupported == ["The PDF was published in 2030."]


class FakeDatabase:
    def __init__(self):
        self.audit_rows = []
        self.commits = 0

    def add(self, row):
        self.audit_rows.append(row)

    async def commit(self):
        self.commits += 1


class FakeLLMRouter:
    async def execute(self, request, *, mode, context, provider_api_key):
        return "Aegis uses grounded evidence." if "grounded evidence" in context else "It was founded on Mars in 1842."

    async def validate_key(self, request):
        raise AssertionError("not used")


@pytest.mark.parametrize(
    ("context_text", "expected_hallucination", "strict_mode"),
    [
        ("Aegis uses grounded evidence for its answers.", False, False),
        ("Aegis uses retrieved documents to answer questions.", True, False),
        ("Aegis uses retrieved documents to answer questions.", True, True),
    ],
)
def test_rag_endpoint_returns_faithfulness_result(
    monkeypatch, public_rag_project, context_text, expected_hallucination, strict_mode
):
    db = FakeDatabase()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(orchestrator_module, "llm_router", FakeLLMRouter())
    monkeypatch.setattr(
        hallucination,
        "_worker",
        lambda answer, context: (0.0, [answer])
        if "Mars" in answer
        else (1.0, []),
    )
    monkeypatch.setattr(config.settings, "RAG_STRICT_EVALUATION", strict_mode)
    chunk_id = UUID("22222222-2222-4222-8222-222222222222")

    async def fake_retrieve_chunks(db, project_id, query, top_k, redis=None):
        return [(
            SimpleNamespace(
                id=chunk_id,
                text=context_text,
                is_poisoned=False,
                document_name="test.txt",
                metadata_json={},
            ),
            0.9,
        )]

    monkeypatch.setattr(orchestrator_module, "retrieve_chunks", fake_retrieve_chunks)

    async def request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post("/api/v1/rag/query", json={
                "projectId": "33333333-3333-4333-8333-333333333333",
                "query": "What does Aegis use?",
                "topK": 5,
            })

    try:
        response = asyncio.run(request())
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    body = response.json()
    assert body["is_hallucination"] is expected_hallucination
    assert body["hallucination_status"] == "evaluated"
    assert body["document_context_used"] is True
    assert body["faithfulness_score"] == (0.0 if expected_hallucination else 1.0)
    assert body["evaluation"]["faithfulness"] == body["faithfulness_score"]
    assert body["gateDecision"] == (
        "BLOCK" if expected_hallucination and strict_mode
        else "FLAG" if expected_hallucination
        else "PASS"
    )
    if expected_hallucination and strict_mode:
        assert body["response"] == "I could not verify a sufficiently grounded answer from the available sources."
    assert db.audit_rows[0].faithfulness_score == body["faithfulness_score"]
    assert not hasattr(db.audit_rows[0], "prompt")


def test_rag_endpoint_returns_success_when_evaluation_times_out(monkeypatch, public_rag_project):
    db = FakeDatabase()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(orchestrator_module, "llm_router", FakeLLMRouter())
    chunk_id = UUID("22222222-2222-4222-8222-222222222222")

    async def fake_retrieve_chunks(db, project_id, query, top_k, redis=None):
        return [(SimpleNamespace(
            id=chunk_id,
            text="Aegis uses grounded evidence.",
            is_poisoned=False,
            document_name="test.txt",
            metadata_json={},
        ), 0.9)]

    async def timed_out(**kwargs):
        return hallucination.HallucinationResult(None, False, "allow", "timeout", [])

    monkeypatch.setattr(orchestrator_module, "retrieve_chunks", fake_retrieve_chunks)
    monkeypatch.setattr(orchestrator_module, "evaluate_hallucination", timed_out)

    async def request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post("/api/v1/rag/query", json={
                "projectId": "33333333-3333-4333-8333-333333333333",
                "query": "What does Aegis use?",
                "topK": 5,
            })

    try:
        response = asyncio.run(request())
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    body = response.json()
    assert body["hallucination_status"] == "timeout"
    assert body["faithfulness_score"] is None
    assert body["gateDecision"] == "NOT_EVALUATED"


def test_rag_endpoint_keeps_relevant_chunk_below_previous_cutoff(monkeypatch, public_rag_project):
    db = FakeDatabase()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(config.settings, "RAG_MIN_SCORE", 0.35)
    monkeypatch.setattr(orchestrator_module, "llm_router", FakeLLMRouter())
    monkeypatch.setattr(hallucination, "_worker", lambda answer, context: (1.0, []))
    chunk_id = UUID("22222222-2222-4222-8222-222222222222")
    expected_text = "The report describes the content generator and its memory behavior."

    async def fake_retrieve_chunks(db, project_id, query, top_k, redis=None):
        return [(SimpleNamespace(
            id=chunk_id,
            text=expected_text,
            is_poisoned=False,
            document_name="report.pdf",
            metadata_json={},
        ), 0.40)]

    monkeypatch.setattr(orchestrator_module, "retrieve_chunks", fake_retrieve_chunks)

    async def request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post("/api/v1/rag/query", json={
                "projectId": "33333333-3333-4333-8333-333333333333",
                "query": "What does the document talk about?",
                "topK": 5,
            })

    try:
        response = asyncio.run(request())
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    body = response.json()
    assert len(body["retrieved_chunks"]) == 1
    assert body["retrieved_chunks"][0]["text"] == expected_text


def test_judge_reports_relevance_in_the_same_call(monkeypatch):
    calls = []

    class FakeJudge:
        def invoke(self, prompt):
            calls.append(prompt)
            content = (
                '{"claims":[{"claim":"c","verdict":"supported"}],'
                '"context_relevance":0.8,"answer_relevance":"high"}'
            )
            return type("Response", (), {"content": content})()

    monkeypatch.setattr(hallucination, "_judge_llm", FakeJudge())
    result = asyncio.run(hallucination.evaluate_hallucination(
        answer="c", context_chunks=["c"], question="What is c?",
    ))
    assert len(calls) == 1
    assert result.faithfulness_score == 1.0
    assert result.context_relevance == 0.8
    assert result.answer_relevance is None  # an unusable score is not guessed
