from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_MODEL = "gemini-3.5-flash-lite"
_RETRY_DELAYS_SECONDS = (2, 4, 8, 16)
logger = logging.getLogger(__name__)


def _load_api_key() -> str:
    """Load the Gemini API key from environment or .env."""
    load_dotenv(_PROJECT_ROOT / ".env")
    for env_var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "VERTEX_API_KEY"):
        value = os.getenv(env_var, "").strip()
        if value:
            return value
    raise RuntimeError(
        "Missing API key. Set GEMINI_API_KEY (or GOOGLE_API_KEY / VERTEX_API_KEY) in .env or environment."
    )


def _create_client(api_key: str) -> genai.Client:
    """Create a google-genai Client, honoring optional VERTEX_AI=true."""
    use_vertex = os.getenv("VERTEX_AI", "").strip().lower() in {"1", "true", "yes"}
    if use_vertex:
        return genai.Client(vertexai=True, api_key=api_key)
    return genai.Client(api_key=api_key)


def _is_retryable_error(exc: Exception) -> bool:
    """Return True for transient 503 UNAVAILABLE, 502/504 gateway, or 429 rate-limit API errors."""
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status_code in {429, 502, 503, 504}:
        return True
    message = str(exc).lower()
    retry_markers = (
        "502",
        "503",
        "504",
        "bad gateway",
        "gateway timeout",
        "unavailable",
        "429",
        "resource_exhausted",
        "rate limit",
        "rate-limit",
        "too many requests",
        "high demand",
    )
    return any(marker in message for marker in retry_markers)


def generate_structured(
    prompt: str,
    schema: type[T],
    system_instruction: str | None = None,
    model: str | None = None,
    temperature: float = 0.2,
    max_attempts: int = 4,
) -> T:
    """Generate a structured Pydantic response with exponential backoff on 503/rate-limit errors."""
    api_key = _load_api_key()
    client = _create_client(api_key)
    target_model = model or os.getenv("GEMINI_MODEL", _DEFAULT_MODEL)

    config_kwargs: dict[str, object] = {
        "response_mime_type": "application/json",
        "response_schema": schema,
        "temperature": temperature,
    }
    if system_instruction:
        config_kwargs["system_instruction"] = system_instruction

    response = None
    for attempt in range(max_attempts):
        try:
            response = client.models.generate_content(
                model=target_model,
                contents=prompt,
                config=types.GenerateContentConfig(**config_kwargs),
            )
            break
        except Exception as exc:
            if not _is_retryable_error(exc) or attempt >= max_attempts - 1:
                raise
            delay = _RETRY_DELAYS_SECONDS[min(attempt, len(_RETRY_DELAYS_SECONDS) - 1)]
            logger.warning(
                "Transient LLM error on attempt %d/%d (%s); retrying in %ss.",
                attempt + 1,
                max_attempts,
                exc,
                delay,
            )
            time.sleep(delay)

    assert response is not None

    if getattr(response, "parsed", None) is not None:
        if isinstance(response.parsed, schema):
            return response.parsed
        return schema.model_validate(response.parsed)

    if not response.text:
        raise RuntimeError("Model returned an empty response for structured generation.")

    return schema.model_validate_json(response.text)
