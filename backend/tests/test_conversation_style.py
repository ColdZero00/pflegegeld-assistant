"""Warm replies, explanations, the skip rule and calm handling of model failures."""
from fastapi.testclient import TestClient
import httpx
import pytest

from app import assessment, chat_providers
from app.assessment_models import Facts
import app.conversation as chat
from app.config import settings
from app.main import app


@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setattr(assessment, "store", assessment.AssessmentStore())
    monkeypatch.setattr(chat, "conversation", chat.Conversation())
    import app.conversation_api as route
    monkeypatch.setattr(route, "conversation", chat.conversation)
    monkeypatch.setattr(settings, "openai_api_key", "synthetic-test-key")
    monkeypatch.setattr(settings, "mock_llm", False)
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    with TestClient(app) as client:
        created = client.post("/api/assessment/start", json={"consent": True, "lang": "en"}).json()
        session, headers = created["session"], {"Authorization": f"Bearer {created['access_token']}"}
        current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                              json={"revision": 0, "command_id": "ready"}).json()

        def turn(text, command):
            nonlocal current
            response = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                                   json={"revision": current["revision"], "command_id": command, "text": text})
            if response.status_code == 200:
                current = response.json()["session"]
            return response
        yield turn


def test_bridge_is_spoken_before_the_fixed_next_question(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", bridge="That sounds like a lot to manage", reply="Anything else?",
        facts=Facts(ability="independent")))
    body = ready("I get dressed on my own.", "one").json()
    assert body["session"]["question_id"] == "body_care"
    assert body["reply"] == "That sounds like a lot to manage. How do you manage washing and personal hygiene?"


def test_bridge_is_dropped_in_fast_mode(ready, monkeypatch):
    monkeypatch.setattr(settings, "warm_replies", False)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", bridge="Lovely", facts=Facts(ability="independent")))
    assert ready("Fine.", "one").json()["reply"] == "How do you manage washing and personal hygiene?"


def test_explain_keeps_the_explanation_and_saves_nothing(ready, monkeypatch):
    explanation = "This is about buttons, socks or shoes. Would you say it works alone, or does someone help?"
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(action="explain", reply=explanation))
    body = ready("What do you mean?", "one").json()
    assert body["reply"] == explanation and body["session"]["answers"] == {}


def test_two_unclear_answers_leave_the_point_open_and_move_on(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="explain", reply="Does it work alone, or does someone help?"))
    first = ready("Hm, I'm not sure.", "one").json()
    assert first["session"]["question_id"] == "dressing"
    second = ready("I really don't know.", "two").json()
    assert second["session"]["question_id"] == "body_care"
    answer = second["session"]["answers"]["dressing"]
    assert answer["status"] == "unknown" and "assessment visit" in answer["facts"]["unknown_reason"]
    assert second["reply"].startswith("No problem, let's simply leave that open.")
    assert second["reply"].endswith("How do you manage washing and personal hygiene?")


def test_open_details_keep_the_known_help(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="clarify", facts=Facts(ability="partial", physical_help=True)))
    ready("My son helps me with buttons.", "one")
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(action="explain", reply="Every day, or now and then?"))
    ready("Depends.", "two")
    body = ready("Hard to say.", "three").json()
    facts = body["session"]["answers"]["dressing"]["facts"]
    assert facts["ability"] == "partial" and facts["physical_help"] is True and facts["frequency"] == "unknown"
    assert body["session"]["question_id"] == "body_care"


def test_malformed_model_output_is_retried_then_asked_again_kindly(ready, monkeypatch):
    calls = []
    def broken(*_):
        calls.append(1)
        return "not json at all"
    monkeypatch.setattr(chat_providers, "call_tool", broken)
    response = ready("I need help with buttons.", "one")
    assert response.status_code == 200 and len(calls) == 2
    body = response.json()
    assert body["reply"].startswith("Sorry, I didn't quite catch that just now.")
    assert body["session"]["answers"] == {}


def test_failures_do_not_count_as_unclear_answers(ready, monkeypatch):
    monkeypatch.setattr(chat_providers, "call_tool", lambda *_: "{}{")
    for index in range(3):
        assert ready("I need help.", f"t{index}").json()["session"]["question_id"] == "dressing"


def test_unreachable_model_server_is_reported_as_unavailable(ready, monkeypatch):
    def refuse(*_):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(chat_providers, "call_tool", refuse)
    response = ready("I need help.", "one")
    assert response.status_code == 503 and response.json()["detail"]


def test_tool_schema_offers_bridge_and_explain():
    schema = chat.tool_schema()
    assert "bridge" in schema["properties"] and "explain" in schema["properties"]["action"]["enum"]
    assert "_failed" not in schema["properties"]


def test_explanation_ends_at_its_first_question(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="explain", reply="It is about buttons and shoes. Does it work alone? And how often?"))
    assert ready("Pardon?", "one").json()["reply"] == "It is about buttons and shoes. Does it work alone?"
