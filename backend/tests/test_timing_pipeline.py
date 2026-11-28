"""Regression checks for missing spans, disabled overhead and content-free telemetry."""
import asyncio
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app import debug_log, speech_cache
from app.config import settings
from app.main import app
from app.synthesis import CharacterAlignment, SpeechResponse


@pytest.fixture
def telemetry(monkeypatch, tmp_path):
    debug_log.flush()
    path = tmp_path / "timing.jsonl"
    monkeypatch.setattr(settings, "debug_timing", True)
    monkeypatch.setattr(settings, "debug_timing_console", False)
    monkeypatch.setattr(settings, "debug_log_path", str(path))
    monkeypatch.setattr(settings, "demo_access_token", "")
    def read():
        assert debug_log.flush()
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    yield read, path
    debug_log.flush()


def test_request_arrival_and_span_completion_are_saved_while_response_is_pending(telemetry):
    read, _ = telemetry
    async def run():
        async def application(scope, receive, send):
            with debug_log.step("asr"):
                await asyncio.sleep(.01)
            intermediate = read()
            assert any(e.get("event") == "request_start" for e in intermediate)
            assert any(e.get("event") == "span_end" and e["name"] == "asr" for e in intermediate)
            assert not any(e.get("event") == "request_end" for e in intermediate)
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await asyncio.sleep(.02)
            await send({"type": "http.response.body", "body": b"invented response"})
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}
        async def send(message):
            pass
        await debug_log.TimingMiddleware(application)({"type": "http", "path": "/api/assessment/synthetic/audio-turn",
            "method": "POST", "headers": [(b"x-page-id", b"12345678"), (b"x-interaction-id", b"87654321")]}, receive, send)
    asyncio.run(run())
    end = read()[-1]
    assert end["page_id"] == "12345678" and end["interaction_id"] == "87654321"
    assert end["marks"]["response_body_sent"] > end["marks"]["response_headers"] + 10
    assert end["response_bytes"] == len(b"invented response")
    assert end["ts"].endswith("+00:00") and end["started_at"].endswith("+00:00")


def test_background_synthesis_is_independent_and_linked_after_parent_finishes(telemetry, monkeypatch):
    read, _ = telemetry
    monkeypatch.setattr(settings, "speech_prepare", True)
    async def run():
        speech_cache.bind(asyncio.get_running_loop())
        done = asyncio.Event()
        async def synthesize(text, lang):
            await asyncio.sleep(.03)
            debug_log.note(elevenlabs_first_audio_ms=12)
            done.set()
            return SpeechResponse(audio_base64="UklGRg==", text=text, alignment=CharacterAlignment(
                characters=list(text), character_start_times_seconds=[0] * len(text),
                character_end_times_seconds=[.1] * len(text)))
        try:
            with debug_log.work("synthetic_parent"):
                parent_id = debug_log.current_id()
                speech_cache.prefetch("Invented greeting", "en", "session:invented", synthesize, lambda text: text, SpeechResponse)
            await asyncio.wait_for(done.wait(), 2)
            await asyncio.sleep(.02)
            result = speech_cache.find("Invented greeting", "en", "session:invented", SpeechResponse)
            assert result._timing_work_id != parent_id
            end = next(e for e in read() if e.get("event") == "work_end" and e["route"] == "speech_prefetch")
            assert end["parent_request_id"] == parent_id
            assert end["request_id"] == result._timing_work_id
            assert {s["name"] for s in end["steps"]} >= {"tts_privacy_input", "tts_queue", "elevenlabs", "tts_privacy_output"}
            assert end["notes"]["elevenlabs_first_audio_ms"] == 12
        finally:
            await speech_cache.unbind()
    asyncio.run(run())


def test_telemetry_after_hours_and_strict_content_rejection(telemetry):
    read, path = telemetry
    with TestClient(app) as client:
        event = {"type": "request", "name": "turn", "at_ms": 9 * 3600 * 1000,
                 "client_request_id": "12345678", "outcome": "ok", "durations": {"request_ms": 24}}
        batch = {"page_id": "87654321", "time_origin_ms": 1_800_000_000_000, "events": [event]}
        assert client.post("/api/debug/client-log", json=batch).status_code == 204
        for extra in ({"outcome": "FrauMuster"}, {"answer": "Invented private answer"},
                      {"counts": {"PatientMuster": 123}}, {"durations": {"unknown_patient_field": 9}},
                      {"client_request_id": "private-patient-name"}):
            assert client.post("/api/debug/client-log", json={**batch, "events": [{**event, **extra}]}).status_code == 422
        assert client.get("/api/assessment/private-name-should-not-be-logged?secret=not-logged").status_code == 401
    rows = read()
    assert any(e.get("at_ms") == 9 * 3600 * 1000 for e in rows)
    text = path.read_text(encoding="utf-8")
    for private in ("FrauMuster", "Invented private answer", "PatientMuster", "private-name", "not-logged"):
        assert private not in text


def test_disabled_ingestion_does_not_parse_even_invalid_body(telemetry, monkeypatch):
    read, _ = telemetry
    monkeypatch.setattr(settings, "debug_timing", False)
    def forbidden(*args, **kwargs):
        raise AssertionError("Disabled timing must not allocate traces or clocks")
    monkeypatch.setattr(debug_log, "Trace", forbidden)
    monkeypatch.setattr(debug_log, "new_id", forbidden)
    monkeypatch.setattr(debug_log, "time", SimpleNamespace(perf_counter=forbidden))
    with debug_log.step("privacy_filter"):
        debug_log.note(answer="this must not be processed")
        debug_log.mark("request_start")
    with debug_log.work("model_warmup"):
        assert debug_log.clock() == 0
    with TestClient(app) as client:
        response = client.post("/api/debug/client-log", content=b"not JSON")
        assert response.status_code == 204
        response = client.get("/api/assessment/config")
        assert "Server-Timing" not in response.headers
        assert response.headers["X-Timing-Enabled"] == "false"
        assert client.get("/api/debug/timing-config").json() == {"enabled": False}
    # Restore the module clock before the flush helper.
    monkeypatch.undo()
    assert read() == []


def test_page_bootstrap_inherits_master_switch(telemetry, monkeypatch):
    if not settings.frontend_dist.exists():
        pytest.skip("Frontend has not been built")
    with TestClient(app) as client:
        response = client.get("/")
        assert '<meta name="timing-enabled" content="true">' in response.text
        assert response.headers["X-Request-ID"] in response.text
        monkeypatch.setattr(settings, "debug_timing", False)
        response = client.get("/")
        assert '<meta name="timing-enabled" content="false">' in response.text
        assert 'name="timing-request-id"' not in response.text


def test_session_speech_cache_is_cleared_on_end_and_cannot_be_repopulated(telemetry, monkeypatch):
    monkeypatch.setattr(settings, "speech_prepare", True)
    async def run():
        speech_cache.bind(asyncio.get_running_loop())
        try:
            voice = SimpleNamespace(text="Invented reply")
            speech_cache.store("Invented reply", "en", "session:invented", voice)
            assert speech_cache.find("Invented reply", "en", "session:invented", object) is voice
            speech_cache.delete_session("invented")
            speech_cache.store("Invented reply", "en", "session:invented", voice)
            assert speech_cache.find("Invented reply", "en", "session:invented", object) is None
        finally:
            await speech_cache.unbind()
    asyncio.run(run())


def test_real_http_transport_boundaries_and_ollama_metrics(telemetry, monkeypatch):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading
    from app import chat_providers
    read, path = telemetry
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            payload = json.dumps({"choices": [{"message": {"tool_calls": [{"function": {
                "name": "record_interview_turn", "arguments": "{}"}}]}}],
                "usage": {"prompt_tokens": 8, "completion_tokens": 3},
                "load_duration": 10_000_000, "eval_duration": 20_000_000}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(settings, "chat_provider", "local")
    monkeypatch.setattr(settings, "local_llm_base_url", f"http://127.0.0.1:{server.server_port}/v1")
    try:
        with debug_log.work("synthetic_provider"):
            assert chat_providers.call_tool("Invented instructions", "Invented PRIVATE answer", {
                "name": "record_interview_turn", "parameters": {"type": "object"}}) == "{}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    end = read()[-1]
    assert {s["name"] for s in end["steps"]} >= {"provider_connect", "provider_send_body",
        "provider_wait_headers", "provider_receive_body", "chat_decode"}
    assert end["notes"]["ollama_load_ms"] == 10 and end["notes"]["ollama_eval_ms"] == 20
    assert end["notes"]["prompt_tokens"] == 8
    assert "PRIVATE" not in path.read_text(encoding="utf-8")
