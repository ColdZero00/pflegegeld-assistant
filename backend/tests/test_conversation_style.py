"""Warm replies, explanations, the skip rule and calm handling of model failures."""
from fastapi.testclient import TestClient
import httpx
import pytest

from app import assessment, chat_providers, debug_log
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


def test_bridge_cannot_add_an_extra_question(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", bridge="Could you tell me more?", facts=Facts(ability="independent")))
    body = ready("I manage on my own.", "one").json()
    assert body["session"]["question_id"] == "body_care"
    assert body["reply"] == body["session"]["active_prompt"]["en"]


def test_transition_topic_respects_selected_repeats_and_review():
    store = assessment.AssessmentStore()
    created = store.create("en")
    current = store.ready(created.session.id, created.access_token, 0, "ready")
    for question in assessment.SECTIONS[0].questions:
        current = store.unknown(current.id, created.access_token, current.revision, question.id,
                                question.id, "Fictional activity not observed", "self")
    current = store.repeat_section(current.id, created.access_token, current.revision, "repeat",
                                   current.section_id, ["dressing", "medication"])
    assert chat._next_topic(current) == assessment.QUESTIONS["medication"].label.en
    current = store.unknown(current.id, created.access_token, current.revision, "repeat-dressing",
                            "dressing", "Still unobserved", "self")
    assert current.question_id == "medication" and chat._next_topic(current) == "section review"


def test_quiet_retry_with_valid_facts_advances_without_extra_user_question(ready, monkeypatch):
    responses = iter(["not JSON", '{"action":"clarify","facts":{"ability":"independent"}}'])
    calls = []
    def propose(*_):
        calls.append(1)
        return next(responses)
    monkeypatch.setattr(chat_providers, "call_tool", propose)
    body = ready("I manage all of it myself.", "one").json()
    assert len(calls) == 2 and body["session"]["question_id"] == "body_care"
    assert body["session"]["answers"]["dressing"]["status"] == "pending_review"
    assert not body["session"]["clarification_used"]


def test_explain_adds_plain_wording_to_the_single_server_clarification(ready, monkeypatch):
    explanation = "This is about buttons, socks or shoes. Would you say it works alone, or does someone help?"
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(action="explain", reply=explanation))
    body = ready("What do you mean?", "one").json()
    assert body["reply"].startswith(chat._PLAIN_FIELDS["ability"][1])
    assert body["reply"].endswith(body["session"]["active_prompt"]["en"])
    assert body["reply"].count("?") == 1
    assert body["session"]["clarification_used"] is True
    assert body["session"]["answers"]["dressing"]["facts"]["ability"] is None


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


def test_open_details_keep_supported_facts_and_mark_the_activity_unknown(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="clarify", facts=Facts(ability="partial", physical_help=True)))
    ready("My son helps me with buttons.", "one")
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(action="explain", reply="Every day, or now and then?"))
    body = ready("Depends.", "two").json()
    facts = body["session"]["answers"]["dressing"]["facts"]
    assert facts["ability"] == "unknown" and facts["physical_help"] is True and facts["frequency"] is None
    assert body["session"]["answers"]["dressing"]["status"] == "unknown"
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
    assert body["session"]["clarification_used"]
    assert body["session"]["answers"]["dressing"]["facts"]["ability"] is None


def test_repeated_malformed_replies_cannot_bypass_the_clarification_limit(ready, monkeypatch):
    monkeypatch.setattr(chat_providers, "call_tool", lambda *_: "{}{")
    first = ready("I need help.", "first").json()
    assert first["session"]["question_id"] == "dressing" and first["session"]["clarification_used"]
    second = ready("I need help.", "second").json()
    assert second["session"]["question_id"] == "body_care"
    assert second["session"]["answers"]["dressing"]["status"] == "unknown"


def test_transport_timeouts_leave_the_fsm_unchanged_for_retry(ready, monkeypatch):
    def timeout(*_):
        raise httpx.ReadTimeout("Synthetic timeout")
    monkeypatch.setattr(chat_providers, "call_tool", timeout)
    for index in range(2):
        assert ready("I need help.", f"failed-{index}").status_code == 502
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(facts=Facts(), action="clarify"))
    body = ready("Still hard to explain.", "retry").json()
    assert body["session"]["question_id"] == "dressing" and body["session"]["clarification_used"]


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


def test_explanations_cannot_inject_extra_questions(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="explain", reply="It is about buttons and shoes. Does it work alone? And how often?"))
    body = ready("Pardon?", "one").json()
    assert body["reply"].count("?") == 1 and "And how often?" not in body["reply"]
    assert body["reply"].endswith(body["session"]["active_prompt"]["en"])


def test_skip_and_dont_know_record_unknown_and_move_on(monkeypatch):
    monkeypatch.setattr(assessment, "store", assessment.AssessmentStore())
    monkeypatch.setattr(chat, "conversation", chat.Conversation())
    import app.conversation_api as route
    monkeypatch.setattr(route, "conversation", chat.conversation)
    with TestClient(app) as client:
        created = client.post("/api/assessment/start", json={"consent": True, "lang": "de"}).json()
        session, headers = created["session"], {"Authorization": f"Bearer {created['access_token']}"}
        before = client.post(f"/api/assessment/{session['id']}/skip", headers=headers,
                             json={"revision": session["revision"], "command_id": "early", "kind": "skip"})
        assert before.status_code == 409  # nothing to skip before the first question
        current = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                              json={"revision": session["revision"], "command_id": "who", "text": "Über mich"}).json()["session"]
        skipped = client.post(f"/api/assessment/{session['id']}/skip", headers=headers,
                              json={"revision": current["revision"], "command_id": "s1", "kind": "skip"}).json()
        dressing = skipped["session"]["answers"]["dressing"]
        assert dressing["status"] == "unknown" and "übersprungen" in dressing["facts"]["unknown_reason"]
        assert skipped["session"]["question_id"] == "body_care"
        assert skipped["reply"].startswith("In Ordnung, diese Frage lassen wir aus.")
        unknown = client.post(f"/api/assessment/{session['id']}/skip", headers=headers,
                              json={"revision": skipped["session"]["revision"], "command_id": "s2", "kind": "dont_know"}).json()
        assert "wusste es nicht" in unknown["session"]["answers"]["body_care"]["facts"]["unknown_reason"]
        assert unknown["session"]["question_id"] == "medication"
        assert unknown["reply"].startswith("Kein Problem")


def test_discussion_is_not_persisted_to_session_logs(ready, monkeypatch, tmp_path):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", bridge="Good to hear", facts=Facts(ability="independent")))
    body = ready("Ich ziehe mich allein an, Frau Muster hilft nie.", "one").json()
    files = list((tmp_path / "sessions").glob("*.jsonl"))
    assert not files
    assert body["session"]["question_id"] == "body_care"


def test_bridge_in_the_wrong_language_is_dropped(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", bridge="Es sieht so aus, als könnte Ihre Mutter sich selbst anziehen. Das ist gut zu wissen.",
        facts=Facts(ability="independent")))
    body = ready("She can dress herself.", "one").json()  # the session language is English
    assert body["reply"] == "How do you manage washing and personal hygiene?"


def test_follow_ups_invite_a_story_with_activity_examples():
    for question_id, fields in chat._STORY.items():
        for field, variants in fields.items():
            for text in variants:
                assert text.count("?") == 1, (question_id, field, text)
                assert "a little help" not in text and "ein bisschen Hilfe" not in text
    mother = chat._SubjectModel(kind="other", relation="mother")
    assert chat._story_prompt("toilet", "ability", mother, "de").startswith("Ich frage das ganz sachlich")
    assert "Ihrer Mutter" in chat._story_prompt("toilet", "ability", mother, "de")
    assert "your mother" in chat._story_prompt("body_care", "ability", mother, "en")


def test_dementia_finding_is_only_recorded_when_the_person_talks_about_one():
    assert chat._MEDICAL_FINDING.search("Der Arzt hat Demenz festgestellt")
    assert chat._MEDICAL_FINDING.search("The doctor said it's early Alzheimer's")
    assert not chat._MEDICAL_FINDING.search("Sie kann ein, zwei Stunden allein bleiben")
    assert chat._YES_NO.search("Nein, das nicht") and chat._YES_NO.search("Yes")


def test_clear_answer_is_handled_by_rules_without_the_big_model(ready, monkeypatch, tmp_path):
    import json
    path = tmp_path / "timing.jsonl"
    monkeypatch.setattr(settings, "debug_timing", True)
    monkeypatch.setattr(settings, "debug_log_path", str(path))
    monkeypatch.setattr(settings, "fast_engine", True)
    monkeypatch.setattr(settings, "fast_llm_model", "")  # tier 2 off: rules only
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("The big model must not be called"))
    body = ready("I get dressed on my own, no problem.", "one").json()
    assert body["session"]["question_id"] == "body_care"
    assert body["session"]["answers"]["dressing"]["facts"]["ability"] == "independent"
    debug_log.flush()
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    turn = next(event for event in events if event.get("event") == "request_end")
    assert turn["notes"]["engine"] == "rules"
    assert "I get dressed" not in path.read_text(encoding="utf-8")


def test_unclear_answer_falls_through_to_the_big_model(ready, monkeypatch, tmp_path):
    import json
    path = tmp_path / "timing.jsonl"
    monkeypatch.setattr(settings, "debug_timing", True)
    monkeypatch.setattr(settings, "debug_log_path", str(path))
    monkeypatch.setattr(settings, "fast_engine", True)
    monkeypatch.setattr(settings, "fast_llm_model", "")
    calls = []
    def big(*args):
        calls.append(args)
        return chat.Proposal(action="save", facts=Facts(ability="partial", physical_help=True, frequency="daily", reason="arthritis"))
    monkeypatch.setattr(chat, "propose", big)
    ready("Mostly alone, but my daughter helps with buttons every morning.", "one")
    assert len(calls) == 1
    debug_log.flush()
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert next(event for event in events if event.get("event") == "request_end")["notes"]["engine"] == "large_model"
    assert "daughter" not in path.read_text(encoding="utf-8")


def test_answer_bank_keeps_its_engine_and_timings_without_retaining_the_answer(ready, monkeypatch, tmp_path):
    import json
    from app import answer_bank
    example = next(example for example in answer_bank.load() if example.question_id == "dressing" and
                   example.focus == "ability" and example.lang == "en" and example.person == "self" and
                   example.facts.get("ability") == "partial")
    path = tmp_path / "timing.jsonl"
    monkeypatch.setattr(settings, "debug_timing", True)
    monkeypatch.setattr(settings, "debug_log_path", str(path))
    monkeypatch.setattr(settings, "fast_engine", True)
    monkeypatch.setattr(settings, "fast_llm_model", "")
    monkeypatch.setattr(chat, "propose", lambda *_: pytest.fail("The answer bank should handle its exact example"))
    assert ready(example.text, "bank-answer").status_code == 200
    debug_log.flush()
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    end = next(row for row in rows if row.get("event") == "request_end")
    assert end["notes"]["engine"] == "answer_bank"
    assert {step["name"] for step in end["steps"]} >= {"fast_rules", "answer_bank", "answer_bank_match"}
    assert example.text not in path.read_text(encoding="utf-8")


def test_legacy_answer_log_setting_cannot_enable_content_persistence(ready, monkeypatch, tmp_path):
    from app.config import Settings
    monkeypatch.setenv("SESSION_LOG", "true")
    monkeypatch.setenv("SESSION_LOG_DIR", str(tmp_path / "sessions"))
    assert "session_log" not in Settings(_env_file=None).model_dump()
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(action="save", facts=Facts(ability="independent")))
    ready("Ich ziehe mich allein an.", "one")
    files = list((tmp_path / "sessions").glob("*.jsonl"))
    assert not files


def test_gibberish_gets_an_honest_did_not_understand_not_thanks_and_a_guess(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="clarify", bridge="Thank you for sharing that. It seems she needs clothes placed for her.", facts=Facts()))
    body = ready("Why is it like this? It's like if we had to put it in front of us.", "one").json()
    assert body["session"]["question_id"] == "dressing" and body["session"]["clarification_used"]
    assert "Thank you for sharing" not in body["reply"] and "seems" not in body["reply"]
    assert any(body["reply"].startswith(option) for option in chat._NOT_UNDERSTOOD["en"])


def test_a_guessing_bridge_is_dropped_but_a_clear_partial_answer_is_not_called_not_understood(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="clarify", bridge="It sounds like buttons are probably hard.", facts=Facts(physical_help=True)))
    body = ready("My son helps with buttons.", "one").json()
    assert "probably" not in body["reply"]
    assert not any(body["reply"].startswith(option) for option in chat._NOT_UNDERSTOOD["en"])


def test_model_saying_cannot_do_it_at_all_is_daily_without_asking_how_often(ready, monkeypatch):
    monkeypatch.setattr(chat, "propose", lambda *_: chat.Proposal(
        action="save", facts=Facts(ability="dependent", reason="Both arms are broken.")))
    body = ready("Since both of her arms are broken, she cannot get dressed by herself at all.", "one").json()
    dressing = body["session"]["answers"]["dressing"]
    assert dressing["facts"]["frequency"] == "daily" and dressing["facts"]["physical_help"] is True
    assert body["session"]["question_id"] == "body_care"


def test_model_reply_privacy_filter_only_sees_new_free_text(monkeypatch):
    seen = []
    def fake_filter(component, text):
        seen.append(text)
        return text.replace("Maria", "[PRIVATE_PERSON]")
    monkeypatch.setattr(chat, "sanitize_for", fake_filter)
    raw = ('{"action":"save","bridge":"Thanks, Maria helps a lot.","reply":"","facts":{"ability":"partial",'
           '"physical_help":true,"reason":"I hold her arm at the tub.","frequency":"daily"}}')
    result = chat._filter_proposal_text(raw, ("Hmm, I hold her arm at the tub.", "{}"))
    assert seen == ["Thanks, Maria helps a lot."]          # one pass, only the new text, no JSON
    assert result.bridge == "Thanks, [PRIVATE_PERSON] helps a lot."
    assert result.facts.reason == "I hold her arm at the tub." and result.facts.ability == "partial"
    assert chat._filter_proposal_text("not json at all", ("x",)) is None
