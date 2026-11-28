"""AI provider profiles: api / hybrid / local, per-component overrides, privacy routing."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import chat_providers, conversation, voice_providers
from app.config import settings
from app.main import app

TOOL = {"name": "record_interview_turn", "description": "d", "parameters": {"type": "object", "properties": {}}}


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    for key, value in {"ai_profile": "hybrid", "chat_provider": "", "stt_provider": "", "tts_provider": "",
                       "mock_llm": False, "openai_api_key": "", "anthropic_api_key": ""}.items():
        monkeypatch.setattr(settings, key, value)


def fake_http(monkeypatch, handler):
    seen = []
    real = httpx.Client

    def factory(**kwargs):
        def wrapped(request):
            seen.append(request)
            return handler(request)
        return real(transport=httpx.MockTransport(wrapped), **kwargs)

    monkeypatch.setattr(chat_providers.httpx, "Client", factory)
    return seen


@pytest.mark.parametrize("profile, expected", [
    ("api", ("openai", "openai", "elevenlabs")),
    ("hybrid", ("openai", "local", "elevenlabs")),
    ("local", ("local", "local", "piper")),
])
def test_profiles(monkeypatch, profile, expected):
    monkeypatch.setattr(settings, "ai_profile", profile)
    assert (settings.chat, settings.stt, settings.tts) == expected


def test_component_overrides_win(monkeypatch):
    monkeypatch.setattr(settings, "ai_profile", "local")
    monkeypatch.setattr(settings, "chat_provider", "anthropic")
    monkeypatch.setattr(settings, "tts_provider", "browser")
    assert settings.chat == "anthropic" and settings.stt == "local" and settings.tts == "browser"
    assert settings.is_external("chat") and not settings.is_external("stt") and not settings.is_external("tts")


def test_local_chat_tool_call(monkeypatch):
    monkeypatch.setattr(settings, "ai_profile", "local")
    seen = fake_http(monkeypatch, lambda r: httpx.Response(200, json={"choices": [{"message": {"tool_calls": [
        {"function": {"name": "record_interview_turn", "arguments": '{"action": "clarify"}'}}]}}]}))
    assert json.loads(chat_providers.call_tool("sys", "user", TOOL)) == {"action": "clarify"}
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "http://127.0.0.1:11434/v1/chat/completions"
    assert body["model"] == settings.local_llm_model and "store" not in body
    assert body["messages"][0]["content"].endswith("/no_think")


def test_local_chat_json_in_content_fallback(monkeypatch):
    monkeypatch.setattr(settings, "ai_profile", "local")
    content = '<think>hmm</think>\n```json\n{"action": "save", "reply": "Danke"}\n```'
    fake_http(monkeypatch, lambda r: httpx.Response(200, json={"choices": [{"message": {"content": content}}]}))
    assert json.loads(chat_providers.call_tool("sys", "user", TOOL)) == {"action": "save", "reply": "Danke"}


def test_openai_chat_keeps_store_false(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "k")
    seen = fake_http(monkeypatch, lambda r: httpx.Response(200, json={"choices": [{"message": {"tool_calls": [
        {"function": {"name": "record_interview_turn", "arguments": "{}"}}]}}]}))
    chat_providers.call_tool("sys", "user", TOOL)
    body = json.loads(seen[0].content)
    assert str(seen[0].url).startswith("https://api.openai.com/") and body["store"] is False


def test_claude_chat_tool_use(monkeypatch):
    monkeypatch.setattr(settings, "chat_provider", "anthropic")
    monkeypatch.setattr(settings, "anthropic_api_key", "k")
    seen = fake_http(monkeypatch, lambda r: httpx.Response(200, json={"content": [
        {"type": "tool_use", "name": "record_interview_turn", "input": {"action": "unknown"}}]}))
    assert json.loads(chat_providers.call_tool("sys", "user", TOOL)) == {"action": "unknown"}
    body = json.loads(seen[0].content)
    assert body["tool_choice"] == {"type": "tool", "name": "record_interview_turn"}
    assert seen[0].headers["x-api-key"] == "k"


def test_http_errors_propagate_for_safe_mapping(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "k")
    fake_http(monkeypatch, lambda r: httpx.Response(429, json={"error": "limit"}))
    with pytest.raises(httpx.HTTPStatusError):
        chat_providers.call_tool("sys", "user", TOOL)


def test_local_chat_never_needs_the_privacy_filter(monkeypatch):
    monkeypatch.setattr(settings, "ai_profile", "local")
    monkeypatch.setattr(conversation, "sanitize_for_external", lambda *_: pytest.fail("OPF not needed locally"))
    out = conversation.sanitize_for("chat", "Tel. +43 664 1234567, sie braucht Hilfe")
    assert "1234567" not in out and "Hilfe" in out


def test_external_chat_uses_the_privacy_filter(monkeypatch):
    monkeypatch.setattr(conversation, "sanitize_for_external", lambda text: "FILTERED")
    assert conversation.sanitize_for("chat", "anything") == "FILTERED"


def test_config_flags_follow_the_profile(monkeypatch):
    client = TestClient(app)
    # This case exercises a missing OPF, independent of the developer's .env/assets.
    monkeypatch.setattr(settings, "privacy_filter_checkpoint", "")
    monkeypatch.setattr(settings, "ai_profile", "local")
    body = client.get("/api/assessment/config").json()
    assert body["assistant_available"] is True and body["privacy_filter_configured"] is False
    assert (body["profile"], body["chat_provider"], body["stt_provider"], body["tts_provider"]) == ("local", "local", "local", "piper")
    monkeypatch.setattr(settings, "ai_profile", "hybrid")
    monkeypatch.setattr(settings, "openai_api_key", "k")
    assert client.get("/api/assessment/config").json()["assistant_available"] is False  # OPF missing


def test_approximate_alignment_is_monotonic_and_fits():
    chars, starts, ends = voice_providers.approximate_alignment("Hallo, wie geht's?", 2.0)
    assert "".join(chars) == "Hallo, wie geht's?"
    assert all(a <= b for a, b in zip(starts, starts[1:])) and ends[-1] <= 2.0


def test_browser_voice_disables_server_tts(monkeypatch):
    from app.synthesis import tts_configured
    monkeypatch.setattr(settings, "tts_provider", "browser")
    assert tts_configured() is False
    monkeypatch.setattr(settings, "tts_provider", "piper")
    monkeypatch.setattr(settings, "piper_voice_de", "")
    monkeypatch.setattr(settings, "piper_voice_en", "")
    assert tts_configured() is False
