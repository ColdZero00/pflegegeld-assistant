"""The debug model switch changes chat model and voice at runtime, never .env."""
from fastapi.testclient import TestClient
import pytest

from app import model_switch
from app.config import settings
from app.main import app


@pytest.fixture
def client(monkeypatch):
    for name in ("chat_provider", "tts_provider", "interview_model", "anthropic_chat_model", "local_llm_model"):
        monkeypatch.setattr(settings, name, getattr(settings, name))
    monkeypatch.setattr(model_switch, "_local_models", lambda: ["qwen3:8b", "qwen3:14b"])
    with TestClient(app) as test_client:
        yield test_client


def test_lists_providers_and_installed_local_models(client):
    body = client.get("/api/debug/models").json()
    assert {item["id"] for item in body["chat_providers"]} == {"openai", "anthropic", "local"}
    local = next(item for item in body["chat_providers"] if item["id"] == "local")
    assert local["models"] == ["qwen3:8b", "qwen3:14b"] and local["configured"]


def test_switch_applies_to_the_next_answer(client):
    body = client.post("/api/debug/models", json={"chat": "anthropic", "model": "claude-haiku-5-5", "tts": "piper"}).json()
    assert body["chat"] == "anthropic" and body["model"] == "claude-haiku-5-5" and body["tts"] == "piper"
    assert settings.chat == "anthropic" and settings.anthropic_chat_model == "claude-haiku-5-5" and settings.tts == "piper"
    client.post("/api/debug/models", json={"chat": "local", "model": "qwen3:14b", "tts": "browser"})
    assert settings.chat == "local" and settings.local_llm_model == "qwen3:14b"


def test_rejects_odd_model_names(client):
    response = client.post("/api/debug/models", json={"chat": "openai", "model": "gpt 4; rm", "tts": "piper"})
    assert response.status_code == 422


def test_can_be_turned_off(client, monkeypatch):
    monkeypatch.setattr(settings, "model_switch", False)
    assert client.get("/api/debug/models").status_code == 404
    assert client.post("/api/debug/models", json={"chat": "local", "model": "x", "tts": "piper"}).status_code == 404


def test_session_log_endpoint_needs_the_session_token(client):
    created = client.post("/api/assessment/start", json={"consent": True, "lang": "de"}).json()
    session_id, token = created["session"]["id"], created["access_token"]
    client.post(f"/api/assessment/{session_id}/turn", headers={"Authorization": f"Bearer {token}"},
                json={"revision": created["session"]["revision"], "command_id": "who", "text": "Über mich"})
    assert client.get(f"/api/debug/sessions/{session_id}/log").status_code in (401, 403, 422)
    body = client.get(f"/api/debug/sessions/{session_id}/log", headers={"Authorization": f"Bearer {token}"}).json()
    assert [event["event"] for event in body["events"]][:2] == ["start", "turn"]
    assert body["events"][1]["answer"] == "Über mich"
