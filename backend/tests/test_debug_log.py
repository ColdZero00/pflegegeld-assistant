"""Timing log: steps are captured across thread pools, and no content is ever written."""
import json

from fastapi.testclient import TestClient
import pytest

from app import assessment, debug_log, transcription as speech, transcription_api as route
from app.assessment import AssessmentStore
from app.config import settings
from app.conversation import Conversation, Proposal
import app.conversation as chat
from app.assessment_models import Facts
from app.main import app


@pytest.fixture
def logged(monkeypatch, tmp_path):
    path = tmp_path / "timing.jsonl"
    monkeypatch.setattr(settings, "debug_timing", True)
    monkeypatch.setattr(settings, "debug_timing_console", False)
    monkeypatch.setattr(settings, "debug_log_path", str(path))
    monkeypatch.setattr(settings, "demo_access_token", "")
    monkeypatch.setattr(settings, "openai_api_key", "synthetic-only-key")
    monkeypatch.setattr(settings, "mock_llm", False)
    monkeypatch.setattr(assessment, "store", AssessmentStore())
    monkeypatch.setattr(route, "audio_turns", speech.AudioTurns())
    monkeypatch.setattr(route, "conversation", Conversation())

    def entries():
        debug_log.flush()
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    with TestClient(app) as client:
        yield client, entries, path


def begin(client):
    created = client.post("/api/assessment/start", json={"lang": "en", "consent": True}).json()
    base = f"/api/assessment/{created['session']['id']}"
    headers = {"Authorization": f"Bearer {created['access_token']}"}
    snapshot = client.post(base + "/ready", headers=headers, json={"revision": 0, "command_id": "ready"}).json()
    return base, headers, snapshot, created


def test_audio_turn_logs_each_step_without_content(logged, monkeypatch):
    client, entries, path = logged
    base, headers, snapshot, created = begin(client)

    def transcribe(data, lang):
        with debug_log.step("asr_inference"):
            debug_log.note(speech_seconds=1.25)
            return "Alice needs synthetic private help"

    def filter_text(text):
        with debug_log.step("privacy_filter"):
            return text.replace("Alice", "[PRIVATE_PERSON]")

    def propose(snapshot, text):
        with debug_log.step("openai"):
            return Proposal(action="clarify", reply="Roughly how often is that needed – every day, or more now and then?", facts=Facts(ability="partial"))

    monkeypatch.setattr(route, "transcribe_audio", transcribe)
    monkeypatch.setattr(chat, "sanitize_for_external", filter_text)
    monkeypatch.setattr(chat, "propose", propose)
    response = client.post(base + "/audio-turn", content=b"synthetic audio", headers={
        **headers, "Content-Type": "audio/webm", "X-Session-Revision": str(snapshot["revision"]),
        "X-Command-Id": "voice", "X-Client-Request-Id": "a123abcd"})
    assert response.status_code == 200
    assert "asr;dur=" in response.headers["Server-Timing"] and "openai;dur=" in response.headers["Server-Timing"]
    entry = [item for item in entries() if item["route"] == "/api/assessment/{id}/audio-turn"][-1]
    assert entry["status"] == 200 and entry["client_request_id"] == "a123abcd"
    assert entry["request_id"] == response.headers["X-Request-Id"]
    names = [step["name"] for step in entry["steps"]]
    for name in ("upload", "asr", "asr_inference", "conversation", "privacy_filter", "openai"):
        assert name in names
    assert entry["notes"]["audio_bytes"] == len(b"synthetic audio")
    assert entry["notes"]["speech_seconds"] == 1.25
    text = path.read_text(encoding="utf-8")
    for secret in ("Alice", "synthetic private", "PRIVATE_PERSON", created["access_token"], created["session"]["id"]):
        assert secret not in text


def test_stream_failure_is_logged_without_recording_discussion_content(logged, monkeypatch):
    client, entries, path = logged
    base, headers, snapshot, created = begin(client)
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: "Alice's PRIVATE spoken answer")
    monkeypatch.setattr(chat, "sanitize_for_external", lambda _: "A safe answer.")
    def unavailable(*_):
        raise assessment.AssessmentError(503, "Please try again later.", "ai_unavailable")
    monkeypatch.setattr(chat, "propose", unavailable)
    response = client.post(base + "/audio-turn", content=b"invented recording", headers={
        **headers, "Accept": "application/x-ndjson", "Content-Type": "audio/webm",
        "X-Session-Revision": str(snapshot["revision"]), "X-Command-Id": "streamed"})
    assert response.status_code == 200
    end = [entry for entry in entries() if entry.get("event") == "request_end"][-1]
    assert end["notes"]["stream_status"] == 503 and end["notes"]["stream_failure"] == "ai_unavailable"
    assert "transcript_sent" in end["marks"]
    text = path.read_text(encoding="utf-8")
    for value in ("Alice", "PRIVATE", "A safe answer.", "invented recording", created["access_token"]):
        assert value not in text


def test_failed_step_is_named_with_reason(logged, monkeypatch):
    client, entries, _ = logged
    base, headers, snapshot, _ = begin(client)

    def silent(*_):
        with debug_log.step("asr_inference"):
            raise assessment.AssessmentError(422, "No speech was found.", "no_speech")

    monkeypatch.setattr(route, "transcribe_audio", silent)
    response = client.post(base + "/audio-turn", content=b"synthetic", headers={
        **headers, "Content-Type": "audio/webm", "X-Session-Revision": str(snapshot["revision"]), "X-Command-Id": "quiet"})
    assert response.status_code == 422
    entry = entries()[-1]
    assert entry["status"] == 422 and entry["reason"] == "no_speech"
    failed = [step for step in entry["steps"] if step.get("failed")]
    assert [step["name"] for step in failed] == ["asr_inference", "asr"]
    assert failed[0]["reason"] == "no_speech" and failed[0]["error"] == "AssessmentError"


def test_client_events_are_logged_and_free_text_is_rejected(logged):
    client, entries, _ = logged
    event = {"type": "request", "name": "audio-turn", "at_ms": 1200.5, "client_request_id": "a123abcd",
             "error": "TypeError", "outcome": "network_error", "online": True,
             "durations": {"request_ms": 101234.0}, "server_timing": {"total": 99000.0}}
    assert client.post("/api/debug/client-log", json={"page_id": "abcd1234", "events": [event]}).status_code == 204
    logged_event = entries()[-1]
    assert logged_event["source"] == "client" and logged_event["outcome"] == "network_error"
    assert logged_event["durations"]["request_ms"] == 101234.0
    rejected = client.post("/api/debug/client-log", json={"page_id": "abcd1234", "events": [
        {**event, "outcome": "my mother needs help"}]})
    assert rejected.status_code == 422 and "mother" not in rejected.text
    assert client.post("/api/debug/client-log", json={"page_id": "abcd1234", "events": [
        {**event, "transcript": "x"}]}).status_code == 422


def test_polling_has_arrival_and_completion_and_logging_can_be_disabled(logged, monkeypatch):
    client, entries, path = logged
    base, headers, _, _ = begin(client)
    before = len(entries())
    assert client.get(base, headers=headers).status_code == 200
    assert len(entries()) > before
    before = len(entries())
    monkeypatch.setattr(settings, "debug_timing", False)
    client.post("/api/assessment/start", json={"lang": "en", "consent": True})
    assert len(entries()) == before
