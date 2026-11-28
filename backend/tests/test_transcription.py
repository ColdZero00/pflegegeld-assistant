"""Synthetic audio/privacy tests. Provider transports and ASR weights are mocked."""
import asyncio
import builtins
import json
import threading
from io import BytesIO
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

from fastapi.testclient import TestClient
import pytest
from starlette.requests import ClientDisconnect, Request
from starlette.responses import Response

from app import assessment, transcription as speech, transcription_api as route
from app.assessment import AssessmentError, AssessmentStore
from app.assessment_models import Facts
from app.config import settings
from app.conversation import Conversation, Proposal, TurnResponse
import app.conversation as chat
from app.main import app
from app.privacy_guard import PrivacyBlocked


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(assessment, "store", AssessmentStore())
    monkeypatch.setattr(route, "audio_turns", speech.AudioTurns())
    monkeypatch.setattr(route, "conversation", Conversation())
    monkeypatch.setattr(settings, "demo_access_token", "")
    monkeypatch.setattr(settings, "openai_api_key", "synthetic-only-key")
    monkeypatch.setattr(settings, "mock_llm", False)
    with TestClient(app) as api:
        yield api


def begin(client):
    created = client.post("/api/assessment/start", json={"lang": "en", "consent": True}).json()
    base = f"/api/assessment/{created['session']['id']}"
    headers = {"Authorization": f"Bearer {created['access_token']}"}
    snapshot = client.post(base + "/ready", headers=headers, json={"revision": 0, "command_id": "ready"}).json()
    return base, headers, snapshot, created["access_token"]


def send(client, base, headers, revision=1, command="voice-1", data=b"synthetic audio", content_type="audio/webm;codecs=opus"):
    return client.post(base + "/audio-turn", content=data, headers={**headers,
        "Content-Type": content_type, "X-Session-Revision": str(revision), "X-Command-Id": command})


def test_audio_auth_phase_and_revision_before_transcription(client, monkeypatch):
    base, headers, snapshot, _ = begin(client)
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: pytest.fail("ASR must not run"))
    assert send(client, base, {}).status_code == 401
    assert send(client, base, {"Authorization": "Bearer wrong"}).status_code == 404
    assert send(client, base, headers, revision=0).status_code == 409
    assert send(client, base, headers, content_type="application/json").status_code == 415
    assert send(client, base, headers, data=b"").status_code == 422
    for index in range(len(assessment.SECTIONS[0].questions)):
        snapshot = client.post(base + "/unknown", headers=headers, json={"revision": snapshot["revision"],
            "command_id": f"unknown-{index}", "question_id": snapshot["question_id"], "reason": "Not observed", "source": "relative"}).json()
    assert snapshot["phase"] == "section_review"
    assert send(client, base, headers, revision=snapshot["revision"]).status_code == 409


def test_audio_size_and_header_validation(client, monkeypatch):
    base, headers, _, _ = begin(client)
    monkeypatch.setattr(settings, "speech_max_bytes", 8)
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: pytest.fail("ASR must not run"))
    assert send(client, base, headers, data=b"123456789").status_code == 413
    for revision in ("-1", "1.0", "+1", "12345678901", ""):
        assert send(client, base, headers, revision=revision, data=b"a").status_code == 422
    assert send(client, base, headers, command="", data=b"a").status_code == 422


@pytest.mark.parametrize("answer,expected_phase", [("About me, please.", "interview"), ("Um, myself.", "interview"), ("Not yet.", "awaiting_ready")])
@pytest.mark.parametrize("timing_enabled", [False, True])
@pytest.mark.parametrize("streaming", [False, True])
def test_spoken_readiness_is_local_and_recording_is_released(client, monkeypatch, answer, expected_phase, timing_enabled, streaming):
    monkeypatch.setattr(settings, "debug_timing", timing_enabled)
    created = client.post("/api/assessment/start", json={"lang": "en", "consent": True}).json()
    base = f"/api/assessment/{created['session']['id']}"
    headers = {"Authorization": f"Bearer {created['access_token']}"}
    if streaming:
        headers["Accept"] = "application/x-ndjson"
    recordings = []

    def transcribe(data, lang):
        recordings.append(data)
        return answer

    monkeypatch.setattr(route, "transcribe_audio", transcribe)
    monkeypatch.setattr(settings, "openai_api_key", "")
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("Readiness must not call a provider"))
    result = send(client, base, headers, revision=0, command="readiness-audio")
    assert result.status_code == 200
    frames = [json.loads(line) for line in result.text.splitlines()] if streaming else None
    body = frames[-1]["result"] if streaming else result.json()
    if streaming:
        assert frames[0] == {"type": "transcript", "text": answer}
    assert body["session"]["phase"] == expected_phase and body["session"]["answers"] == {}
    assert body["redacted_text"] == answer
    assert recordings == [bytearray()]
    retry = send(client, base, headers, revision=0, command="readiness-audio")
    assert retry.status_code == 200
    assert ([json.loads(line) for line in retry.text.splitlines()][-1]["result"] if streaming else retry.json()) == body
    assert len(recordings) == 1


def test_transcript_is_filtered_before_provider_and_raw_audio_not_retained(client, monkeypatch):
    base, headers, snapshot, _ = begin(client)
    events, held = [], []

    def transcribe(data, lang):
        events.append("local-asr")
        assert isinstance(data, bytearray) and lang == "en"
        held.append(data)
        return "Alice needs some help."

    def filter_text(text):
        events.append("privacy")
        return text.replace("Alice", "[PRIVATE_PERSON]")

    def propose(current, text):
        events.append("provider")
        assert text == "[PRIVATE_PERSON] needs some help."
        return Proposal(action="clarify", reply="What help is necessary?", facts=Facts(ability="partial"))

    monkeypatch.setattr(route, "transcribe_audio", transcribe)
    monkeypatch.setattr(chat, "sanitize_for_external", filter_text)
    monkeypatch.setattr(chat, "propose", propose)
    result = send(client, base, headers)
    assert result.status_code == 200
    assert "Alice" not in result.text and "synthetic audio" not in result.text
    assert result.json()["privacy_redacted"] is True
    assert result.json()["session"]["question_id"] == snapshot["question_id"]
    assert events == ["local-asr", "privacy", "provider"]
    assert held == [bytearray()]


def test_filter_failure_never_calls_provider_or_mutates_session(client, monkeypatch):
    base, headers, snapshot, _ = begin(client)
    held = []
    def transcribe(data, lang):
        held.append(data)
        return "Alice"
    def blocked(text):
        raise PrivacyBlocked(422, "Please rephrase without identifiers.")
    monkeypatch.setattr(route, "transcribe_audio", transcribe)
    monkeypatch.setattr(chat, "sanitize_for_external", blocked)
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("Provider must not run"))
    result = send(client, base, headers)
    assert result.status_code == 422 and result.headers["X-Privacy-Status"] == "blocked"
    assert "Alice" not in result.text
    current = client.get(base, headers=headers).json()
    assert current["revision"] == snapshot["revision"] and current["answers"] == {}
    assert held == [bytearray()]


def test_retries_do_not_retranscribe_or_recontact_provider(client, monkeypatch):
    base, headers, _, _ = begin(client)
    calls = []
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: calls.append("asr") or "I do not know.")
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: calls.append("provider") or Proposal(action="unknown",
        reply="We will record that as unknown.", facts=Facts(unknown_reason="Not observed", source="relative")))
    first = send(client, base, headers)
    second = send(client, base, headers)
    assert first.status_code == second.status_code == 200
    assert second.json()["session"]["revision"] == first.json()["session"]["revision"]
    assert calls == ["asr", "provider"]
    assert send(client, base, headers, data=b"changed audio").status_code == 409
    assert calls == ["asr", "provider"]


def test_streamed_transcript_arrives_before_the_model_finishes(client, monkeypatch):
    base, headers, snapshot, token = begin(client)
    released = threading.Event()
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text.replace("Alice", "[PERSON]"))

    def propose(current, text):
        assert text == "[PERSON] needs help."
        assert released.wait(5), "Test must release extraction after receiving the transcript"
        return Proposal(action="save", facts=Facts(ability="independent"))

    monkeypatch.setattr(chat, "propose", propose)

    async def read():
        response = route._stream_turn(snapshot["id"], token, snapshot["revision"], "early-text", "invented-hash", "Alice needs help.")
        iterator = response.body_iterator
        try:
            first = await asyncio.wait_for(anext(iterator), timeout=3)
            assert json.loads(first) == {"type": "transcript", "text": "[PERSON] needs help."}
            current = assessment.store.get(snapshot["id"], token)
            assert current.revision == snapshot["revision"] and current.answers == {}
            released.set()
            second = json.loads(await asyncio.wait_for(anext(iterator), timeout=3))
            assert second["type"] == "result" and second["result"]["session"]["question_id"] == "body_care"
            assert "Alice" not in json.dumps(second)
            assert [frame async for frame in iterator] == []
        finally:
            released.set()
            await iterator.aclose()
    asyncio.run(read())


def test_stream_retries_replay_safe_text_without_repeating_asr_or_extraction(client, monkeypatch):
    base, headers, _, _ = begin(client)
    calls, held = [], []
    def transcribe(data, *_):
        calls.append("asr"); held.append(data)
        return "Alice manages alone."
    monkeypatch.setattr(route, "transcribe_audio", transcribe)
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text.replace("Alice", "[PERSON]"))
    monkeypatch.setattr(chat, "propose", lambda *_: calls.append("model") or Proposal(action="save", facts=Facts(ability="independent")))
    first = send(client, base, {**headers, "Accept": "application/x-ndjson"})
    assert first.status_code == 200 and "application/x-ndjson" in first.headers["Content-Type"]
    assert first.headers["Cache-Control"].startswith("no-store")
    frames = [json.loads(line) for line in first.text.splitlines()]
    assert [frame["type"] for frame in frames] == ["transcript", "result"]
    assert frames[0]["text"] == "[PERSON] manages alone." and "Alice" not in first.text
    assert held == [bytearray()]
    retry = send(client, base, {**headers, "Accept": "application/x-ndjson"})
    assert [json.loads(line) for line in retry.text.splitlines()] == frames
    assert calls == ["asr", "model"]
    assert send(client, base, {**headers, "Accept": "application/x-ndjson"}, data=b"different").status_code == 409


@pytest.mark.parametrize("stage", ["privacy", "model"])
def test_stream_failure_has_a_safe_error_and_does_not_advance(client, monkeypatch, stage):
    base, headers, snapshot, token = begin(client)
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: "Alice needs help.")
    def sanitize(text):
        if stage == "privacy":
            raise PrivacyBlocked(422, "Please answer without identifiers.")
        return text.replace("Alice", "[PERSON]")
    monkeypatch.setattr(chat, "sanitize_for_external", sanitize)
    def unavailable(*_):
        if stage == "privacy": pytest.fail("Blocked input must never reach a provider")
        raise AssessmentError(503, "Please try again later.", "ai_unavailable")
    monkeypatch.setattr(chat, "propose", unavailable)
    response = send(client, base, {**headers, "Accept": "application/x-ndjson"})
    frames = [json.loads(line) for line in response.text.splitlines()]
    assert [frame["type"] for frame in frames] == (["error"] if stage == "privacy" else ["transcript", "error"])
    assert frames[-1]["status"] == (422 if stage == "privacy" else 503)
    assert "Alice" not in response.text
    current = assessment.store.get(snapshot["id"], token)
    assert current.revision == snapshot["revision"] and current.answers == {}


def test_streaming_stt_failure_is_a_normal_http_error_without_transcript(client, monkeypatch):
    base, headers, _, _ = begin(client)
    def no_speech(*_):
        raise AssessmentError(422, "No speech detected.", "no_speech")
    monkeypatch.setattr(route, "transcribe_audio", no_speech)
    response = send(client, base, {**headers, "Accept": "application/x-ndjson"})
    assert response.status_code == 422 and response.headers["X-Error-Reason"] == "no_speech"
    assert "application/json" in response.headers["Content-Type"]


def test_full_asgi_pipeline_delivers_transcript_while_model_is_still_blocked(client, monkeypatch):
    base, headers, snapshot, _ = begin(client)
    released, finished = threading.Event(), threading.Event()
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: "A fictional answer.")
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    def propose(*_):
        assert released.wait(4), "HTTP middleware buffered the transcript until after extraction"
        finished.set()
        return Proposal(action="save", facts=Facts(ability="independent"))
    monkeypatch.setattr(chat, "propose", propose)

    async def invoke():
        sent, messages = False, []
        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": b"invented audio", "more_body": False}
            await asyncio.Event().wait()
        async def output(message):
            messages.append(message)
            if message["type"] == "http.response.body" and b'"type":"transcript"' in message.get("body", b""):
                assert not finished.is_set()
                released.set()
        path = base + "/audio-turn"
        request_headers = {**headers, "Accept": "application/x-ndjson", "Content-Type": "audio/webm",
                           "X-Session-Revision": str(snapshot["revision"]), "X-Command-Id": "http-stream"}
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
                 "method": "POST", "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"",
                 "scheme": "http", "server": ("testserver", 80), "client": ("127.0.0.1", 123),
                 "headers": [(key.lower().encode(), value.encode()) for key, value in request_headers.items()]}
        try:
            await asyncio.wait_for(app(scope, receive, output), timeout=6)
            frames = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body").splitlines()
            assert [json.loads(frame)["type"] for frame in frames] == ["transcript", "result"]
            assert finished.is_set()
        finally:
            released.set()
    asyncio.run(invoke())


def test_stale_or_deleted_session_after_asr_never_calls_provider(client, monkeypatch):
    base, headers, snapshot, token = begin(client)
    def transcribe(data, lang):
        assessment.store.set_language(snapshot["id"], token, snapshot["revision"], "language-race", "de")
        return "Do not transmit stale facts."
    monkeypatch.setattr(route, "transcribe_audio", transcribe)
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("Stale transcript reached provider"))
    assert send(client, base, headers).status_code == 409


def test_disconnected_upload_is_released_and_never_transcribed(client, monkeypatch):
    base, headers, snapshot, token = begin(client)
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: pytest.fail("Disconnected audio must not be transcribed"))
    events = [{"type": "http.disconnect"}]
    async def receive():
        return events.pop(0) if events else {"type": "http.disconnect"}
    request = Request({"type": "http", "method": "POST", "path": base + "/audio-turn", "headers": [
        (b"content-type", b"audio/webm"), (b"x-session-revision", b"1"), (b"x-command-id", b"disconnected")],
        "query_string": b""}, receive)
    async def invoke():
        with pytest.raises(Exception) as error:
            await route.audio_turn(snapshot["id"], request, token, Response())
        assert error.value.status_code == 499
    asyncio.run(invoke())
    assert route._uploads.acquire(blocking=False)
    route._uploads.release()


def test_text_and_audio_share_one_clarification_budget(client, monkeypatch):
    import app.conversation_api as text_route
    base, headers, current, _ = begin(client)
    monkeypatch.setattr(text_route, "conversation", route.conversation)
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: Proposal(action="clarify", facts=Facts()))
    first = client.post(base + "/turn", headers=headers, json={
        "revision": current["revision"], "command_id": "text-first", "text": "Hard to explain."}).json()
    assert first["session"]["clarification_used"]
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: "Still hard to explain.")
    result = send(client, base, headers, revision=first["session"]["revision"], command="audio-second")
    assert result.status_code == 200
    current = result.json()["session"]
    assert current["question_id"] == "body_care" and current["answers"]["dressing"]["status"] == "unknown"
    retry = send(client, base, headers, revision=first["session"]["revision"], command="audio-second")
    assert retry.status_code == 200 and retry.json()["session"]["revision"] == current["revision"]


@pytest.mark.parametrize("failure", ["asr", "provider", "privacy"])
def test_failed_clarification_attempt_does_not_change_fsm(client, monkeypatch, failure):
    base, headers, current, token = begin(client)
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: Proposal(action="clarify", facts=Facts()))
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: "Hard to explain.")
    first = send(client, base, headers, revision=current["revision"], command="first").json()["session"]
    assert first["clarification_used"]
    def broken(*_):
        if failure == "privacy":
            raise PrivacyBlocked(422, "Please answer without identifiers.")
        raise AssessmentError(502 if failure == "provider" else 422,
                              "Please try again.", "assistant_failed" if failure == "provider" else "no_speech")
    target = (route, "transcribe_audio") if failure == "asr" else (
        chat, "propose" if failure == "provider" else "sanitize_for_external")
    with monkeypatch.context() as attempt:
        attempt.setattr(*target, broken)
        response = send(client, base, headers, revision=first["revision"], command="failed-second")
        assert response.status_code == (502 if failure == "provider" else 422)
    unchanged = assessment.store.get(first["id"], token)
    assert unchanged.model_dump() == first
    retry = send(client, base, headers, revision=first["revision"], command="failed-second")
    assert retry.status_code == 200 and retry.json()["session"]["question_id"] == "body_care"


def test_disconnect_after_local_asr_prevents_external_call(client, monkeypatch):
    base, headers, snapshot, token = begin(client)
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: "Must not leave this server")
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("Disconnected result reached provider"))
    events = [{"type": "http.request", "body": b"synthetic audio", "more_body": False}]
    async def receive():
        return events.pop(0) if events else {"type": "http.request", "body": b"", "more_body": False}
    request = Request({"type": "http", "method": "POST", "path": base + "/audio-turn", "headers": [
        (b"content-type", b"audio/webm"), (b"x-session-revision", b"1"), (b"x-command-id", b"disconnect-after")],
        "query_string": b""}, receive)
    checks = iter([False, True])
    async def disconnected():
        return next(checks)
    monkeypatch.setattr(request, "is_disconnected", disconnected)
    async def invoke():
        with pytest.raises(Exception) as error:
            await route.audio_turn(snapshot["id"], request, token, Response())
        assert error.value.status_code == 499
    asyncio.run(invoke())


def test_asr_errors_are_safe_and_no_provider_is_called(client, monkeypatch):
    base, headers, _, _ = begin(client)
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("Provider must not run"))
    def no_speech(*_):
        raise AssessmentError(422, "No speech was found.", "no_speech")
    monkeypatch.setattr(route, "transcribe_audio", no_speech)
    result = send(client, base, headers)
    assert result.status_code == 422 and "No speech" in result.json()["detail"]
    assert result.headers["X-Error-Reason"] == "no_speech"
    assert send(client, base, headers, command="empty", data=b"").headers["X-Error-Reason"] == "no_speech"
    assert send(client, base, headers, command="format", content_type="application/json").headers["X-Error-Reason"] == "unsupported_audio"


@pytest.mark.parametrize("segments,reason", [([], "no_speech"),
                                             ([SimpleNamespace(text="mumble", no_speech_prob=0.95)], "not_understood"),
                                             ([SimpleNamespace(text="  ", no_speech_prob=0.1)], "not_understood")])
def test_silence_and_unintelligible_speech_are_distinguished(monkeypatch, segments, reason):
    monkeypatch.setattr(speech, "_checkpoint", lambda: Path("synthetic-local-model"))
    monkeypatch.setattr(speech, "_decode", lambda _: [0.0])
    # Isolate decoder-segment handling from the separately tested pre-model VAD.
    monkeypatch.setattr(speech, "_speech_seconds", lambda _: 1.0)
    monkeypatch.setattr(speech, "_get_model", lambda: SimpleNamespace(transcribe=lambda *_, **__: (iter(segments), None)))
    with pytest.raises(AssessmentError) as error:
        speech.transcribe_audio(b"synthetic", "en")
    assert error.value.status_code == 422 and error.value.reason == reason


def test_local_assets_missing_prevents_decoder_or_model_calls(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "speech_model_path", str(tmp_path))
    monkeypatch.setattr(speech, "_decode", lambda *_: pytest.fail("Decoder must not run"))
    monkeypatch.setattr(speech, "_get_model", lambda: pytest.fail("Model must not run"))
    assert speech.speech_configured() is False
    with pytest.raises(AssessmentError) as error:
        speech.transcribe_audio(b"synthetic", "en")
    assert error.value.status_code == 503


def test_asr_concurrency_and_runtime_failures_are_bounded(monkeypatch):
    assert speech._inference.acquire(blocking=False)
    try:
        with pytest.raises(AssessmentError) as busy:
            speech.transcribe_audio(b"synthetic", "en")
        assert busy.value.status_code == 429
    finally:
        speech._inference.release()
    monkeypatch.setattr(speech, "_checkpoint", lambda: Path("synthetic-local-model"))
    def broken(_):
        raise RuntimeError("Synthetic private decoder metadata")
    monkeypatch.setattr(speech, "_decode", broken)
    with pytest.raises(AssessmentError) as error:
        speech.transcribe_audio(b"synthetic", "en")
    assert "private" not in error.value.detail and error.value.status_code == 422
    assert error.value.reason == "not_understood"
    assert speech._inference.acquire(blocking=False)
    speech._inference.release()


def test_model_uses_explicit_local_path_and_cpu_int8(monkeypatch):
    created = []
    class Model:
        def __init__(self, path, **kwargs):
            created.append((path, kwargs))
    monkeypatch.setattr(speech, "_checkpoint", lambda: Path("synthetic-model"))
    monkeypatch.setattr(speech, "_model", None)
    monkeypatch.setattr(settings, "speech_device", "cpu")
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=Model))
    assert speech._get_model() is speech._get_model()
    assert created == [("synthetic-model", {"device": "cpu", "compute_type": "int8", "local_files_only": True,
                                           "cpu_threads": 4, "num_workers": 1})]


def test_wave_decoding_is_in_memory_and_duration_bounded(monkeypatch):
    pytest.importorskip("av")
    np = pytest.importorskip("numpy")
    sample_rate = 16000
    output = BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(1); writer.setsampwidth(2); writer.setframerate(sample_rate)
        writer.writeframes(np.zeros(sample_rate, dtype=np.int16).tobytes())
    recording = output.getvalue()
    def no_disk(*args, **kwargs):
        raise AssertionError("Audio processing must not open a disk file")
    monkeypatch.setattr(builtins, "open", no_disk)
    decoded = speech._decode(recording)
    assert decoded.shape == (sample_rate,) and decoded.dtype == np.float32
    monkeypatch.setattr(settings, "speech_max_seconds", 0.5)
    with pytest.raises(AssessmentError) as too_long:
        speech._decode(recording)
    assert too_long.value.status_code == 413


def test_language_switch_preserves_facts_and_produces_stale_audio(client, monkeypatch):
    base, headers, current, _ = begin(client)
    facts = {"ability": "partial", "guidance": True, "source_quote": "Fictional observation"}
    saved = client.post(base + "/answer", headers=headers, json={"revision": current["revision"],
        "command_id": "partial", "question_id": current["question_id"], "facts": facts}).json()
    switched = client.post(base + "/language", headers=headers, json={"revision": saved["revision"],
        "command_id": "language", "lang": "de"})
    assert switched.status_code == 200
    changed = switched.json()
    assert changed["lang"] == "de" and changed["question_id"] == saved["question_id"]
    assert changed["phase"] == saved["phase"] and changed["answers"] == saved["answers"]
    retry = client.post(base + "/language", headers=headers, json={"revision": saved["revision"],
        "command_id": "language", "lang": "de"})
    assert retry.json()["revision"] == changed["revision"]
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: pytest.fail("Old-language audio must not be recognised"))
    assert send(client, base, headers, revision=saved["revision"]).status_code == 409
    assert client.post(base + "/language", headers=headers, json={"revision": saved["revision"],
        "command_id": "stale", "lang": "en"}).status_code == 409
    assert client.post(base + "/language", headers=headers, json={"revision": changed["revision"],
        "command_id": "invalid", "lang": "fr"}).status_code == 422


def test_completed_report_can_change_language_without_changing_reviewed_facts(client):
    base, headers, snapshot, _ = begin(client)
    while snapshot["phase"] != "completed":
        if snapshot["phase"] == "interview":
            snapshot = client.post(base + "/unknown", headers=headers, json={
                "revision": snapshot["revision"], "command_id": f"unknown-{snapshot['revision']}",
                "question_id": snapshot["question_id"], "reason": "Fictional observation not available", "source": "relative"}).json()
        else:
            snapshot = client.post(base + "/confirm-section", headers=headers, json={
                "revision": snapshot["revision"], "command_id": f"confirm-{snapshot['revision']}",
                "section_id": snapshot["section_id"], "corrections": {}}).json()
    english = client.get(base + "/report", headers=headers)
    assert english.status_code == 200 and b"Care-needs report" in english.content
    switched = client.post(base + "/language", headers=headers, json={
        "revision": snapshot["revision"], "command_id": "report-language", "lang": "de"}).json()
    assert switched["phase"] == "completed" and switched["answers"] == snapshot["answers"]
    german = client.get(base + "/report", headers=headers)
    assert german.status_code == 200 and b"Pflegebedarfsbericht" in german.content


def test_chunked_body_limit_is_enforced_without_content_length(client, monkeypatch):
    base, headers, snapshot, token = begin(client)
    monkeypatch.setattr(settings, "speech_max_bytes", 6)
    monkeypatch.setattr(route, "transcribe_audio", lambda *_: pytest.fail("Oversized upload reached ASR"))
    events = [{"type": "http.request", "body": b"1234", "more_body": True},
              {"type": "http.request", "body": b"5678", "more_body": False}]
    async def receive():
        return events.pop(0)
    request = Request({"type": "http", "method": "POST", "path": base + "/audio-turn", "headers": [
        (b"content-type", b"audio/webm"), (b"x-session-revision", b"1"), (b"x-command-id", b"chunked")],
        "query_string": b""}, receive)
    async def invoke():
        with pytest.raises(Exception) as error:
            await route.audio_turn(snapshot["id"], request, token, Response())
        assert error.value.status_code == 413
    asyncio.run(invoke())


# ---- Silent recordings never become an answer ------------------------------------------
# Whisper-family models invent text for silence ("I'm sorry.", subtitle credits), which the
# opening question could otherwise read as "About me".

def _local(monkeypatch, segments, speech_seconds=1.0):
    monkeypatch.setattr(speech, "_checkpoint", lambda: Path("synthetic-local-model"))
    monkeypatch.setattr(speech, "_decode", lambda _: [0.0] * 16000)
    monkeypatch.setattr(speech, "_speech_seconds", lambda _: speech_seconds)
    model_calls = []

    def transcribe(*_, **__):
        model_calls.append(1)
        return iter(segments), None

    monkeypatch.setattr(speech, "_get_model", lambda: SimpleNamespace(transcribe=transcribe))
    return model_calls


def test_silent_recording_is_rejected_before_the_model_runs(monkeypatch):
    calls = _local(monkeypatch, [SimpleNamespace(text="I'm sorry.", no_speech_prob=0.1)], speech_seconds=0.05)
    with pytest.raises(AssessmentError) as error:
        speech.transcribe_audio(b"synthetic", "en")
    assert error.value.reason == "no_speech" and calls == []


def test_unknown_voice_level_never_blocks_a_real_answer(monkeypatch):
    _local(monkeypatch, [SimpleNamespace(text="About my mother.", no_speech_prob=0.1)], speech_seconds=None)
    assert speech.transcribe_audio(b"synthetic", "en") == "About my mother."


@pytest.mark.parametrize("segment", [
    SimpleNamespace(text="Untertitel im Auftrag des ZDF, 2017", no_speech_prob=0.2, avg_logprob=-0.3),
    SimpleNamespace(text="Thanks for watching!", no_speech_prob=0.1, avg_logprob=-0.2),
    SimpleNamespace(text="I'm sorry.", no_speech_prob=0.7, avg_logprob=-1.4),          # Whisper's silence rule
    SimpleNamespace(text="me me me me me me me me", no_speech_prob=0.1, compression_ratio=3.1),  # repetition
])
def test_invented_transcripts_are_not_answers(monkeypatch, segment):
    _local(monkeypatch, [segment])
    with pytest.raises(AssessmentError) as error:
        speech.transcribe_audio(b"synthetic", "de")
    assert error.value.status_code == 422 and error.value.reason in {"no_speech", "not_understood"}


def test_openai_transcription_skips_silence_and_invented_text(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "synthetic-test-key")
    monkeypatch.setattr(settings, "ai_profile", "api")
    assert settings.stt == "openai"
    sent = []
    monkeypatch.setattr(speech, "_transcribe_openai", lambda *args: sent.append(args) or "Untertitel im Auftrag des ZDF")
    monkeypatch.setattr(speech, "_decode", lambda _: [0.0] * 16000)
    monkeypatch.setattr(speech, "_speech_seconds", lambda _: 0.0)
    with pytest.raises(AssessmentError) as error:
        speech.transcribe_audio(b"synthetic", "de")
    assert error.value.reason == "no_speech" and sent == []  # never sent to the provider
    # Without the optional decoder the provider is still used, and its ghost text is rejected.
    def missing(_):
        raise ImportError("av")
    monkeypatch.setattr(speech, "_decode", missing)
    sent.clear()
    with pytest.raises(AssessmentError):
        speech.transcribe_audio(b"synthetic", "de")
    assert len(sent) == 1
    assert speech._ghost("Untertitel im Auftrag des ZDF für funk, 2017") and speech._ghost("Thank you for watching.")
    assert not speech._ghost("Meine Tochter hilft mir beim Duschen.") and not speech._ghost("Thank you.")


def test_energy_fallback_measures_voice(monkeypatch):
    numpy = pytest.importorskip("numpy")
    real_import = builtins.__import__

    def no_vad(name, *args, **kwargs):
        if name.startswith("faster_whisper"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_vad)
    assert speech._speech_seconds(numpy.zeros(16000, dtype=numpy.float32)) == 0.0
    tone = (0.2 * numpy.sin(numpy.linspace(0, 2000 * numpy.pi, 16000))).astype(numpy.float32)
    assert speech._speech_seconds(tone) > 0.9
