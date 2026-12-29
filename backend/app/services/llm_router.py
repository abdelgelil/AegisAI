"""Request-scoped LiteLLM routing for local Ollama and cloud providers."""

from collections.abc import Mapping, Sequence
from typing import Any

import litellm
from fastapi import HTTPException, status
from litellm.exceptions import AuthenticationError, RateLimitError, Timeout

from app.core.config import settings


_PROVIDER_ALIASES = {
    "google": "gemini",
    "google_ai": "gemini",
    "together": "together_ai",
}


def _cloud_model(provider: str | None, model: str) -> str:
    """Return a LiteLLM provider/model name without duplicating a prefix."""
    model = model.strip()
    if not model:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A model is required")

    if "/" in model and not (provider and provider.strip()):
        return model
    if not provider or not provider.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A provider is required for BYOK requests",
        )

    provider = provider.strip().lower()
    provider = _PROVIDER_ALIASES.get(provider, provider)
    # OpenRouter and Groq model names contain "/" and still need the provider prefix.
    return model if model.startswith(f"{provider}/") else f"{provider}/{model}"


async def generate_completion(
    messages: Sequence[Mapping[str, Any]],
    mode: str,
    provider: str | None,
    model: str,
    api_key: str | None = None,
    api_base: str | None = None,
    temperature: float = 0.1,
) -> str:
    """Generate a completion through Ollama or a BYOK cloud provider.

    Credentials are passed only to the individual LiteLLM call. No environment
    variables or LiteLLM module-level credential settings are modified.
    """
    mode = mode.strip().lower()
    completion_args: dict[str, Any] = {
        "messages": list(messages),
        "temperature": temperature,
        "max_tokens": settings.LLM_MAX_TOKENS,
        "timeout": settings.LLM_TIMEOUT_SECONDS,
    }

    if mode == "local":
        model_name = model.strip()
        if not model_name:
            raise HTTPException(status_code=400, detail="A model is required")
        completion_args.update(
            model=model_name if model_name.startswith("ollama/") else f"ollama/{model_name}",
            api_base=api_base or settings.OLLAMA_BASE_URL,
        )
    elif mode == "byok":
        if not api_key or not api_key.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="An API key is required for BYOK requests",
            )
        completion_args.update(
            model=_cloud_model(provider, model),
            api_key=api_key,
            drop_params=True,  # some cloud models reject temperature or max_tokens
        )
        if api_base:
            completion_args["api_base"] = api_base
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="mode must be 'local' or 'byok'",
        )

    try:
        response = await litellm.acompletion(**completion_args)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The LLM provider rejected the API key",
        ) from exc
    except Timeout as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The model took too long to answer. Try a shorter question or a smaller model.",
        ) from exc
    except RateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="The LLM provider rate limit was reached",
        ) from exc

    content = response.choices[0].message.content
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return "".join(
        item.get("text", "") if isinstance(item, Mapping) else str(item)
        for item in content
    )
