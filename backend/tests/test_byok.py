import pytest

from app.api.v1.endpoints.llm_playground import _provider_model
from app.services.llm_router import _cloud_model


@pytest.mark.parametrize(
    "provider, model, expected",
    [
        ("openai", "gpt-4o-mini", "openai/gpt-4o-mini"),
        ("google", "gemini-2.5-flash", "gemini/gemini-2.5-flash"),
        ("openrouter", "meta-llama/llama-3.1-8b-instruct", "openrouter/meta-llama/llama-3.1-8b-instruct"),
        ("groq", "groq/llama-3.1-8b-instant", "groq/llama-3.1-8b-instant"),
    ],
)
def test_provider_prefix(provider, model, expected):
    assert _cloud_model(provider, model) == expected
    assert _provider_model(provider, model) == expected
