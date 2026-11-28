"""Synthetic provider tests: validate the privacy boundary and state authority."""
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app import assessment
from app.assessment_models import Facts
import app.conversation as chat
from app.config import settings
from app.main import app
from app.privacy_guard import PrivacyBlocked
from app import privacy_guard


@pytest.fixture
def interview(monkeypatch):
    monkeypatch.setattr(assessment, "store", assessment.AssessmentStore())
    monkeypatch.setattr(chat, "conversation", chat.Conversation())
    # The route imports the object, so use a fresh shared instance explicitly.
    import app.conversation_api as route
    monkeypatch.setattr(route, "conversation", chat.conversation)
    monkeypatch.setattr(settings, "openai_api_key", "synthetic-test-key")
    monkeypatch.setattr(settings, "mock_llm", False)
    with TestClient(app) as client:
        created = client.post("/api/assessment/start", json={"consent": True, "lang": "en"}).json()
        session = created["session"]
        headers = {"Authorization": f"Bearer {created['access_token']}"}
        yield client, session, headers


ASK_SUBJECT = "Are we talking about you, or about someone you care for?"


def test_pre_ready_questions_cannot_save_model_facts(interview, monkeypatch):
    client, session, headers = interview
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("Opening text must stay local"))
    result = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                         json={"revision": 0, "command_id": "before-ready", "text": "How does this work?"})
    assert result.status_code == 200
    assert result.json()["session"]["phase"] == "awaiting_ready"
    assert result.json()["session"]["answers"] == {}
    assert result.json()["session"]["revision"] == 0
    assert result.json()["reply"].endswith(ASK_SUBJECT)
    assert result.json()["redacted_text"] == ""


@pytest.mark.parametrize("lang,text,subject,expected", [
    ("en", "About me", {"kind": "self", "relation": None}, "How do you manage getting dressed and undressed?"),
    ("en", "Me, of course", {"kind": "self", "relation": None}, "How do you manage getting dressed and undressed?"),
    ("de", "Über mich", {"kind": "self", "relation": None}, "Wie klappt das An- und Ausziehen bei Ihnen?"),
    ("de", "Ich selbst", {"kind": "self", "relation": None}, "Wie klappt das An- und Ausziehen bei Ihnen?"),
    ("en", "About my mother", {"kind": "other", "relation": "mother"}, "How does your mother manage getting dressed and undressed?"),
    ("en", "I'm asking for my dad", {"kind": "other", "relation": "father"}, "How does your father manage getting dressed and undressed?"),
    ("de", "Meine Mutter", {"kind": "other", "relation": "mother"}, "Wie klappt das An- und Ausziehen bei Ihrer Mutter?"),
    ("de", "Es geht um meinen Mann", {"kind": "other", "relation": "husband"}, "Wie klappt das An- und Ausziehen bei Ihrem Mann?"),
])
def test_opening_answer_chooses_who_the_interview_is_about(interview, monkeypatch, lang, text, subject, expected):
    client, session, headers = interview
    if lang != session["lang"]:
        session = client.post(f"/api/assessment/{session['id']}/language", headers=headers,
                              json={"revision": session["revision"], "command_id": "language", "lang": lang}).json()
    monkeypatch.setattr(settings, "openai_api_key", "")
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("The opening must not call OpenAI"))
    monkeypatch.setattr(chat, "sanitize_for_external", lambda *_: pytest.fail("No external-bound text exists"))
    request = {"revision": session["revision"], "command_id": "subject", "text": text}
    result = client.post(f"/api/assessment/{session['id']}/turn", headers=headers, json=request)
    assert result.status_code == 200
    body = result.json()
    assert body["session"]["phase"] == "interview" and body["session"]["question_id"] == "dressing"
    assert body["session"]["subject"] == subject and body["session"]["answers"] == {}
    assert body["reply"] == expected and body["redacted_text"] == ""
    # The question list the browser shows is phrased the same way.
    shown = body["session"]["sections"][0]["questions"][0]["prompt"][lang]
    assert shown == expected
    retry = client.post(f"/api/assessment/{session['id']}/turn", headers=headers, json=request)
    assert retry.status_code == 200 and retry.json() == body


def test_someone_else_asks_who_then_phrases_questions_about_them(interview, monkeypatch):
    client, session, headers = interview
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("The opening must not call OpenAI"))
    first = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                        json={"revision": 0, "command_id": "else", "text": "About someone else"}).json()
    assert first["session"]["phase"] == "awaiting_ready" and first["reply"].startswith("Who is it")
    second = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                         json={"revision": first["session"]["revision"], "command_id": "who", "text": "My grandma Rosa"}).json()
    assert second["session"]["subject"] == {"kind": "other", "relation": "grandmother"}
    assert second["reply"] == "How does your grandmother manage getting dressed and undressed?"
    assert "Rosa" not in json.dumps(second)


@pytest.mark.parametrize("text,expected", [("Not yet.", "Of course. Take your time."),
                                          ("No", "Of course. Take your time."),
                                          ("Wait a moment please", "Of course. Take your time."),
                                          ("hmm", ASK_SUBJECT),
                                          ("Yes, definitely", "Gladly. " + ASK_SUBJECT),
                                          ("Me, my daughter helps me", "Just to be sure: are we talking about you, or about your daughter?"),
                                          ("Alice needs dressing help", ASK_SUBJECT)])
def test_opening_waits_for_a_clear_answer_and_omits_private_input(interview, monkeypatch, text, expected):
    client, session, headers = interview
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("Opening text must stay local"))
    result = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                         json={"revision": 0, "command_id": "wait", "text": text})
    assert result.status_code == 200
    body = result.json()
    assert body["session"]["phase"] == "awaiting_ready" and body["session"]["answers"] == {}
    assert body["session"]["revision"] == 0 and body["reply"] == expected
    assert body["redacted_text"] == "" and "Alice" not in result.text


def _start(client, session, headers, text):
    return client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                       json={"revision": session["revision"], "command_id": "subject-" + text, "text": text}).json()["session"]


def _turn(client, session, headers, snapshot, text, command):
    return client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                       json={"revision": snapshot["revision"], "command_id": command, "text": text})


def test_helper_doing_the_task_is_never_recorded_as_independent_without_asking(interview, monkeypatch):
    """The reported bug: "My daughter buys groceries" was saved as if the user managed alone."""
    client, session, headers = interview
    snapshot = _start(client, session, headers, "About me")
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", reply="Noted.", facts=Facts(ability="independent")))
    result = _turn(client, session, headers, snapshot, "My daughter buys groceries and medication herself.", "daughter")
    body = result.json()
    assert result.status_code == 200 and body["session"]["answers"] == {}
    assert body["session"]["revision"] == snapshot["revision"]
    assert body["reply"] == "Just to check: do you do this yourself, or does your daughter do it for you?"
    # The clarifying answer goes to the model with the subject in context, and is then saved.
    seen = []

    def dependent(current, text):
        seen.append(current.subject.model_dump())
        return chat.Proposal(action="clarify", reply="How often?", facts=Facts(ability="dependent", physical_help=True))

    monkeypatch.setattr(chat, "propose", dependent)
    after = _turn(client, session, headers, body["session"], "She does it for me, I can't go out.", "clarified").json()
    assert seen == [{"kind": "self", "relation": None}]
    assert after["session"]["answers"]["dressing"]["facts"]["ability"] == "dependent"
    assert after["session"]["answers"]["dressing"]["facts"]["source"] == "self"


def test_helper_check_about_another_person_names_both(interview, monkeypatch):
    client, session, headers = interview
    snapshot = _start(client, session, headers, "About my mother")
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", reply="Noted.", facts=Facts(ability="independent")))
    body = _turn(client, session, headers, snapshot, "I do that every morning.", "mine").json()
    assert body["reply"] == "Just to check: does your mother do this without help, or do you do it?"
    assert body["session"]["answers"] == {}


def test_answer_about_a_different_person_asks_and_continues_when_the_same(interview, monkeypatch):
    client, session, headers = interview
    snapshot = _start(client, session, headers, "About me")
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(action="check_subject", reply="?", facts=Facts()))
    body = _turn(client, session, headers, snapshot, "My mother cannot dress herself.", "mismatch").json()
    assert body["session"]["subject_check"] is True
    assert body["reply"] == "Just to be sure: are we talking about you, or about your mother?"
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("Confirming the person stays local"))
    same = _turn(client, session, headers, body["session"], "About me", "same").json()
    assert same["session"]["subject_check"] is False and same["session"]["subject"]["kind"] == "self"
    assert same["reply"] == "Thanks, then let's continue. How do you manage getting dressed and undressed?"


def test_changing_the_person_restarts_from_the_first_question(interview, monkeypatch):
    client, session, headers = interview
    snapshot = _start(client, session, headers, "About me")
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", reply="Thanks.", facts=Facts(physical_help=False, guidance=False, supervision=False)))
    saved = _turn(client, session, headers, snapshot, "No help needed.", "first").json()
    assert saved["session"]["question_id"] == "body_care" and "dressing" in saved["session"]["answers"]
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(action="check_subject", reply="?", facts=Facts()))
    checked = _turn(client, session, headers, saved["session"], "My father needs help showering.", "mismatch").json()
    restarted = _turn(client, session, headers, checked["session"], "It is about my father", "switch").json()
    assert restarted["session"]["subject"] == {"kind": "other", "relation": "father"}
    assert restarted["session"]["answers"] == {} and restarted["session"]["question_id"] == "dressing"
    assert restarted["reply"] == ("Thanks for clarifying. Then I'll start again from the beginning, this time about "
                                  "your father. How does your father manage getting dressed and undressed?")


def test_model_context_names_the_subject_and_follow_ups_use_third_person(interview, monkeypatch):
    client, session, headers = interview
    snapshot = _start(client, session, headers, "About my wife")
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    contexts = []

    def capture(current, text):
        contexts.append(chat.next_observation(current))
        return chat.Proposal(action="clarify", reply="What kind of help does she need?", facts=Facts(ability="partial"))

    monkeypatch.setattr(chat, "propose", capture)
    body = _turn(client, session, headers, snapshot, "She struggles with buttons.", "partial").json()
    assert body["session"]["answers"]["dressing"]["facts"]["source"] == "relative"
    focused = chat.next_observation(chat.SessionSnapshot.model_validate(body["session"]))
    assert focused["question"] == "How do others help your wife with it – by lending a hand, by reminding, or by simply staying nearby to be safe?"


def test_privacy_block_never_calls_provider_or_changes_state(interview, monkeypatch):
    client, session, headers = interview
    session = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    calls = []

    def reject(_):
        raise PrivacyBlocked(422, "Please answer again without private identifiers.")

    monkeypatch.setattr(chat, "sanitize_for_external", reject)
    monkeypatch.setattr(chat, "propose", lambda *_: calls.append("network"))
    result = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                         json={"revision": session["revision"], "command_id": "blocked", "text": "synthetic private identifier"})
    assert result.status_code == 422
    assert result.headers["X-Privacy-Status"] == "blocked"
    assert "synthetic private identifier" not in result.text
    assert calls == []
    current = client.get(f"/api/assessment/{session['id']}", headers=headers).json()
    assert current["answers"] == {} and current["revision"] == session["revision"]


def test_unavailable_privacy_filter_is_closed(interview, monkeypatch):
    client, session, headers = interview
    session = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()

    def unavailable(_):
        raise PrivacyBlocked(503, "The local privacy filter is unavailable. Use the structured form.")

    monkeypatch.setattr(chat, "sanitize_for_external", unavailable)
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("External request attempted"))
    result = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                         json={"revision": session["revision"], "command_id": "unavailable", "text": "She needs help."})
    assert result.status_code == 503
    assert result.headers["X-Privacy-Status"] == "unavailable"


def test_partial_answer_clarifies_and_retry_is_idempotent(interview, monkeypatch):
    client, session, headers = interview
    current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    calls = []
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text.replace("Alice", "[PRIVATE_PERSON]"))

    def propose(snapshot, text):
        calls.append(text)
        return chat.Proposal(action="clarify", reply="What help is needed, and how often?",
                             facts=Facts(ability="partial"))

    monkeypatch.setattr(chat, "propose", propose)
    payload = {"revision": current["revision"], "command_id": "partial", "text": "Alice needs some help."}
    first = client.post(f"/api/assessment/{session['id']}/turn", headers=headers, json=payload)
    assert first.status_code == 200
    body = first.json()
    assert body["privacy_redacted"] and "Alice" not in first.text
    assert body["session"]["question_id"] == "dressing"
    assert body["session"]["answers"]["dressing"]["status"] == "partial"
    assert body["reply"] == "How do others help you with it – by lending a hand, by reminding you, or by simply staying nearby to be safe?"
    assert body["session"]["answers"]["dressing"]["facts"]["physical_help"] is None
    retry = client.post(f"/api/assessment/{session['id']}/turn", headers=headers, json=payload)
    assert retry.status_code == 200 and retry.json()["session"]["revision"] == body["session"]["revision"]
    assert calls == ["[PRIVATE_PERSON] needs some help."]
    stale = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                        json={**payload, "command_id": "stale"})
    assert stale.status_code == 409 and len(calls) == 1
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="clarify", reply="Do they need reminders? How often? Why?", facts=Facts(physical_help=True)))
    next_turn = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
        json={"revision": body["session"]["revision"], "command_id": "next-detail", "text": "Yes, someone helps physically."})
    assert next_turn.status_code == 200
    assert next_turn.json()["reply"] == "Roughly how often is that needed – every day, or more now and then?"
    facts = next_turn.json()["session"]["answers"]["dressing"]["facts"]
    assert facts["ability"] == "partial" and facts["physical_help"] is True
    assert facts["guidance"] is None and facts["frequency"] is None


@pytest.mark.parametrize("lang,reply", [("en", "What help is needed, and how often?"),
                                       ("en", "What help is needed? Why is it needed?"),
                                       ("de", "Welche Hilfe ist nötig, und wie oft?"),
                                       ("de", "Welche Hilfe ist nötig? Warum ist sie nötig?")])
def test_stacked_provider_questions_become_one_missing_observation(interview, monkeypatch, lang, reply):
    client, session, headers = interview
    created = assessment.store.create(lang)
    current = assessment.store.ready(created.session.id, created.access_token, 0, "ready")
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(action="clarify", reply=reply, facts=Facts(ability="partial")))
    result = chat.conversation.turn(current.id, created.access_token, chat.TurnRequest(
        revision=current.revision, command_id="one-detail", text="Some help is needed."))
    expected = ("Wie hilft man Ihnen dabei – packt jemand mit an, erinnert Sie jemand, oder ist einfach jemand zur Sicherheit in der Nähe?"
                if lang == "de" else "How do others help you with it – by lending a hand, by reminding you, or by simply staying nearby to be safe?")
    assert result.reply == expected and result.reply.count("?") == 1
    assert result.session.answers["dressing"].facts.ability == "partial"
    assert result.session.answers["dressing"].facts.physical_help is None


def test_unknown_stays_unknown_and_review_rejects_late_turn(interview, monkeypatch):
    client, session, headers = interview
    current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="unknown", reply="We will record that this is unknown.",
        facts=Facts(unknown_reason="The relative does not observe this activity", source="relative")))
    for index in range(len(assessment.SECTIONS[0].questions)):
        response = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
            json={"revision": current["revision"], "command_id": f"unknown-{index}", "text": "I don't know; I only visit during the day."})
        assert response.status_code == 200
        current = response.json()["session"]
    assert current["phase"] == "section_review"
    assert all(value["status"] == "unknown" and value["facts"]["ability"] == "unknown" for value in current["answers"].values())
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("Review gate bypassed"))
    retry = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
        json={"revision": current["revision"] - 1, "command_id": f"unknown-{len(assessment.SECTIONS[0].questions) - 1}", "text": "I don't know; I only visit during the day."})
    assert retry.status_code == 200 and retry.json()["session"]["revision"] == current["revision"]
    late = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
        json={"revision": current["revision"], "command_id": "late", "text": "Continue anyway"})
    assert late.status_code == 409


def test_clarification_cannot_complete_even_with_all_structured_fields(interview, monkeypatch):
    client, session, headers = interview
    current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    complete = Facts(ability="independent", physical_help=False, guidance=False, supervision=False,
                     frequency="not_applicable", reason="Manages without help", source="relative",
                     tasks={key: "independent" for key in assessment.QUESTIONS["dressing"].subtasks})
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="clarify", reply="You also mentioned reminders. Could you explain?", facts=complete))
    response = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
        json={"revision": current["revision"], "command_id": "still-unclear", "text": "Reported independent, but reminders may be necessary."})
    assert response.status_code == 200
    state = response.json()["session"]
    assert state["question_id"] == "dressing" and state["phase"] == "interview"
    assert state["answers"]["dressing"]["status"] == "partial"
    assert "Could you explain?" in response.json()["reply"]


def test_browser_language_racing_provider_result_rejects_stale_reply(interview, monkeypatch):
    client, session, headers = interview
    token = headers["Authorization"].split(" ", 1)[1]
    session = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    def propose(snapshot, text):
        assessment.store.set_language(session["id"], token, snapshot.revision, "language-while-waiting", "de")
        return chat.Proposal(action="answer_question", reply="This was based on the old phase.", facts=Facts())
    monkeypatch.setattr(chat, "propose", propose)
    response = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
        json={"revision": session["revision"], "command_id": "language-race", "text": "How does this work?"})
    assert response.status_code == 409
    assert assessment.store.get(session["id"], token).phase == "interview"


def test_finish_deletes_retry_cache_and_polling_does_not_extend_cache_expiry(interview, monkeypatch):
    client, session, headers = interview
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="answer_question", reply="Press Ready to begin.", facts=Facts()))
    response = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
        json={"revision": 0, "command_id": "cached", "text": "What happens next?"})
    assert response.status_code == 200 and session["id"] in chat.conversation._turns
    expiry = chat.conversation._turns[session["id"]].expires_at
    client.get(f"/api/assessment/{session['id']}", headers=headers)
    assert chat.conversation._turns[session["id"]].expires_at == expiry
    assert client.delete(f"/api/assessment/{session['id']}", headers=headers).status_code == 204
    assert session["id"] not in chat.conversation._turns


@pytest.mark.parametrize("start_ready,action", [(False, "answer_question"), (True, "clarify")])
def test_successful_no_fact_turn_refreshes_activity_and_cache_lifetime(monkeypatch, start_ready, action):
    now = [100.0]
    store = assessment.AssessmentStore(ttl_seconds=30, clock=lambda: now[0])
    monkeypatch.setattr(assessment, "store", store)
    monkeypatch.setattr(chat, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(settings, "openai_api_key", "synthetic-test-key")
    monkeypatch.setattr(settings, "mock_llm", False)
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action=action, reply="Here is an explanation of this question.", facts=Facts()))
    created = store.create("en")
    snapshot = created.session
    if start_ready:
        snapshot = store.ready(snapshot.id, created.access_token, 0, "ready")
    now[0] = 120
    conversation = chat.Conversation()
    request = chat.TurnRequest(revision=snapshot.revision, command_id="successful-turn", text="Could you explain?")
    response = conversation.turn(snapshot.id, created.access_token, request)
    assert response.session.revision == snapshot.revision
    assert response.session.expires_in_seconds == 30
    assert response.session.answers == {}
    assert conversation._turns[snapshot.id].expires_at == 150
    now[0] = 140
    assert store.get(snapshot.id, created.access_token).expires_in_seconds == 10
    retry = conversation.turn(snapshot.id, created.access_token, request)
    assert retry.session.expires_in_seconds == 10
    assert conversation._turns[snapshot.id].expires_at == 150
    now[0] = 150
    conversation.cleanup()
    assert snapshot.id not in conversation._turns
    assert store.cleanup() == 1


def test_actual_local_guard_filters_initial_turn_and_known_context_before_transport(interview, monkeypatch):
    client, session, headers = interview
    current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    captured = []
    def local_detect(text):
        spans, cursor = [], 0
        while "Alice" in text[cursor:]:
            start = text.index("Alice", cursor)
            spans.append({"label": "private_person", "start": start, "end": start + 5, "text": "Alice"})
            cursor = start + 5
        return {"schema_version": 1, "summary": {"decoded_mismatch": False}, "text": text,
                "detected_spans": spans, "redacted_text": "untrusted output", "warning": None}
    monkeypatch.setattr(privacy_guard, "_detector", lambda: SimpleNamespace(redact=local_detect))
    class Provider:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def post(self, url, **kwargs):
            encoded = json.dumps(kwargs["json"])
            assert "Alice" not in encoded
            assert "[PRIVATE_PERSON]" in encoded
            captured.append(encoded)
            proposal = {"action": "clarify", "reply": "How often is help needed?", "facts": {"ability": "partial"}}
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"choices": [{"message": {
                "tool_calls": [{"function": {"name": "record_interview_turn", "arguments": json.dumps(proposal)}}]}}]})
    monkeypatch.setattr(chat.httpx, "Client", Provider)
    first = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
        json={"revision": current["revision"], "command_id": "first-real-guard", "text": "Alice needs some dressing help."})
    assert first.status_code == 200
    current = first.json()["session"]
    assert current["answers"]["dressing"]["facts"]["source_quote"] == "[PRIVATE_PERSON] needs some dressing help."
    second = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
        json={"revision": current["revision"], "command_id": "second-real-guard", "text": "Alice needs reminders daily."})
    assert second.status_code == 200 and len(captured) == 2


def test_all_patient_context_filtered_before_http_client(monkeypatch):
    store = assessment.AssessmentStore()
    created = store.create("en")
    snapshot = store.ready(created.session.id, created.access_token, 0, "ready")
    snapshot = store.answer(snapshot.id, created.access_token, snapshot.revision, "partial", "dressing",
                            Facts(reason="Alice needs reminders", ability="partial"))
    events = []

    def sanitize(text):
        events.append("filter")
        return text.replace("Alice", "[PRIVATE_PERSON]")

    class Provider:
        def __init__(self, **kwargs):
            events.append("client")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, **kwargs):
            events.append("post")
            payload = kwargs["json"]
            assert "Alice" not in json.dumps(payload)
            assert "[PRIVATE_PERSON]" in json.dumps(payload)
            assert payload["store"] is False
            proposal = {"action": "clarify", "reply": "How often are reminders needed?", "facts": {}}
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"choices": [{"message": {
                "tool_calls": [{"function": {"name": "record_interview_turn", "arguments": json.dumps(proposal)}}]}}]})

    monkeypatch.setattr(chat, "sanitize_for_external", sanitize)
    monkeypatch.setattr(chat.httpx, "Client", Provider)
    result = chat.propose(snapshot, "She needs help choosing clothes.")
    assert result.action == "clarify"
    assert events.index("filter") < events.index("client") < events.index("post")


def test_invalid_input_is_not_echoed(interview):
    client, session, headers = interview
    response = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                          json={"revision": "synthetic-private-value", "command_id": "bad", "text": "hello"})
    assert response.status_code == 422
    assert "synthetic-private-value" not in response.text
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("status,expected", [(429, "usage or credit"), (401, "credentials"),
                                             (400, "configured model"), (500, "temporarily unavailable")])
def test_provider_errors_are_actionable_without_echoing_provider_content(monkeypatch, status, expected):
    started = assessment.AssessmentStore().create("en")
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)

    class Provider:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, **kwargs):
            response = chat.httpx.Response(status, request=chat.httpx.Request("POST", url),
                                           json={"error": {"message": "synthetic-private-provider-content"}})
            return response

    monkeypatch.setattr(chat.httpx, "Client", Provider)
    with pytest.raises(assessment.AssessmentError) as failure:
        chat.propose(started.session, "What happens next?")
    assert failure.value.status_code == 503
    assert failure.value.reason == ("ai_limit" if status == 429 else "ai_unavailable")
    assert expected in failure.value.detail
    assert "synthetic-private-provider-content" not in failure.value.detail


@pytest.mark.parametrize("lang,prefix", [("en", "Let me make sure I understood."), ("de", "Damit ich es richtig verstehe:")])
def test_rejected_model_facts_ask_for_clarification_instead_of_failing(interview, monkeypatch, lang, prefix):
    client, session, headers = interview
    if lang != session["lang"]:
        session = client.post(f"/api/assessment/{session['id']}/language", headers=headers,
                              json={"revision": session["revision"], "command_id": "language", "lang": lang}).json()
    current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": session["revision"], "command_id": "ready"}).json()
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    # Contradictory: independent but needing physical help. The store rejects it.
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", reply="Thanks, noted.", facts=Facts(ability="independent", physical_help=True)))
    result = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                         json={"revision": current["revision"], "command_id": "contradiction", "text": "She does it alone but I help."})
    assert result.status_code == 200
    body = result.json()
    assert body["reply"].startswith(prefix) and "noted" not in body["reply"]
    assert body["session"]["answers"] == {} and body["session"]["revision"] == current["revision"]


def test_provider_failures_carry_a_reason_code(interview, monkeypatch):
    client, session, headers = interview
    current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)

    def broken(*_):
        raise assessment.AssessmentError(502, "The assistant could not process this answer.", "assistant_failed")

    monkeypatch.setattr(chat, "propose", broken)
    result = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                         json={"revision": current["revision"], "command_id": "broken", "text": "She needs help."})
    assert result.status_code == 502 and result.headers["X-Error-Reason"] == "assistant_failed"


def test_no_help_needed_completes_the_question_without_follow_ups(interview, monkeypatch):
    client, session, headers = interview
    current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    # Even if the model only rules out each kind of help, nothing more is asked.
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", reply="Understood, no help is needed.",
        facts=Facts(physical_help=False, guidance=False, supervision=False)))
    result = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                         json={"revision": current["revision"], "command_id": "no-help", "text": "No, no help is required."})
    body = result.json()
    assert result.status_code == 200 and body["session"]["question_id"] == "body_care"
    facts = body["session"]["answers"]["dressing"]["facts"]
    assert facts["ability"] == "independent" and facts["frequency"] == "not_applicable" and facts["source"] == "self"
    assert body["reply"] == assessment.QUESTIONS["body_care"].prompt.en and "you" in body["reply"]


def test_clarification_does_not_recap_the_answer(interview, monkeypatch):
    client, session, headers = interview
    current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="clarify", reply="Thank you. So you need help with buttons every morning. What is it that makes this hard for you?",
        facts=Facts(ability="partial", physical_help=True, frequency="daily")))
    result = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                         json={"revision": current["revision"], "command_id": "recap", "text": "I need help with buttons every morning."})
    assert result.json()["reply"] == "What is it that makes this hard for you?"
    assert result.json()["session"]["missing_fields"] == ["reason"]


def test_missing_reply_from_a_local_model_falls_back_to_the_next_question(interview, monkeypatch):
    """Qwen (local) sometimes returns facts without a reply; the backend asks the next item itself."""
    client, session, headers = interview
    current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal.model_validate(
        {"action": "clarify", "facts": {"ability": "partial", "physical_help": True}}))
    response = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
        json={"revision": current["revision"], "command_id": "no-reply", "text": "Ich brauche Hilfe beim Anziehen."})
    assert response.status_code == 200
    body = response.json()
    assert body["reply"].endswith("?") and body["session"]["question_id"] == "dressing"
    assert body["reply"] == chat.next_observation(chat.SessionSnapshot.model_validate(body["session"]))["question"]


def test_lenient_parse_drops_only_invalid_parts():
    raw = json.dumps({"action": "save", "facts": {"ability": "selbststaendig", "physical_help": True,
                      "frequency": "daily", "invented": 1, "tasks": {"washing": "dependent", "teeth_or_dentures": "maybe"}}})
    proposal = chat._parse_proposal(raw)
    assert proposal.action == "save" and proposal.reply == ""
    assert proposal.facts.ability is None and proposal.facts.physical_help is True and proposal.facts.frequency == "daily"
    assert proposal.facts.tasks == {"washing": "dependent"}


def test_stale_copied_question_is_replaced(interview, monkeypatch):
    client, session, headers = interview
    current = client.post(f"/api/assessment/{session['id']}/ready", headers=headers,
                          json={"revision": 0, "command_id": "ready"}).json()
    snapshot = chat.SessionSnapshot.model_validate(current)
    copied = chat.next_observation(snapshot)["question"]
    monkeypatch.setattr(chat, "sanitize_for_external", lambda text: text)
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal.model_validate(
        {"action": "clarify", "reply": copied, "facts": {"ability": "partial", "physical_help": True}}))
    body = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
        json={"revision": current["revision"], "command_id": "stale", "text": "Ich brauche Hilfe beim Anziehen."}).json()
    assert body["reply"] != copied and body["reply"].endswith("?")


def test_tool_schema_is_flat_for_small_models():
    text = json.dumps(chat.tool_schema())
    assert "$ref" not in text and "$defs" not in text and '"null"' not in text
    assert chat.tool_schema()["properties"]["facts"]["properties"]["ability"]["enum"][0] == "independent"


def test_lenient_parse_unwraps_a_facts_object():
    proposal = chat._parse_proposal(json.dumps({"action": "save", "facts": {"Facts": {"ability": "independent", "source": "relative"}}}))
    assert proposal.facts.ability == "independent" and proposal.facts.source == "relative"
