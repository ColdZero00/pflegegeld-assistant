"""Faster replies: speech prepared before the browser asks, without skipping any privacy step."""
import asyncio
import time

from fastapi.testclient import TestClient
import pytest

from app import assessment, speech_cache, synthesis as tts, synthesis_api as route
from app.assessment import AssessmentStore
from app.assessment_models import Facts, Subject
import app.conversation as chat
from app.config import settings
from app.main import app


def spoken(text):
    return tts.SpeechResponse(audio_base64="UklGRg==", text=text, alignment=tts.CharacterAlignment(
        characters=list(text), character_start_times_seconds=[0.0] * len(text), character_end_times_seconds=[0.1] * len(text)))


@pytest.fixture
def voice(monkeypatch, tmp_path):
    monkeypatch.setattr(assessment, "store", AssessmentStore())
    monkeypatch.setattr(settings, "speech_prepare", True)
    monkeypatch.setattr(settings, "demo_access_token", "")
    monkeypatch.setattr(settings, "elevenlabs_api_key", "synthetic-key")
    monkeypatch.setattr(settings, "elevenlabs_voice_id", "synthetic-voice")
    monkeypatch.setattr(settings, "speech_cache_dir", str(tmp_path / "speech"))
    calls = []

    async def synthesize(text, lang):
        calls.append(text)
        await asyncio.sleep(0.3)
        return spoken(text)

    monkeypatch.setattr(route, "synthesize_filtered", synthesize)
    monkeypatch.setattr(route, "sanitize_for_external", lambda text: text)
    return calls, tmp_path / "speech"


def begin(client):
    created = client.post("/api/assessment/start", json={"lang": "en", "consent": True}).json()
    return created["session"], {"Authorization": f"Bearer {created['access_token']}"}


def wait_for(condition, seconds=3.0):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert condition()


def test_browser_request_joins_speech_started_when_the_reply_was_known(voice):
    calls, _ = voice
    with TestClient(app) as client:
        session, headers = begin(client)
        route.prefetch_reply("Hello there, how are you?", "en", session["id"])
        wait_for(lambda: calls)
        response = client.post(f"/api/assessment/{session['id']}/speech", headers=headers,
                               json={"revision": session["revision"], "text": "Hello there, how are you?"})
        assert response.status_code == 200 and response.json()["text"] == "Hello there, how are you?"
        assert calls == ["Hello there, how are you?"]  # one synthesis, shared
        assert "speech_prepared" in response.headers["Server-Timing"]
        again = client.post(f"/api/assessment/{session['id']}/speech", headers=headers,
                            json={"revision": session["revision"], "text": "Hello there, how are you?"})
        assert again.status_code == 200 and calls == ["Hello there, how are you?"]


def test_session_replies_are_not_shared_between_sessions(voice):
    calls, _ = voice
    with TestClient(app) as client:
        first, first_headers = begin(client)
        second, second_headers = begin(client)
        for session, headers in ((first, first_headers), (second, second_headers)):
            assert client.post(f"/api/assessment/{session['id']}/speech", headers=headers,
                               json={"revision": 0, "text": "A reply about your answer."}).status_code == 200
        assert calls == ["A reply about your answer.", "A reply about your answer."]


def test_fixed_questions_are_prepared_in_the_background_and_reused_after_restart(voice, monkeypatch):
    calls, disk = voice
    monkeypatch.setattr(settings, "speech_prewarm", True)
    monkeypatch.setattr(settings, "speech_cache_disk", True)
    question = assessment.prompt_for("toilet", Subject(kind="other", relation="mother"), "en")
    assert chat.is_fixed_prompt(question, "en") and not chat.is_fixed_prompt("Hello Alice", "en")
    with TestClient(app) as client:
        session, headers = begin(client)
        route.prewarm([(question, "en")])
        stored = disk / f"{speech_cache._key(question, 'en', 'global')}.json"
        wait_for(stored.exists, seconds=10.0)  # startup phrases and fillers are prepared first
    calls.clear()
    with TestClient(app) as client:  # memory cleared: served from disk, no new synthesis
        session, headers = begin(client)
        response = client.post(f"/api/assessment/{session['id']}/speech", headers=headers,
                               json={"revision": 0, "text": question})
        assert response.status_code == 200 and response.json()["text"] == question
        assert question not in calls


def test_prepared_speech_still_requires_the_current_revision(voice):
    calls, _ = voice
    with TestClient(app) as client:
        session, headers = begin(client)
        assert client.post(f"/api/assessment/{session['id']}/speech", headers=headers,
                           json={"revision": 0, "text": "Hello there."}).status_code == 200
        client.post(f"/api/assessment/{session['id']}/language", headers=headers,
                    json={"revision": 0, "command_id": "lang", "lang": "de"})
        stale = client.post(f"/api/assessment/{session['id']}/speech", headers=headers,
                            json={"revision": 0, "text": "Hello there."})
        assert stale.status_code == 409 and "audio_base64" not in stale.text


def test_privacy_failure_in_background_preparation_reaches_the_browser(voice, monkeypatch):
    from app.privacy_guard import PrivacyBlocked
    calls, _ = voice

    def blocked(text):
        raise PrivacyBlocked("privacy_rephrase")

    monkeypatch.setattr(route, "sanitize_for_external", blocked)
    with TestClient(app) as client:
        session, headers = begin(client)
        route.prefetch_reply("Something private", "en", session["id"])
        response = client.post(f"/api/assessment/{session['id']}/speech", headers=headers,
                               json={"revision": 0, "text": "Something private"})
        assert response.status_code == 422 and response.headers["X-Privacy-Status"] == "blocked"
        assert calls == []


def test_progress_uses_the_prepared_follow_up_and_known_facts_are_filtered_once(monkeypatch):
    monkeypatch.setattr(assessment, "store", AssessmentStore())
    monkeypatch.setattr(chat, "conversation", chat.Conversation())
    import app.conversation_api as api
    monkeypatch.setattr(api, "conversation", chat.conversation)
    monkeypatch.setattr(settings, "demo_access_token", "")
    monkeypatch.setattr(settings, "openai_api_key", "synthetic-test-key")
    monkeypatch.setattr(settings, "mock_llm", False)
    monkeypatch.setattr(settings, "ai_profile", "api")
    filtered = []

    def sanitize(text):
        filtered.append(text)
        return text

    monkeypatch.setattr(chat, "sanitize_for_external", sanitize)
    replies = iter([
        '{"action":"clarify","reply":"Thanks! And roughly how often would that be?","facts":{"ability":"partial","physical_help":true}}',
        '{"action":"clarify","reply":"I see. Why is that hard?","facts":{"frequency":"daily"}}',
    ])
    monkeypatch.setattr(chat.chat_providers, "call_tool", lambda *_: next(replies))
    monkeypatch.setattr(chat.chat_providers, "configured", lambda: True)
    with TestClient(app) as client:
        session, headers = begin(client)
        snapshot = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                               json={"revision": 0, "command_id": "me", "text": "About me"}).json()["session"]
        first = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                            json={"revision": snapshot["revision"], "command_id": "a", "text": "My son helps with buttons."}).json()
        assert first["reply"] == "Roughly how often is that needed – every day, or more now and then?"
        # Run the preparation pass synchronously; general tests disable background model work.
        chat._filter_known(chat._known_json(chat.SessionSnapshot.model_validate(first["session"])))
        filtered.clear()
        second = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                             json={"revision": first["session"]["revision"], "command_id": "b", "text": "Every day."}).json()
        assert second["session"]["question_id"] == "body_care"
        # Help + how often were stated: kept (scope noted for the visit), not erased to unknown.
        dressing = second["session"]["answers"]["dressing"]
        assert dressing["status"] == "pending_review" and dressing["facts"]["frequency"] == "daily"
        assert "clarify at the visit" in dressing["facts"]["reason"]
        assert second["reply"].endswith("How do you manage washing and personal hygiene?")
        # The answer once, the model's output once; known facts came from the background pass.
        assert filtered[0] == "Every day." and filtered.count("Every day.") == 1
        # (Facts saved by the first turn contain its quote; they were not filtered again here.
        # A later entry is the background pass for the *next* turn.)
        assert not any("My son helps" in text for text in filtered)
