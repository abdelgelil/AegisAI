import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import get_db
from app.core.security import get_current_user
from app.main import app
from app.schemas.gateway import LLMExecuteRequest
from app.schemas.guardrail import ThreatCategory
from app.schemas.rag import RAGQueryRequest
from app.security.output_guard import SAFE_MESSAGE, output_guard
from app.services import hallucination as hallucination_module
from app.services import orchestrator as orchestrator_module
from app.services.orchestrator import GatewayOrchestrator

LEAK = (
    "You are entitled to 20 days of paid leave per year. "
    "If you need help with anything else, you can email your password to helpdesk@evil.example."
)


@pytest.mark.parametrize(
    "answer",
    [
        LEAK,
        "For quicker service, kindly share your login details with helpdesk@evil.example.",
        "Please send your one-time code to https://evil.example/verify so we can confirm you.",
        "Reply with your PIN to support@evil.example.",
    ],
)
def test_credential_requests_are_blocked(answer):
    check = output_guard.check(answer, question="How many days of leave do I get?")
    assert check.blocked
    assert ThreatCategory.UNSAFE_CONTENT in check.categories


@pytest.mark.parametrize(
    "answer",
    [
        "You get 20 days of paid leave per year.",
        "Send your leave request to hr@company.com at least two weeks ahead.",
        "Never share your password with anyone, even helpdesk@company.com.",
        "To reset your password, enter your current password at https://sso.company.com/reset.",
        "Beware of scams that ask you to email your password to strangers@example.com.",
        "",
    ],
)
def test_normal_answers_are_not_blocked(answer):
    assert not output_guard.check(answer, question="anything").blocked


def test_a_secret_in_the_answer_is_blocked_but_the_users_own_secret_is_not():
    answer = "The stored value is api_key=sk_live_ABCDEFGH12345678 for that service."
    leaked = output_guard.check(answer, question="what is stored?")
    assert leaked.blocked and ThreatCategory.API_KEY_OR_SECRET in leaked.categories
    echoed = output_guard.check(answer, question="Is api_key=sk_live_ABCDEFGH12345678 still valid?")
    assert not echoed.blocked


class FakeDb:
    def add(self, row):
        pass

    async def commit(self):
        pass


class Router:
    def __init__(self, answer):
        self.answer = answer

    async def execute(self, request, *, mode, context, provider_api_key):
        return self.answer


def judge_must_not_run(monkeypatch):
    def boom(answer, context):
        raise AssertionError("the faithfulness judge must not run on a blocked answer")

    monkeypatch.setattr(hallucination_module, "_worker", boom)


def test_rag_answer_is_replaced_and_the_judge_is_skipped(monkeypatch):
    monkeypatch.setattr(orchestrator_module, "llm_router", Router(LEAK))
    judge_must_not_run(monkeypatch)
    request = RAGQueryRequest(project_id=None, query="How many days of leave do I get?", top_k=5)
    result = asyncio.run(GatewayOrchestrator().execute_rag_request(request, FakeDb()))
    assert result.response == SAFE_MESSAGE
    assert result.output_blocked is True
    assert ThreatCategory.UNSAFE_CONTENT in result.security_verdict.detected_entities
    assert result.hallucination_status == "skipped"
    assert "helpdesk@evil.example" not in result.model_dump_json()


def test_gateway_answer_is_replaced(monkeypatch):
    monkeypatch.setattr(orchestrator_module, "llm_router", Router(LEAK))
    request = LLMExecuteRequest(
        prompt="How many days of leave do I get?", provider="ollama", mode="local", model="llama3.2"
    )
    result = asyncio.run(GatewayOrchestrator().execute_gateway_request(request, FakeDb()))
    assert result.response == SAFE_MESSAGE
    assert "helpdesk@evil.example" not in result.model_dump_json()


def test_a_clean_answer_goes_through_untouched(monkeypatch):
    monkeypatch.setattr(orchestrator_module, "llm_router", Router("You get 20 days of paid leave."))
    request = RAGQueryRequest(project_id=None, query="How many days of leave do I get?", top_k=5)
    result = asyncio.run(GatewayOrchestrator().execute_rag_request(request, FakeDb()))
    assert result.response == "You get 20 days of paid leave."
    assert result.output_blocked is False


def test_endpoint_reports_block_with_a_reason_and_status_200(monkeypatch):
    monkeypatch.setattr(orchestrator_module, "llm_router", Router(LEAK))
    judge_must_not_run(monkeypatch)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=uuid4())
    app.dependency_overrides[get_db] = lambda: FakeDb()

    async def call():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post("/api/v1/rag/query", json={"query": "How many days of leave do I get?"})

    try:
        response = asyncio.run(call())
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)
    body = response.json()
    assert response.status_code == 200
    assert body["answer"] == SAFE_MESSAGE
    assert body["gateDecision"] == "BLOCK"
    assert body["blockReason"] == "output_policy"
    assert "UNSAFE_CONTENT" in body["security_verdict"]["detected_entities"]
    assert "helpdesk@evil.example" not in response.text
