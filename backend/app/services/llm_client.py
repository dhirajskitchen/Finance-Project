"""One method, so the vendor can be swapped without touching the summary logic."""

from typing import Protocol

import httpx

from app.core.config import settings
from app.services.providers.base import record_call


class LLMError(RuntimeError):
    """Safe to log: no URL, key or prompt."""


class LLMClient(Protocol):
    model: str

    def generate(self, system: str, user: str) -> str: ...


class GeminiClient:
    BASE = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, api_key: str, model: str, client: httpx.Client | None = None):
        self.api_key = api_key
        self.model = model
        self.client = client or httpx.Client(timeout=settings.llm_timeout_seconds)

    def generate(self, system: str, user: str) -> str:
        ok = False
        try:
            r = self.client.post(
                f"{self.BASE}/models/{self.model}:generateContent",
                headers={"x-goog-api-key": self.api_key},
                json={
                    "systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": [{"text": user}]}],
                    "generationConfig": {
                        "temperature": 0.2,
                        "maxOutputTokens": settings.llm_max_output_tokens,
                    },
                },
            )
            if r.status_code != 200:
                raise LLMError(f"HTTP {r.status_code}")
            candidate = (r.json().get("candidates") or [{}])[0]
            if candidate.get("finishReason") not in (None, "STOP"):
                raise LLMError(f"stopped early: {candidate['finishReason']}")
            parts = candidate.get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            if not text:
                raise LLMError("empty response")
            ok = True
            return text
        except httpx.HTTPError as e:
            raise LLMError(type(e).__name__) from None
        finally:
            record_call("gemini", ok)


def get_llm() -> LLMClient | None:
    """None when no key is configured; summaries then use the template."""
    return GeminiClient(settings.gemini_api_key, settings.llm_model) if settings.gemini_api_key else None
