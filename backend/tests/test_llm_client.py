"""Phase 2: AI provider connector and LLM output shape guards (no network needed)."""
import types as pytypes
import pytest

from app.config import settings
from app.ai import llm_client as llm_module
from app.ai.llm_client import LLMService, _parse_json_text
from app.ai import resume_parser, job_parser


class FakeAPIError(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP {code}")
        self.code = code


class FakeModels:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = 0

    def generate_content(self, model, contents, config=None):
        self.calls += 1
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return pytypes.SimpleNamespace(text=out)


def make_gemini_service(monkeypatch, outputs):
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key-not-real")
    service = LLMService()
    service.client = pytypes.SimpleNamespace(models=FakeModels(outputs))
    return service


# ---------------------------------------------------------------------------
# Provider configuration
# ---------------------------------------------------------------------------

def test_no_key_means_unavailable(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    service = LLMService()
    assert service.is_available is False
    assert service.generate_json("anything") is None
    assert service.status()["configured"] is False


def test_provider_none_disables_ai(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "none")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key-not-real")
    service = LLMService()
    assert service.is_available is False
    assert service.generate_json("anything") is None


def test_unknown_provider_falls_back_to_none(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "skynet")
    assert LLMService().provider == "none"


def test_status_never_exposes_key(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "secret-value-123")
    assert "secret-value-123" not in str(LLMService().status())


# ---------------------------------------------------------------------------
# Gemini responses and failures
# ---------------------------------------------------------------------------

def test_gemini_json_is_parsed(monkeypatch):
    service = make_gemini_service(monkeypatch, ['{"ok": true, "n": 2}'])
    assert service.generate_json("p") == {"ok": True, "n": 2}


def test_gemini_fenced_json_is_parsed(monkeypatch):
    service = make_gemini_service(monkeypatch, ['```json\n{"ok": true}\n```'])
    assert service.generate_json("p") == {"ok": True}


def test_gemini_invalid_json_returns_none(monkeypatch):
    service = make_gemini_service(monkeypatch, ["not json at all"])
    assert service.generate_json("p") is None


def test_gemini_error_returns_none_without_cooldown(monkeypatch):
    service = make_gemini_service(monkeypatch, [FakeAPIError(500), '{"ok": true}'])
    assert service.generate_json("p") is None
    assert service.is_available is True
    assert service.generate_json("p") == {"ok": True}


def test_rate_limit_pauses_calls(monkeypatch):
    service = make_gemini_service(monkeypatch, [FakeAPIError(429), '{"ok": true}'])
    assert service.generate_json("p") is None
    assert service.is_available is False
    assert service.status()["cooling_down"] is True
    # While cooling down, Gemini is not called at all
    assert service.generate_json("p") is None
    assert service.client.models.calls == 1

    # After the cooldown passes, calls resume
    service._cooldown_until = 0
    assert service.generate_json("p") == {"ok": True}


def test_parse_json_text_empty():
    assert _parse_json_text("") is None
    assert _parse_json_text("```json\n```") is None


# ---------------------------------------------------------------------------
# Ollama
# ---------------------------------------------------------------------------

def test_ollama_provider(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "ollama")
    service = LLMService()
    assert service.is_available is True

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"response": '{"from": "ollama"}'}

    def fake_post(url, json, timeout):
        captured.update(url=url, body=json, timeout=timeout)
        return FakeResponse()

    import httpx
    monkeypatch.setattr(httpx, "post", fake_post)
    assert service.generate_json("p") == {"from": "ollama"}
    assert captured["url"].endswith("/api/generate")
    assert captured["body"]["format"] == "json"
    assert captured["body"]["stream"] is False


# ---------------------------------------------------------------------------
# Shape guards: callers always get the same keys and types
# ---------------------------------------------------------------------------

PROFILE_KEYS = {"full_name", "email", "phone", "headline", "education", "skills",
                "experience", "projects", "certifications", "preferred_location_name"}

RESUME_TEXT = "Jane Doe\njane@example.com\nPython developer with FastAPI and React experience."


def test_resume_fallback_unchanged_without_ai(monkeypatch):
    monkeypatch.setattr(resume_parser.llm_service, "generate_json", lambda *a, **k: None)
    profile = resume_parser.parse_resume_to_profile(RESUME_TEXT)
    assert set(profile) == PROFILE_KEYS
    assert profile["email"] == "jane@example.com"
    assert "Python" in profile["skills"]


def test_resume_llm_output_is_coerced(monkeypatch):
    messy = {
        "full_name": "Jane Doe",
        "email": None,
        "skills": ["python", "Python", "react.js", 42, ""],
        "education": [{"degree": "BSc"}, "not a dict"],
        "experience": None,
        "unexpected_field": "dropped",
    }
    monkeypatch.setattr(resume_parser.llm_service, "generate_json", lambda *a, **k: messy)
    profile = resume_parser.parse_resume_to_profile(RESUME_TEXT)
    assert set(profile) == PROFILE_KEYS
    assert profile["email"] == ""
    assert profile["phone"] == ""
    assert profile["skills"] == ["Python", "React"]
    assert profile["education"] == [{"degree": "BSc"}]
    assert profile["experience"] == []
    assert profile["certifications"] == []


def test_resume_empty_text_shape():
    assert set(resume_parser.parse_resume_to_profile("")) == PROFILE_KEYS


JOB_KEYS = {"title", "required_skills", "preferred_skills", "experience_level", "education_level",
            "job_type", "key_responsibilities", "requirements_summary"}


def test_job_fallback_unchanged_without_ai(monkeypatch):
    monkeypatch.setattr(job_parser.llm_service, "generate_json", lambda *a, **k: None)
    result = job_parser.extract_job_requirements("Backend Intern", "Python, FastAPI and Docker")
    assert set(result) == JOB_KEYS
    assert result["job_type"] == "Internship"
    assert "Python" in result["required_skills"] + result["preferred_skills"]


def test_job_llm_output_is_coerced(monkeypatch):
    messy = {
        "required_skills": ["fastapi", "FastAPI", None],
        "preferred_skills": "docker",          # wrong type
        "job_type": None,
        "key_responsibilities": ["Build APIs", 7],
    }
    monkeypatch.setattr(job_parser.llm_service, "generate_json", lambda *a, **k: messy)
    result = job_parser.extract_job_requirements("Backend Engineer", "desc")
    assert set(result) == JOB_KEYS
    assert result["title"] == "Backend Engineer"
    assert result["required_skills"] == ["FastAPI"]
    assert result["preferred_skills"] == []
    assert result["job_type"] == "Full-time"
    assert result["key_responsibilities"] == ["Build APIs"]
    assert result["requirements_summary"] == ""
