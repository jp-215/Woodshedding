"""Provider selection logic for the AI coach."""

import pytest

from app.services.ai_service import AIService, _resolve_provider


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for var in ("AI_PROVIDER", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(var, raising=False)


def test_default_is_stub_without_keys():
    assert _resolve_provider() == "stub"


def test_auto_prefers_anthropic(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert _resolve_provider() == "anthropic"


def test_auto_falls_back_to_openai(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert _resolve_provider() == "openai"


def test_explicit_provider_respected(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("AI_PROVIDER", "openai")
    assert _resolve_provider() == "openai"


def test_explicit_provider_without_key_degrades_to_stub(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openai")
    assert _resolve_provider() == "stub"


def test_explicit_stub_wins_over_keys(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("AI_PROVIDER", "stub")
    assert _resolve_provider() == "stub"


def test_stub_explain_shape():
    service = AIService()  # no keys in env -> stub
    assert service.provider == "stub"
    result = service.explain(
        concert_note="A", concert_octave=4, instrument="alto_sax", frequency=440.0
    )
    assert result["source"] == "stub"
    assert "F#5" in result["text"]
    assert "major 6th" in result["text"]


def test_stub_concert_pitch_instrument():
    service = AIService()
    result = service.explain(concert_note="A", concert_octave=4, instrument="piano")
    assert result["source"] == "stub"
    assert "concert-pitch" in result["text"]
