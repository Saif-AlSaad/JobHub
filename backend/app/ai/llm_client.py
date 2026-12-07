import json
import time
import logging
from typing import Optional, Dict, Any
from app.config import settings

logger = logging.getLogger(__name__)

SUPPORTED_PROVIDERS = ("gemini", "ollama", "none")

# Model retired (404) or temporarily overloaded (500/503/504): worth one try on the fallback model.
RETRY_WITH_FALLBACK_CODES = (404, 500, 503, 504)


def _error_code(error: Exception) -> Optional[int]:
    """HTTP status of a Gemini (error.code) or httpx (error.response.status_code) error, if any."""
    return getattr(error, "code", None) or getattr(getattr(error, "response", None), "status_code", None)


def _parse_json_text(raw_text: str) -> Optional[Any]:
    """Parses model output as JSON, tolerating a surrounding markdown code fence."""
    text = (raw_text or "").strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()
    if not text:
        return None
    return json.loads(text)


class LLMService:
    """
    Provider-agnostic JSON generation.

    AI_PROVIDER selects the backend: "gemini" (default), "ollama" or "none".
    Every failure (no key, network error, timeout, rate limit, bad JSON) returns None,
    so callers always fall back to their deterministic logic.
    """

    def __init__(self):
        self.provider = (settings.AI_PROVIDER or "gemini").strip().lower()
        if self.provider not in SUPPORTED_PROVIDERS:
            logger.warning(f"Unknown AI_PROVIDER '{self.provider}'. AI features disabled.")
            self.provider = "none"

        self.api_key = settings.GEMINI_API_KEY
        self.model = settings.GEMINI_MODEL
        self.timeout_seconds = max(1, int(settings.AI_TIMEOUT_SECONDS))
        self.client = None
        self._cooldown_until = 0.0

        if self.provider == "gemini" and self.api_key:
            try:
                from google import genai
                from google.genai import types
                self.client = genai.Client(
                    api_key=self.api_key,
                    http_options=types.HttpOptions(
                        timeout=self.timeout_seconds * 1000,
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )
            except Exception as e:
                logger.warning(f"Could not initialize Gemini Client: {e}")
        elif self.provider == "ollama":
            self.model = settings.OLLAMA_MODEL

    @property
    def is_available(self) -> bool:
        """True when a provider is configured and not cooling down after a rate limit."""
        if time.monotonic() < self._cooldown_until:
            return False
        if self.provider == "gemini":
            return self.client is not None
        if self.provider == "ollama":
            return bool(settings.OLLAMA_URL and self.model)
        return False

    def status(self) -> Dict[str, Any]:
        """Configuration summary for diagnostics (never includes the key)."""
        return {
            "provider": self.provider,
            "model": self.model if self.provider != "none" else None,
            "configured": self.client is not None if self.provider == "gemini" else self.provider == "ollama",
            "available": self.is_available,
            "cooling_down": time.monotonic() < self._cooldown_until,
        }

    def generate_json(self, prompt: str, system_instruction: str = "") -> Optional[Dict[str, Any]]:
        """
        Attempts to generate structured JSON using the configured LLM.
        Returns the parsed JSON or None if the LLM is unavailable or fails.
        """
        if not self.is_available:
            return None

        full_prompt = f"{system_instruction}\n\nRespond strictly with valid JSON only. Do not wrap in markdown or backticks.\n\n{prompt}"
        try:
            if self.provider == "gemini":
                raw_text = self._generate_gemini(full_prompt)
            else:
                raw_text = self._generate_ollama(full_prompt)
            return _parse_json_text(raw_text)
        except Exception as e:
            self._handle_error(e)
            return None

    # -- Providers -----------------------------------------------------------

    def _generate_gemini(self, full_prompt: str) -> str:
        """Tries the main model, then the fallback model once if the main one is overloaded or retired."""
        from google.genai import types
        config = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2)
        models = [self.model]
        fallback = (settings.GEMINI_FALLBACK_MODEL or "").strip()
        if fallback and fallback != self.model:
            models.append(fallback)

        for index, model in enumerate(models):
            try:
                response = self.client.models.generate_content(model=model, contents=full_prompt, config=config)
                return response.text or ""
            except Exception as e:
                is_last = index == len(models) - 1
                if is_last or _error_code(e) not in RETRY_WITH_FALLBACK_CODES:
                    raise
                logger.warning(f"Gemini model '{model}' failed ({_error_code(e)}); retrying with '{models[index + 1]}'.")
        return ""

    def _generate_ollama(self, full_prompt: str) -> str:
        import httpx
        response = httpx.post(
            f"{settings.OLLAMA_URL.rstrip('/')}/api/generate",
            json={
                "model": self.model,
                "prompt": full_prompt,
                "format": "json",
                "stream": False,
                "options": {"temperature": 0.2},
            },
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        return response.json().get("response", "")

    # -- Errors --------------------------------------------------------------

    def _handle_error(self, error: Exception) -> None:
        if _error_code(error) == 429:
            self._cooldown_until = time.monotonic() + settings.AI_RATE_LIMIT_COOLDOWN_SECONDS
            logger.warning(
                f"LLM rate limit reached ({self.provider}). Pausing AI calls for "
                f"{settings.AI_RATE_LIMIT_COOLDOWN_SECONDS}s and using deterministic fallbacks."
            )
        else:
            logger.warning(f"LLM API generation failed ({self.provider}): {type(error).__name__}: {error}. Falling back to deterministic NLP.")


llm_service = LLMService()
