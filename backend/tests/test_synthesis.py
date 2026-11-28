"""Fictional, offline ElevenLabs boundary and playback-timing tests."""
import asyncio
import base64
from io import BytesIO
import json
from types import SimpleNamespace
import wave

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from starlette.requests import Request
from starlette.responses import Response

from app import assessment, assessment_api
from app import synthesis as tts, synthesis_api as route
from app.assessment import AssessmentStore
from app.config import settings
from app.main import app
from app.privacy_guard import PrivacyBlocked


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(assessment, "store", AssessmentStore())
    monkeypatch.setattr(settings, "demo_access_token", "")
    monkeypatch.setattr(settings, "elevenlabs_api_key", "synthetic-key")
    monkeypatch.setattr(settings, "elevenlabs_voice_id", "synthetic-voice")
    monkeypatch.setattr(settings, "elevenlabs_model", "eleven_v4_turbo")
    with TestClient(app) as api:
        yield api


def begin(client):
    created = client.post("/api/assessment/start", json={"lang": "en", "consent": True}).json()
    snapshot = created["session"]
    return f"/api/assessment/{snapshot['id']}", {"Authorization": f"Bearer {created['access_token']}"}, snapshot, created["access_token"]


def result(text="Hello"):
    return tts.SpeechResponse(audio_base64="UklGRg==", text=text,
        alignment=tts.CharacterAlignment(characters=list(text), character_start_times_seconds=[0.0] * len(text),
                                         character_end_times_seconds=[0.1] * len(text)))


def test_speech_requires_owner_invite_and_current_revision_before_filter(client, monkeypatch):
    base, headers, _, _ = begin(client)
    monkeypatch.setattr(route, "sanitize_for_external", lambda *_: pytest.fail("Unauthorized text reached OPF"))
    assert client.post(base + "/speech", json={"revision": 0, "text": "Hello"}).status_code == 401
    assert client.post(base + "/speech", headers={"Authorization": "Bearer wrong"}, json={"revision": 0, "text": "Hello"}).status_code == 404
    assert client.post(base + "/speech", headers=headers, json={"revision": 1, "text": "Hello"}).status_code == 409
    monkeypatch.setattr(settings, "demo_access_token", "synthetic-invite")
    assert client.post(base + "/speech", headers=headers, json={"revision": 0, "text": "Hello"}).status_code == 403


def test_every_assistant_utterance_is_locally_filtered_before_tts(client, monkeypatch):
    base, headers, snapshot, _ = begin(client)
    events = []
    def sanitize(text):
        events.append("local-filter")
        return text.replace("Alice", "[PRIVATE_PERSON]")
    async def synthesize(text, lang):
        events.append("elevenlabs")
        assert text == "Hello [PRIVATE_PERSON]" and lang == "en"
        return result(text)
    monkeypatch.setattr(route, "sanitize_for_external", sanitize)
    monkeypatch.setattr(route, "synthesize_filtered", synthesize)
    response = client.post(base + "/speech", headers=headers, json={"revision": 0, "text": "Hello Alice"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "Alice" not in response.text and "synthetic-key" not in response.text
    assert response.json()["text"] == "Hello [PRIVATE_PERSON]"
    # The provider echoed exactly the filtered text, so it is not filtered a second time.
    assert events == ["local-filter", "elevenlabs"]
    assert client.get(base, headers=headers).json()["revision"] == snapshot["revision"]


@pytest.mark.parametrize("code,status", [("privacy_rephrase", 422), ("privacy_filter_failed", 503)])
def test_filter_failure_cannot_open_provider(client, monkeypatch, code, status):
    base, headers, _, _ = begin(client)
    def blocked(text):
        raise PrivacyBlocked(code)
    monkeypatch.setattr(route, "sanitize_for_external", blocked)
    monkeypatch.setattr(route, "synthesize_filtered", lambda *_: pytest.fail("Private text reached provider"))
    response = client.post(base + "/speech", headers=headers, json={"revision": 0, "text": "Alice"})
    assert response.status_code == status and "Alice" not in response.text
    assert response.headers["X-Privacy-Status"] == ("blocked" if status == 422 else "unavailable")


def test_session_change_during_filter_cannot_open_provider(client, monkeypatch):
    base, headers, snapshot, token = begin(client)
    def sanitize(text):
        assessment.store.set_language(snapshot["id"], token, 0, "switch", "de")
        return text
    monkeypatch.setattr(route, "sanitize_for_external", sanitize)
    monkeypatch.setattr(route, "synthesize_filtered", lambda *_: pytest.fail("Stale text reached provider"))
    assert client.post(base + "/speech", headers=headers, json={"revision": 0, "text": "Hello"}).status_code == 409


def test_session_change_during_synthesis_drops_obsolete_audio(client, monkeypatch):
    base, headers, snapshot, token = begin(client)
    monkeypatch.setattr(route, "sanitize_for_external", lambda text: text)
    async def synthesize(*_):
        assessment.store.set_language(snapshot["id"], token, 0, "switch", "de")
        return result()
    monkeypatch.setattr(route, "synthesize_filtered", synthesize)
    response = client.post(base + "/speech", headers=headers, json={"revision": 0, "text": "Hello"})
    assert response.status_code == 409 and "audio_base64" not in response.text


def test_speech_size_revision_and_concurrency_boundaries(client, monkeypatch):
    base, headers, _, _ = begin(client)
    monkeypatch.setattr(route, "sanitize_for_external", lambda *_: pytest.fail("Invalid input reached OPF"))
    for fields in ({"revision": 0, "text": "A" * 2401}, {"revision": True, "text": "Hello"},
                   {"revision": -1, "text": "Hello"}, {"revision": 0, "text": "  "}):
        assert client.post(base + "/speech", headers=headers, json=fields).status_code == 422
    assert route._synthesis_slots.acquire(blocking=False)
    assert route._synthesis_slots.acquire(blocking=False)
    try:
        assert client.post(base + "/speech", headers=headers, json={"revision": 0, "text": "Hello"}).status_code == 429
    finally:
        route._synthesis_slots.release()
        route._synthesis_slots.release()


def test_disconnect_cancels_inflight_socket_and_releases_slot(client, monkeypatch):
    _, _, snapshot, token = begin(client)
    started, cancelled = [], []
    async def synthesize(*_):
        started.append(True)
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}
    request = Request({"type": "http", "method": "POST", "path": "/speech", "headers": [], "query_string": b""}, receive)
    checks = iter([False, False, True])
    async def disconnected():
        return next(checks)
    monkeypatch.setattr(request, "is_disconnected", disconnected)
    monkeypatch.setattr(route, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(route, "synthesize_filtered", synthesize)
    async def invoke():
        with pytest.raises(HTTPException) as error:
            await route.speech(snapshot["id"], tts.SpeechRequest(revision=0, text="Hello"), request, token, Response())
        assert error.value.status_code == 499
    asyncio.run(invoke())
    assert started == cancelled == [True]
    assert route._synthesis_slots.acquire(blocking=False)
    assert route._synthesis_slots.acquire(blocking=False)
    route._synthesis_slots.release()
    route._synthesis_slots.release()


class Socket:
    def __init__(self, frames):
        self.frames, self.sent, self.closed = frames, [], False
    async def __aenter__(self):
        return self
    async def __aexit__(self, *_):
        self.closed = True
    async def send(self, message):
        self.sent.append(json.loads(message))
    async def recv(self):
        return json.dumps(self.frames.pop(0))


def chunk(text="Hi", seconds=0.1):
    return {"audio": base64.b64encode(b"\0\0" * round(tts.SAMPLE_RATE * seconds)).decode(),
            "alignment": {"chars": list(text), "char_start_times_ms": [index * 30 for index in range(len(text))],
                          "char_durations_ms": [20] * len(text)}}


def connect_fake(monkeypatch, frames):
    import websockets.asyncio.client
    socket, connections = Socket(frames), []
    def connect(url, **kwargs):
        connections.append((url, kwargs))
        return socket
    monkeypatch.setattr(websockets.asyncio.client, "connect", connect)
    return socket, connections


def test_real_v4_protocol_pcm_wav_and_chunk_relative_timestamps(client, monkeypatch):
    first = chunk("Hi")
    first["alignment"].update(char_start_times_ms=[0, 50], char_durations_ms=[50, 50])
    second = chunk("!")
    second["alignment"]["char_durations_ms"] = [100]
    socket, connections = connect_fake(monkeypatch, [first, second, {"is_final": True}])
    response = asyncio.run(tts.synthesize_filtered("Hi!", "de"))
    url, options = connections[0]
    assert url.startswith("wss://api.elevenlabs.io/v1/text-to-dialogue/stream-input?")
    assert "model_id=eleven_v4_turbo" in url and "sync_alignment=true" in url
    assert "language_code=de" in url and "output_format=pcm_24000" in url
    assert "apply_text_normalization=off" in url
    assert "synthetic-key" not in url and options["additional_headers"] == {"xi-api-key": "synthetic-key"}
    assert options["logger"].disabled is True
    assert socket.sent == [{"voices": ["synthetic-voice"]},
        {"inputs": [{"text": "Hi!", "voice_id": "synthetic-voice"}]}, {"close_socket": True}]
    assert socket.closed and response.text == "Hi!" and response.media_type == "audio/wav"
    assert response.alignment.character_start_times_seconds == pytest.approx([0, 0.05, 0.1])
    assert response.alignment.character_end_times_seconds == pytest.approx([0.05, 0.1, 0.2])
    with wave.open(BytesIO(base64.b64decode(response.audio_base64)), "rb") as audio:
        assert audio.getnchannels() == 1 and audio.getsampwidth() == 2 and audio.getframerate() == 24000
        assert audio.getnframes() == 4800


def test_numeric_normalization_is_rejected_instead_of_guessing_timings(client, monkeypatch):
    connect_fake(monkeypatch, [chunk("ten", seconds=0.2), {"is_final": True}])
    with pytest.raises(tts.SynthesisUnavailable, match="timing"):
        asyncio.run(tts.synthesize_filtered("10", "en"))


def test_partial_alignment_cannot_silently_omit_spoken_words(client, monkeypatch):
    unaligned_audio = chunk("world", seconds=0.2)
    unaligned_audio.pop("alignment")
    socket, _ = connect_fake(monkeypatch, [chunk("Hi"), unaligned_audio, {"is_final": True}])
    with pytest.raises(tts.SynthesisUnavailable, match="timing"):
        asyncio.run(tts.synthesize_filtered("Hi world", "en"))
    assert socket.closed


def test_unicode_case_and_punctuation_changes_keep_exact_actual_characters(client, monkeypatch):
    actual = " ＳＴＲＡＳＳＥ! "
    connect_fake(monkeypatch, [chunk(actual, seconds=0.4), {"is_final": True}])
    response = asyncio.run(tts.synthesize_filtered("Straße", "de"))
    assert response.text == actual and response.alignment.characters == list(actual)


def test_alignment_whitespace_is_preserved_exactly(client, monkeypatch):
    connect_fake(monkeypatch, [chunk(" Hi ", seconds=0.2), {"is_final": True}])
    response = asyncio.run(tts.synthesize_filtered("Hi", "en"))
    assert response.text == " Hi "
    assert response.alignment.characters == [" ", "H", "i", " "]
    assert "".join(response.model_dump()["alignment"]["characters"]) == response.text


def test_provider_inserted_identifiers_are_rejected_with_audio(client, monkeypatch):
    base, headers, _, _ = begin(client)
    monkeypatch.setattr(route, "sanitize_for_external", lambda text: text.replace("Alice", "[PRIVATE_PERSON]"))
    async def synthesize(*_):
        return result("Hello Alice")
    monkeypatch.setattr(route, "synthesize_filtered", synthesize)
    response = client.post(base + "/speech", headers=headers, json={"revision": 0, "text": "Hello"})
    assert response.status_code == 503
    assert "Alice" not in response.text and "audio_base64" not in response.text
    assert response.headers["X-Privacy-Status"] == "unavailable"


@pytest.mark.parametrize("alignment", [None, {}, {"chars": ["H"], "char_start_times_ms": [], "char_durations_ms": [10]},
    {"chars": ["H"], "char_start_times_ms": [True], "char_durations_ms": [10]},
    {"chars": ["H"], "char_start_times_ms": [-1], "char_durations_ms": [10]},
    {"chars": ["H"], "char_start_times_ms": [0], "char_durations_ms": [float("nan")]},
    {"chars": ["H"], "char_start_times_ms": [1000], "char_durations_ms": [10]}])
def test_bad_or_missing_alignment_is_not_faked(client, monkeypatch, alignment):
    frame = chunk()
    frame["alignment"] = alignment
    socket, _ = connect_fake(monkeypatch, [frame, {"is_final": True}])
    with pytest.raises(tts.SynthesisUnavailable, match="timing"):
        asyncio.run(tts.synthesize_filtered("Hi", "en"))
    assert socket.closed


def test_audio_only_packets_do_not_shift_later_alignment_segments(client, monkeypatch):
    audio_only = chunk("", seconds=0.15)
    audio_only.pop("alignment")
    first = chunk("Hi")
    first["alignment"].update(char_start_times_ms=[0, 100], char_durations_ms=[100, 100])
    second = chunk("!")
    second["alignment"]["char_durations_ms"] = [300]
    connect_fake(monkeypatch, [dict(audio_only), first, dict(audio_only), second, {"is_final": True}])
    response = asyncio.run(tts.synthesize_filtered("Hi!", "en"))
    assert response.text == "Hi!"
    assert response.alignment.character_start_times_seconds == pytest.approx([0, 0.1, 0.2])
    assert response.alignment.character_end_times_seconds == pytest.approx([0.1, 0.2, 0.5])
    with wave.open(BytesIO(base64.b64decode(response.audio_base64)), "rb") as audio:
        assert audio.getnframes() == 12000


def test_delayed_word_alignment_can_span_multiple_audio_packets(client, monkeypatch):
    # Live v4 Turbo returned the first word's 480-ms alignment on a 158-ms
    # packet after about 285 ms of audio without alignment had already arrived.
    early = chunk("", seconds=0.285)
    early.pop("alignment")
    word = chunk("Hello", seconds=0.158)
    word["alignment"].update(char_start_times_ms=[0, 288, 336, 384, 432],
                             char_durations_ms=[288, 48, 48, 48, 48])
    last = chunk("!", seconds=0.197)
    last["alignment"]["char_durations_ms"] = [160]
    connect_fake(monkeypatch, [early, word, last, {"is_final": True}])
    response = asyncio.run(tts.synthesize_filtered("Hello!", "en"))
    assert response.alignment.character_start_times_seconds == pytest.approx([0, .288, .336, .384, .432, .48])
    assert response.alignment.character_end_times_seconds[-1] == pytest.approx(.64)


def test_alignment_can_arrive_in_a_frame_without_audio(client, monkeypatch):
    audio = chunk("", seconds=0.5)
    audio.pop("alignment")
    delayed = {"alignment": {"chars": ["H", "i"], "char_start_times_ms": [0, 250],
                              "char_durations_ms": [250, 250]}}
    connect_fake(monkeypatch, [audio, delayed, {"is_final": True}])
    response = asyncio.run(tts.synthesize_filtered("Hi", "en"))
    assert response.text == "Hi"
    assert response.alignment.character_end_times_seconds == pytest.approx([.25, .5])


@pytest.mark.parametrize("tail_ms,accepted", [(80, True), (400, False)])
def test_final_pcm_duration_bounds_timing_with_small_provider_tail_tolerance(client, monkeypatch, tail_ms, accepted):
    frame = chunk("Hi", seconds=.2)
    frame["alignment"].update(char_start_times_ms=[0, 100], char_durations_ms=[100, 100 + tail_ms])
    connect_fake(monkeypatch, [frame, {"is_final": True}])
    if accepted:
        response = asyncio.run(tts.synthesize_filtered("Hi", "en"))
        assert response.alignment.character_end_times_seconds[-1] == pytest.approx(.28)
    else:
        with pytest.raises(tts.SynthesisUnavailable, match="timing"):
            asyncio.run(tts.synthesize_filtered("Hi", "en"))


@pytest.mark.parametrize("frame", [{"audio": "%%%", "alignment": {}}, {"error": "Private Alice synthetic-key"},
    {"is_final": True}, {"audio": base64.b64encode(b"\0").decode(), "alignment": {}}])
def test_bad_audio_and_provider_errors_cannot_echo_secrets(client, monkeypatch, frame):
    socket, _ = connect_fake(monkeypatch, [frame, {"is_final": True}])
    with pytest.raises(tts.SynthesisUnavailable) as error:
        asyncio.run(tts.synthesize_filtered("Hi", "en"))
    assert "Alice" not in str(error.value) and "synthetic-key" not in str(error.value)
    assert socket.closed


@pytest.mark.parametrize("provider_code,message,expected", [
    ("payment_required", "Free users cannot use library voices via the API. Private Alice synthetic-key", "voice_plan"),
    ("payment_required", "Private Alice synthetic-key", "billing"),
    ("insufficient_credits", "Private Alice synthetic-key", "billing"),
    ("missing_permissions", "Private Alice synthetic-key", "access"),
    ("voice_access_denied", "Private Alice synthetic-key", "access"),
    ("unknown-code", "Private Alice synthetic-key", "unavailable"),
])
def test_provider_policy_failures_reach_browser_as_safe_categories(client, monkeypatch, provider_code, message, expected):
    base, headers, _, _ = begin(client)
    monkeypatch.setattr(route, "sanitize_for_external", lambda text: text)
    socket, _ = connect_fake(monkeypatch, [{"error": provider_code, "message": message, "code": 1008}])
    response = client.post(base + "/speech", headers=headers, json={"revision": 0, "text": "Hello"})
    assert response.status_code == 503
    assert response.headers["X-Speech-Status"] == expected
    assert response.headers["cache-control"] == "no-store"
    assert "Alice" not in response.text and "synthetic-key" not in response.text
    assert "audio_base64" not in response.text and socket.closed
    if expected == "voice_plan":
        assert "paid plan" in response.json()["detail"]


def test_timeout_closes_socket_and_missing_config_never_connects(client, monkeypatch):
    socket, connections = connect_fake(monkeypatch, [])
    async def delayed():
        await asyncio.sleep(10)
    monkeypatch.setattr(socket, "recv", delayed)
    monkeypatch.setattr(tts, "TIMEOUT_SECONDS", 0.01)
    with pytest.raises(tts.SynthesisUnavailable, match="timed out"):
        asyncio.run(tts.synthesize_filtered("Hello", "en"))
    assert socket.closed and len(connections) == 1
    monkeypatch.setattr(settings, "elevenlabs_voice_id", "")
    with pytest.raises(tts.SynthesisUnavailable, match="not configured"):
        asyncio.run(tts.synthesize_filtered("Hello", "en"))
    assert len(connections) == 1


def test_audio_message_and_response_limits(client, monkeypatch):
    frame = chunk("Hi")
    monkeypatch.setattr(tts, "MAX_AUDIO_BYTES", 100)
    connect_fake(monkeypatch, [frame, {"is_final": True}])
    with pytest.raises(tts.SynthesisUnavailable):
        asyncio.run(tts.synthesize_filtered("Hi", "en"))
    monkeypatch.setattr(tts, "MAX_MESSAGES", 2)
    connect_fake(monkeypatch, [{}, {}])
    with pytest.raises(tts.SynthesisUnavailable):
        asyncio.run(tts.synthesize_filtered("Hi", "en"))


@pytest.mark.parametrize("status", [401, 402, 403, 429, 500])
def test_transport_errors_are_safe(client, monkeypatch, status):
    import websockets.asyncio.client
    class ProviderFailure(Exception):
        response = SimpleNamespace(status_code=status)
    def connect(*_, **kwargs):
        raise ProviderFailure("Private Alice synthetic-key")
    monkeypatch.setattr(websockets.asyncio.client, "connect", connect)
    with pytest.raises(tts.SynthesisUnavailable) as error:
        asyncio.run(tts.synthesize_filtered("Hello", "en"))
    assert "Alice" not in str(error.value) and "synthetic-key" not in str(error.value)
    assert error.value.status_code == 503


def test_capability_requires_voice_exact_model_and_local_filter(client, monkeypatch):
    monkeypatch.setattr(assessment_api, "filter_configured", lambda: False)
    assert client.get("/api/assessment/config").json()["tts_available"] is False
    monkeypatch.setattr(assessment_api, "filter_configured", lambda: True)
    assert client.get("/api/assessment/config").json()["tts_available"] is True
    monkeypatch.setattr(settings, "elevenlabs_model", "eleven_turbo_v2_5")
    assert client.get("/api/assessment/config").json()["tts_available"] is False
    assert "synthetic-key" not in client.get("/api/assessment/config").text


def test_a_provider_text_that_differs_is_still_verified(client, monkeypatch):
    base, headers, _, _ = begin(client)
    events = []
    def sanitize(text):
        events.append(text)
        return text.replace("Alice", "[PRIVATE_PERSON]")
    async def synthesize(text, lang):
        return result("Hello Alice")  # provider "normalized" the text and brought a name back
    monkeypatch.setattr(route, "sanitize_for_external", sanitize)
    monkeypatch.setattr(route, "synthesize_filtered", synthesize)
    response = client.post(base + "/speech", headers=headers, json={"revision": 0, "text": "Hello Alice"})
    assert events == ["Hello Alice", "Hello Alice"] and response.status_code >= 500
