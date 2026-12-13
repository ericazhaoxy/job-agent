"""Small helpers for talking to Gemini, with automatic retry and fallback.

If a model is overloaded (HTTP 503) or rate-limited (HTTP 429), we wait and
retry, then move on to the next model in the list.
"""

from __future__ import annotations

import os
import time
from functools import lru_cache

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel

load_dotenv()

# Change models in .env without touching code. The first one is preferred.
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
FALLBACK_MODELS = [m.strip() for m in os.getenv(
    "GEMINI_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite").split(",") if m.strip()]
MODELS = [MODEL] + [m for m in FALLBACK_MODELS if m != MODEL]

RETRYABLE = {429, 500, 503, 504}


@lru_cache(maxsize=1)
def client() -> genai.Client:
    # Reads GOOGLE_API_KEY from the environment / .env file.
    return genai.Client()


def is_retryable(exc: BaseException) -> bool:
    """True for "busy" or "out of quota" errors, which a different model may not have."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, errors.APIError) and getattr(exc, "code", None) in RETRYABLE:
            return True
        text = str(exc)
        if any(k in text for k in ("RESOURCE_EXHAUSTED", "UNAVAILABLE", "429", "503")):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def ask_json(prompt: str, schema: type[BaseModel]) -> BaseModel:
    """Send `prompt` to Gemini and get back an object shaped like `schema`."""
    last_error: Exception | None = None
    for model in MODELS:
        for attempt in range(3):
            try:
                response = client().models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=schema,
                        temperature=0.2,  # low = more consistent, less creative
                    ),
                )
                if response.parsed is not None:
                    return response.parsed
                return schema.model_validate_json(response.text)
            except Exception as exc:
                if not is_retryable(exc):
                    raise
                last_error = exc
                if "RESOURCE_EXHAUSTED" in str(exc) or "429" in str(exc):
                    break  # out of quota: waiting will not help, try the next model
                time.sleep(2 * (attempt + 1))  # 2s, 4s, 6s
    raise RuntimeError(f"All Gemini models are busy right now. Please try again in a minute. ({last_error})")


def search_web(prompt: str) -> str:
    """Answer `prompt` using Gemini with Google Search grounding."""
    last_error: Exception | None = None
    for model in MODELS:
        try:
            response = client().models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())]),
            )
            return response.text or ""
        except Exception as exc:
            if not is_retryable(exc):
                raise
            last_error = exc
    raise RuntimeError(f"Search unavailable: {last_error}")
