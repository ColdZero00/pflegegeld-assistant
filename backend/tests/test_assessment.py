"""Synthetic lifecycle/security tests; no audio, external API or patient data."""
import base64
from concurrent.futures import ThreadPoolExecutor
import re
import zlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import assessment
from app.assessment import AssessmentError, AssessmentStore, QUESTIONS
from app.assessment_api import router
from app.assessment_models import Facts, Localized
from app.assessment_report import build_assessment_pdf


def independent(question_id, **updates):
    return {"ability": "independent", "physical_help": False, "guidance": False,
            "supervision": False, "frequency": "not_applicable", "reason": "Manages without help",
            "source": "relative", "source_quote": "Fictional observation: manages independently.",
            "tasks": {key: "independent" for key in QUESTIONS[question_id].subtasks},
            **({"diagnosed_dementia": False} if question_id == "supervision" else {}), **updates}


def begin(store):
    started = store.create("en")
    return started.access_token, store.ready(started.session.id, started.access_token, 0, "ready")


def answer(store, token, snapshot, facts=None):
    return store.answer(snapshot.id, token, snapshot.revision, f"answer-{snapshot.revision}",
                        snapshot.question_id, facts or independent(snapshot.question_id))


def complete_section(store, token, snapshot):
    while snapshot.phase == "interview":
        snapshot = answer(store, token, snapshot)
    return snapshot


def complete(store, token, snapshot):
    while snapshot.phase != "completed":
        snapshot = complete_section(store, token, snapshot)
        snapshot = store.confirm_section(snapshot.id, token, snapshot.revision,
                                         f"confirm-{snapshot.revision}", snapshot.section_id)
    return snapshot


def test_backend_readiness_partial_merge_and_unknown_do_not_infer_independence():
    store = AssessmentStore()
    started = store.create("en")
    assert started.session.phase == "awaiting_ready" and started.session.question_id is None
    with pytest.raises(AssessmentError, match="only accepted"):
        store.answer(started.session.id, started.access_token, 0, "too-soon", "dressing", {})
    snapshot = store.ready(started.session.id, started.access_token, 0, "ready")
    snapshot = answer(store, started.access_token, snapshot, {"ability": "partial", "guidance": True,
                                                            "tasks": {"select_clothes": "partial"}})
    assert snapshot.question_id == "dressing"
    assert snapshot.answers["dressing"].status == "partial"
    # Subtasks are optional detail; only what the assessor needs is asked.
    assert snapshot.missing_fields == ["frequency", "reason", "source", "source_quote"]
    snapshot = answer(store, started.access_token, snapshot, {
        "physical_help": False, "supervision": False, "frequency": "daily",
        "reason": "Reported memory limitation", "source": "relative", "source_quote": "Necessary reminders every day.",
        "tasks": {"put_on_clothes": "independent", "remove_clothes": "independent"}})
    assert snapshot.question_id == "body_care"
    assert snapshot.answers["dressing"].facts.guidance is True
    assert snapshot.answers["dressing"].facts.tasks["select_clothes"] == "partial"
    snapshot = store.unknown(snapshot.id, started.access_token, snapshot.revision, "unknown-body",
                             "body_care", "Does not observe washing", "relative")
    assert snapshot.answers["body_care"].status == "unknown"
    assert snapshot.answers["body_care"].facts.physical_help is None
    assert snapshot.question_id == "medication"


def test_authoritative_review_gate_corrections_and_exactly_once_next():
    store = AssessmentStore()
    token, snapshot = begin(store)
    with pytest.raises(AssessmentError, match="not awaiting review"):
        store.confirm_section(snapshot.id, token, snapshot.revision, "skip-review", "personal_care")
    snapshot = complete_section(store, token, snapshot)
    assert snapshot.phase == "section_review" and snapshot.question_id is None
    with pytest.raises(AssessmentError, match="only accepted"):
        store.answer(snapshot.id, token, snapshot.revision, "late-model", "meal_prep", independent("meal_prep"))
    revision = snapshot.revision
    snapshot = store.confirm_section(snapshot.id, token, revision, "user-next", "personal_care", {
        "dressing": Facts(notes="Corrected at review")})
    assert snapshot.phase == "interview" and snapshot.question_id == "meal_prep"
    assert all(snapshot.answers[key].confirmed for key in ("dressing", "body_care", "medication"))
    assert snapshot.answers["dressing"].facts.notes == "Corrected at review"
    retry = store.confirm_section(snapshot.id, token, revision, "user-next", "personal_care", {
        "dressing": Facts(notes="Corrected at review")})
    assert retry.revision == snapshot.revision and retry.section_id == "everyday_support"
    with pytest.raises(AssessmentError, match="different data"):
        store.confirm_section(snapshot.id, token, revision, "user-next", "personal_care")
    with pytest.raises(AssessmentError, match="Stale"):
        store.answer(snapshot.id, token, revision, "late-answer", "meal_prep", independent("meal_prep"))


def test_review_validation_is_atomic_and_explicit_unknown_remains_unknown():
    store = AssessmentStore()
    token, snapshot = begin(store)
    snapshot = store.unknown(snapshot.id, token, snapshot.revision, "unknown", "dressing",
                             "No direct observation", "relative")
    snapshot = complete_section(store, token, snapshot)
    with pytest.raises(AssessmentError, match="incomplete"):
        store.confirm_section(snapshot.id, token, snapshot.revision, "bad-review", "personal_care", {
            "body_care": Facts(notes="must not persist"), "medication": Facts(source_quote="")})
    unchanged = store.get(snapshot.id, token)
    assert unchanged.revision == snapshot.revision
    assert unchanged.answers["body_care"].facts.notes is None
    confirmed = store.confirm_section(snapshot.id, token, snapshot.revision, "review", "personal_care")
    assert confirmed.answers["dressing"].status == "unknown"
    assert confirmed.answers["dressing"].confirmed is True


def test_repeat_selected_questions_clears_only_incorrect_facts_and_uses_questionnaire_order():
    store = AssessmentStore()
    token, snapshot = begin(store)
    snapshot = complete_section(store, token, snapshot)
    original_body_care = snapshot.answers["body_care"].model_dump()
    repeat_revision = snapshot.revision
    snapshot = store.repeat_section(snapshot.id, token, repeat_revision, "repeat-selected",
                                     "personal_care", ["medication", "dressing"])
    assert snapshot.phase == "interview" and snapshot.question_id == "dressing"
    assert set(snapshot.answers) == {"body_care", "toilet"}
    assert snapshot.answers["body_care"].model_dump() == original_body_care
    retry = store.repeat_section(snapshot.id, token, repeat_revision, "repeat-selected",
                                "personal_care", ["dressing", "medication"])
    assert retry.revision == snapshot.revision and retry.question_id == "dressing"
    with pytest.raises(AssessmentError, match="not awaiting review"):
        store.confirm_section(snapshot.id, token, snapshot.revision, "confirm-too-soon", "personal_care")
    with pytest.raises(AssessmentError, match="Stale"):
        store.answer(snapshot.id, token, repeat_revision, "late-answer", "dressing", independent("dressing"))
    snapshot = answer(store, token, snapshot, {"notes": "Replacement observation"})
    assert snapshot.question_id == "dressing"
    assert snapshot.answers["dressing"].status == "partial"
    assert snapshot.answers["dressing"].facts.source_quote is None
    snapshot = answer(store, token, snapshot, independent("dressing", source_quote="Corrected dressing statement."))
    assert snapshot.question_id == "medication"
    snapshot = store.unknown(snapshot.id, token, snapshot.revision, "unknown-repeat", "medication",
                             "Medication is not observed", "relative")
    assert snapshot.phase == "section_review" and snapshot.section_id == "personal_care"
    assert snapshot.question_id is None
    assert snapshot.answers["dressing"].facts.source_quote == "Corrected dressing statement."
    assert snapshot.answers["body_care"].model_dump() == original_body_care
    assert snapshot.answers["medication"].status == "unknown"
    assert not any(value.confirmed for value in snapshot.answers.values())
    snapshot = store.confirm_section(snapshot.id, token, snapshot.revision, "confirm-repeated", "personal_care")
    assert snapshot.question_id == "meal_prep"
    assert snapshot.answers["medication"].confirmed and snapshot.answers["medication"].status == "unknown"


def test_repeat_one_middle_question_returns_to_review_and_allows_another_repeat():
    store = AssessmentStore()
    token, snapshot = begin(store)
    snapshot = complete_section(store, token, snapshot)
    snapshot = store.repeat_section(snapshot.id, token, snapshot.revision, "repeat-body",
                                     "personal_care", ["body_care"])
    assert snapshot.question_id == "body_care"
    snapshot = store.answer(snapshot.id, token, snapshot.revision, "clarify-body", "body_care",
                            independent("body_care"), force_partial=True)
    assert snapshot.phase == "interview" and snapshot.question_id == "body_care"
    snapshot = answer(store, token, snapshot)
    assert snapshot.phase == "section_review"
    snapshot = store.repeat_section(snapshot.id, token, snapshot.revision, "repeat-dressing",
                                     "personal_care", ["dressing"])
    assert snapshot.question_id == "dressing"
    assert "body_care" in snapshot.answers and "medication" in snapshot.answers
    snapshot = answer(store, token, snapshot)
    assert snapshot.phase == "section_review"


@pytest.mark.parametrize("selected", [[], ["dressing", "dressing"], ["shopping"], ["invented"],
                                     ["dressing", "shopping"], [None], "dressing"])
def test_repeat_invalid_selection_is_rejected_without_mutation(selected):
    store = AssessmentStore()
    token, snapshot = begin(store)
    snapshot = complete_section(store, token, snapshot)
    with pytest.raises(AssessmentError) as rejected:
        store.repeat_section(snapshot.id, token, snapshot.revision, "invalid-repeat", "personal_care", selected)
    assert rejected.value.status_code == 422
    assert store.get(snapshot.id, token).model_dump() == snapshot.model_dump()


def test_repeat_rejects_wrong_phase_section_and_changed_retry_payload():
    store = AssessmentStore()
    created = store.create("en")
    with pytest.raises(AssessmentError, match="not awaiting review"):
        store.repeat_section(created.session.id, created.access_token, 0, "before-ready", "personal_care", ["dressing"])
    snapshot = store.ready(created.session.id, created.access_token, 0, "ready")
    with pytest.raises(AssessmentError, match="not awaiting review"):
        store.repeat_section(snapshot.id, created.access_token, snapshot.revision, "in-interview", "personal_care", ["dressing"])
    snapshot = complete_section(store, created.access_token, snapshot)
    with pytest.raises(AssessmentError, match="not awaiting review"):
        store.repeat_section(snapshot.id, created.access_token, snapshot.revision, "wrong-section", "everyday_support", ["shopping"])
    revision = snapshot.revision
    snapshot = store.repeat_section(snapshot.id, created.access_token, revision, "same-repeat", "personal_care", ["dressing"])
    with pytest.raises(AssessmentError, match="different data"):
        store.repeat_section(snapshot.id, created.access_token, revision, "same-repeat", "personal_care", ["body_care"])
    snapshot = complete(store, created.access_token, snapshot)
    with pytest.raises(AssessmentError, match="not awaiting review"):
        store.repeat_section(snapshot.id, created.access_token, snapshot.revision, "after-completed", "everyday_support", ["shopping"])


def test_concurrent_retries_apply_one_mutation():
    store = AssessmentStore()
    token, snapshot = begin(store)
    with ThreadPoolExecutor(max_workers=6) as pool:
        requests = [pool.submit(store.answer, snapshot.id, token, snapshot.revision, "same-answer",
                                "dressing", independent("dressing")) for _ in range(12)]
        results = [request.result() for request in requests]
    assert {result.revision for result in results} == {snapshot.revision + 1}
    assert {result.question_id for result in results} == {"body_care"}


def test_invalid_subtasks_contradictions_and_question_skips_are_rejected():
    store = AssessmentStore()
    token, snapshot = begin(store)
    with pytest.raises(AssessmentError, match="active question"):
        store.answer(snapshot.id, token, snapshot.revision, "skip", "shopping", independent("shopping"))
    with pytest.raises(AssessmentError, match="subtask"):
        answer(store, token, snapshot, independent("dressing", tasks={"invented": "independent"}))
    with pytest.raises(AssessmentError, match="conflicts"):
        answer(store, token, snapshot, independent("dressing", guidance=True))
    with pytest.raises(AssessmentError, match="Invalid structured"):
        answer(store, token, snapshot, {"ability": "independent", "hours": 20})
    assert store.get(snapshot.id, token).revision == snapshot.revision


def test_complete_fact_fields_without_reported_statement_still_need_clarification():
    store = AssessmentStore()
    token, snapshot = begin(store)
    facts = independent("dressing")
    del facts["source_quote"]
    snapshot = answer(store, token, snapshot, facts)
    assert snapshot.question_id == "dressing"
    assert snapshot.answers["dressing"].status == "partial"
    assert snapshot.missing_fields == ["source_quote"]


def test_sessions_are_isolated_snapshots_are_detached_and_delete_revokes_access():
    store = AssessmentStore()
    token, snapshot = begin(store)
    other = store.create("de")
    with pytest.raises(AssessmentError) as wrong:
        store.get(snapshot.id, other.access_token)
    assert wrong.value.status_code == 404
    snapshot = answer(store, token, snapshot)
    snapshot.answers["dressing"].facts.notes = "External mutation"
    snapshot.sections[0].title.en = "External title"
    canonical = store.get(snapshot.id, token)
    assert canonical.answers["dressing"].facts.notes is None
    assert canonical.sections[0].title.en == "Personal care"
    assert store.get(other.session.id, other.access_token).answers == {}
    store.delete(snapshot.id, token)
    with pytest.raises(AssessmentError):
        store.get(snapshot.id, token)
    assert store.get(other.session.id, other.access_token).phase == "awaiting_ready"


def test_expiry_capacity_and_successful_activity_lifetime():
    now = [100.0]
    store = AssessmentStore(ttl_seconds=30, max_sessions=1, clock=lambda: now[0])
    started = store.create()
    with pytest.raises(AssessmentError) as busy:
        store.create()
    assert busy.value.status_code == 503
    now[0] = 120
    snapshot = store.ready(started.session.id, started.access_token, 0, "ready")
    assert snapshot.expires_in_seconds == 30
    now[0] = 149
    assert store.get(snapshot.id, started.access_token).expires_in_seconds == 1
    now[0] = 150
    with pytest.raises(AssessmentError) as expired:
        store.get(snapshot.id, started.access_token)
    assert expired.value.status_code == 410
    new = store.create()
    now[0] = 181
    assert store.cleanup() == 1
    with pytest.raises(AssessmentError):
        store.get(new.session.id, new.access_token)


def test_internal_successful_activity_refreshes_ttl_without_changing_revision():
    now = [100.0]
    store = AssessmentStore(ttl_seconds=30, clock=lambda: now[0])
    created = store.create()
    now[0] = 120
    assert store.get(created.session.id, created.access_token).expires_in_seconds == 10
    refreshed = store.touch(created.session.id, created.access_token, expected_revision=0)
    assert refreshed.revision == 0 and refreshed.expires_in_seconds == 30
    now[0] = 140
    assert store.get(created.session.id, created.access_token).expires_in_seconds == 10
    with pytest.raises(AssessmentError, match="changed"):
        store.touch(created.session.id, created.access_token, expected_revision=1)
    assert store.get(created.session.id, created.access_token).expires_in_seconds == 10


def _pdf_text(pdf):
    streams = []
    for value in re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        try:
            streams.append(zlib.decompress(base64.a85decode(value.strip(), adobe=True)))
        except (ValueError, zlib.error):
            pass
    raw = b"\n".join(streams)
    fragments = re.findall(rb"\(((?:\\.|[^\\)])*)\)", raw)
    return b" ".join(re.sub(rb"\\([\\()])", rb"\1", item) for item in fragments)


def test_pdf_matches_only_completed_reviewed_facts_and_includes_unknowns():
    store = AssessmentStore()
    token, snapshot = begin(store)
    with pytest.raises(AssessmentError):
        build_assessment_pdf(snapshot)
    snapshot = store.unknown(snapshot.id, token, snapshot.revision, "unknown-dressing", "dressing",
                             "No direct observation", "relative")
    snapshot = complete(store, token, snapshot)
    pdf = build_assessment_pdf(snapshot)
    assert pdf.startswith(b"%PDF")
    text = _pdf_text(pdf)
    assert b"No direct observation" in text
    assert b"Fictional observation: manages independently." in text
    assert b"Estimated care need" in text and b"hours per month" in text
    assert b"Unknown information does not mean no care need" in text
    assert all(answer.confirmed for answer in snapshot.answers.values())


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(assessment, "store", AssessmentStore())
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        yield client


def test_http_contract_consent_authentication_no_store_and_pdf_gate(client):
    assert client.post("/api/assessment/start", json={"lang": "en", "consent": False}).status_code == 422
    started = client.post("/api/assessment/start", json={"lang": "en", "consent": True})
    assert started.status_code == 201 and started.headers["cache-control"] == "no-store"
    body = started.json()
    base = f"/api/assessment/{body['session']['id']}"
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get(base).status_code == 401
    assert client.get(base, headers={"Authorization": "Bearer wrong"}).status_code == 404
    assert client.get(base + "/report", headers=headers).status_code == 409
    ready = client.post(base + "/ready", headers=headers, json={"revision": 0, "command_id": "ready"})
    assert ready.status_code == 200 and ready.json()["question_id"] == "dressing"
    snapshot = ready.json()
    facts = independent("dressing", source_quote="Fictional contact test@example.com")
    saved = client.post(base + "/answer", headers=headers, json={
        "revision": snapshot["revision"], "command_id": "answer", "question_id": "dressing", "facts": facts})
    assert saved.status_code == 200
    assert saved.json()["answers"]["dressing"]["facts"]["source_quote"] == "Fictional contact [EMAIL]"
    assert "access_token" not in saved.json()
    assert client.delete(base, headers=headers).status_code == 204
    assert client.get(base, headers=headers).status_code == 404


def test_http_rejects_extra_mutation_fields_and_invalid_task_values(client):
    created = client.post("/api/assessment/start", json={"lang": "de", "consent": True}).json()
    base = f"/api/assessment/{created['session']['id']}"
    headers = {"Authorization": f"Bearer {created['access_token']}"}
    assert client.post(base + "/ready", headers=headers,
                       json={"revision": 0, "command_id": "ready", "phase": "completed"}).status_code == 422
    client.post(base + "/ready", headers=headers, json={"revision": 0, "command_id": "ready"})
    invalid = {"revision": 1, "command_id": "answer", "question_id": "dressing",
               "facts": {"tasks": {"select_clothes": "probably"}}}
    assert client.post(base + "/answer", headers=headers, json=invalid).status_code == 422


def test_http_repeat_authentication_validation_review_gate_and_final_section(client):
    created = client.post("/api/assessment/start", json={"lang": "en", "consent": True}).json()
    session_id, token = created["session"]["id"], created["access_token"]
    base = f"/api/assessment/{session_id}"
    headers = {"Authorization": f"Bearer {token}"}
    payload = {"revision": 0, "command_id": "repeat", "section_id": "personal_care", "question_ids": ["dressing"]}
    assert client.post(base + "/repeat-section", json=payload).status_code == 401
    assert client.post(base + "/repeat-section", headers=headers, json=payload).status_code == 409
    assert client.post(base + "/repeat-section", headers=headers, json={**payload, "question_ids": []}).status_code == 422
    snapshot = assessment.store.ready(session_id, token, 0, "ready")
    snapshot = complete_section(assessment.store, token, snapshot)
    snapshot = assessment.store.confirm_section(session_id, token, snapshot.revision, "first-next", "personal_care")
    original_first = {identifier: value.model_dump() for identifier, value in snapshot.answers.items()}
    snapshot = complete_section(assessment.store, token, snapshot)
    payload = {"revision": snapshot.revision, "command_id": "repeat-final", "section_id": "everyday_support",
               "question_ids": ["moving_inside"]}
    response = client.post(base + "/repeat-section", headers=headers, json=payload)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json()["question_id"] == "moving_inside"
    assert "moving_inside" not in response.json()["answers"]
    assert client.get(base + "/report", headers=headers).status_code == 409
    snapshot = assessment.store.get(session_id, token)
    snapshot = answer(assessment.store, token, snapshot)
    assert snapshot.phase == "section_review" and snapshot.section_id == "everyday_support"
    assert all(snapshot.answers[identifier].model_dump() == value for identifier, value in original_first.items())
    response = client.post(base + "/confirm-section", headers=headers, json={
        "revision": snapshot.revision, "command_id": "final-confirm", "section_id": "everyday_support"})
    assert response.status_code == 200 and response.json()["phase"] == "completed"
    assert client.get(base + "/report", headers=headers).status_code == 200


def test_concurrent_fsm_retries_spend_one_clarification_and_advance_once():
    store = AssessmentStore()
    token, snapshot = begin(store)
    prompt = Localized(de="Welche Hilfe brauchen Sie?", en="What help do you need?")
    for command in ("answer", "clarification-answer"):
        revision = snapshot.revision
        def apply(_):
            return store.interview_turn(snapshot.id, token, revision, command, "dressing",
                Facts(ability="partial", source="self", source_quote="Fictional unclear answer."), prompt)
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(apply, range(6)))
        assert {result.revision for result in results} == {revision + 1}
        snapshot = store.get(snapshot.id, token)
        assert snapshot.question_id == ("dressing" if command == "answer" else "body_care")
    assert snapshot.answers["dressing"].status == "unknown"
    assert snapshot.interview_state == "question" and not snapshot.clarification_used


def test_competing_fsm_commands_cannot_consume_both_answers_at_one_revision():
    store = AssessmentStore()
    token, snapshot = begin(store)
    prompt = Localized(de="Schaffen Sie das allein?", en="Do you manage alone?")
    def apply(index):
        try:
            return store.interview_turn(snapshot.id, token, snapshot.revision, f"different-{index}",
                "dressing", Facts(source="self", source_quote="Fictional answer."), prompt).revision
        except AssessmentError as error:
            return error.status_code
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(apply, range(6)))
    assert results.count(snapshot.revision + 1) == 1 and results.count(409) == 5
    current = store.get(snapshot.id, token)
    assert current.question_id == "dressing" and current.clarification_used


def _clarified(store, token, snapshot, question_id, first, second):
    prompt = Localized(de="Wie genau?", en="How exactly?")
    snapshot = store.interview_turn(snapshot.id, token, snapshot.revision, "first", question_id, first, prompt)
    assert snapshot.clarification_used
    return store.interview_turn(snapshot.id, token, snapshot.revision, "second", question_id, second, prompt)


def test_stated_help_and_frequency_survive_an_unclear_follow_up():
    store = AssessmentStore()
    token, snapshot = begin(store)
    after = _clarified(store, token, snapshot, "dressing",
                       Facts(physical_help=True, source="relative", source_quote="Fictional: my son helps with buttons."),
                       Facts(frequency="daily"))
    answer = after.answers["dressing"]
    assert answer.status == "pending_review" and answer.facts.ability == "partial" and answer.facts.frequency == "daily"
    assert "clarify at the visit" in answer.facts.reason or "Termin" in answer.facts.reason


def test_household_done_by_someone_else_is_kept_when_the_scope_question_stays_open():
    from app.assessment import _established_help
    first = Facts(ability="dependent", source="relative", source_quote="Fictional: I do her shopping.")
    kept = _established_help("shopping", first, Facts(ability="unknown", source="relative"), "en")
    assert kept.facts.ability == "dependent" and kept.facts.frequency == "weekly" and kept.facts.physical_help
    gets_lost = Facts(supervision=True, source="relative", reason="Fictional: gets lost.", source_quote="Fictional.")
    assert _established_help("supervision", gets_lost, Facts(), "de") is None  # dementia finding still open
    with_finding = gets_lost.model_copy(update={"diagnosed_dementia": False})
    assert _established_help("supervision", with_finding, Facts(), "de").facts.frequency == "daily"


def test_help_without_a_stated_frequency_still_becomes_unknown():
    store = AssessmentStore()
    token, snapshot = begin(store)
    after = _clarified(store, token, snapshot, "dressing",
                       Facts(physical_help=True, source="self", source_quote="Fictional: some help."), Facts())
    assert after.answers["dressing"].status == "unknown"
