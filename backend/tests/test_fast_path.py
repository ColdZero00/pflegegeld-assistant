"""Tier 1 rules and tier 2 small model: only certain answers are taken; the rest goes to the big model."""
import json

import httpx
import pytest

from app import assessment, fast_path
from app.assessment_models import Facts, Localized, Subject
from app.config import settings


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.setattr(settings, "fast_engine", True)


def snapshot(question="dressing", missing=("ability",), subject=Subject(kind="self"), lang="de"):
    store = assessment.AssessmentStore()
    created = store.create(lang)
    session = store.get(created.session.id, created.access_token)
    return session.model_copy(update={"phase": "interview", "question_id": question, "missing_fields": list(missing),
                                      "subject": subject, "subject_check": False})


@pytest.mark.parametrize("text", ["Das mache ich alles selbst, kein Problem.", "I do it on my own, no problem.", "Alleine.", "Geht problemlos."])
def test_clear_independent_answers_skip_the_model(text):
    result = fast_path.rules(snapshot(), text)
    assert result and result.engine == "rules" and result.facts.ability == "independent" and result.bridge


@pytest.mark.parametrize("text", [
    "Meistens allein, aber beim Duschen hilft meine Tochter.",
    "Ich mache das allein, nur die Knöpfe nicht.",
    "She does it alone, except buttons.",
    "Nicht allein.",
    "Allein geht das nicht mehr.",
])
def test_answers_with_help_or_doubt_are_left_to_the_model(text):
    assert fast_path.rules(snapshot(), text) is None


def test_i_means_the_helper_when_the_interview_is_about_someone_else():
    mother = Subject(kind="other", relation="mother")
    assert fast_path.rules(snapshot(subject=mother), "Ich mache das, sie selbst nicht.") is None
    assert fast_path.rules(snapshot(subject=mother), "Sie zieht sich allein an, kein Problem.").facts.ability == "independent"


def test_frequency_only_when_asked_and_unambiguous():
    asked = snapshot(missing=("frequency", "reason"))
    assert fast_path.rules(asked, "Jeden Tag.").facts.frequency == "daily"
    assert fast_path.rules(asked, "Zweimal in der Woche").facts.frequency == "weekly"
    assert fast_path.rules(asked, "Manchmal jeden Tag, manchmal nur ab und zu") is None
    assert fast_path.rules(snapshot(), "Jeden Tag.") is None  # frequency was not what was asked


def test_i_dont_know_is_unknown():
    result = fast_path.rules(snapshot(), "Weiß ich nicht.")
    assert result.action == "unknown" and result.facts.ability == "unknown"


def test_off_switch(monkeypatch):
    monkeypatch.setattr(settings, "fast_engine", False)
    assert fast_path.rules(snapshot(), "Alleine.") is None


class FakeOllama:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def __call__(self, *args, **kwargs):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def post(self, url, json=None, **kwargs):
        self.calls.append((url, json))
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"message": {"content": __import__("json").dumps(self.reply)}})


def reply(**values):
    base = {"clear": True, "about_someone_else": False, "ability": "not_said", "physical_help": "not_said",
            "reminders_or_guidance": "not_said", "someone_nearby_for_safety": "not_said", "frequency": "not_said", "reason": ""}
    return {**base, **values}


def test_small_model_fills_the_form_with_a_strict_schema(monkeypatch):
    fake = FakeOllama(reply(ability="partial", reminders_or_guidance="yes", frequency="daily", reason="vergisst es oft"))
    monkeypatch.setattr(fast_path.httpx, "Client", fake)
    result = fast_path.fast_model(snapshot(question="medication"), "Ich muss sie jeden Tag erinnern, sie vergisst es oft.", None)
    assert result.engine == "fast_model"
    assert result.facts.ability == "partial" and result.facts.guidance is True and result.facts.frequency == "daily"
    url, body = fake.calls[0]
    assert url.endswith("/api/chat") and body["format"]["type"] == "object" and body["think"] is False
    assert body["options"]["temperature"] == 0 and body["model"] == settings.fast_llm_model


@pytest.mark.parametrize("values", [
    {"clear": False, "ability": "partial"},
    {"about_someone_else": True, "ability": "dependent"},
    {"ability": "independent", "physical_help": "yes"},   # contradictory
    {},                                                    # nothing said
])
def test_unclear_or_contradictory_small_model_answers_go_to_the_big_model(monkeypatch, values):
    monkeypatch.setattr(fast_path.httpx, "Client", FakeOllama(reply(**values)))
    assert fast_path.fast_model(snapshot(), "irgendwas", None) is None


def test_small_model_unavailable_goes_to_the_big_model(monkeypatch):
    class Down(FakeOllama):
        def post(self, url, json=None):
            raise httpx.ConnectError("down")
    monkeypatch.setattr(fast_path.httpx, "Client", Down({}))
    assert fast_path.fast_model(snapshot(), "Sie braucht Hilfe.", None) is None


@pytest.mark.parametrize("text", ["He used to dress himself.", "Früher hat sie sich allein angezogen.",
                                  "She doesn't do it alone anymore.", "Sie konnte das allein."])
def test_past_abilities_are_never_taken_as_managing_now(text):
    assert fast_path.rules(snapshot(subject=Subject(kind="other", relation="father")), text) is None


@pytest.mark.parametrize("text,expected", [
    ("Yeah, he uses the diapers and he doesn't go himself.", None),     # from the 17:59 test: was "independent"
    ("Yeah, let's use it himself.", None),                               # garbled transcript
    ("As I said, he cannot do it himself.", "dependent"),
    ("Someone needs to do it for him.", "dependent"),
    ("Sie kann das nicht mehr allein.", "dependent"),
    ("He can't do it himself, but buttons are fine.", None),
    ("He dresses himself, no problem.", "independent"),
    ("Er macht das selbst.", "independent"),
])
def test_father_session_answers(text, expected):
    result = fast_path.rules(snapshot(subject=Subject(kind="other", relation="father")), text)
    assert (result.facts.ability if result else None) == expected


FATHER = Subject(kind="other", relation="father")


@pytest.mark.parametrize("text", [
    "Allein lassen kann ich ihn nicht, es muss immer jemand da sein.",
    "Allein bleiben geht nicht mehr, sie verirrt sich und vergisst den Herd.",
    "He can't be left alone anymore.",
])
def test_cannot_be_left_alone_is_daily_supervision(text):
    result = fast_path.rules(snapshot("supervision", subject=FATHER), text)
    assert result.facts.ability == "dependent" and result.facts.supervision and result.facts.frequency == "daily"


def test_someone_does_all_the_household_for_them():
    result = fast_path.rules(snapshot("shopping", subject=FATHER), "Das muss alles jemand für ihn machen.")
    assert result.facts.ability == "dependent" and result.facts.frequency == "weekly"
    assert fast_path.rules(snapshot("shopping", subject=FATHER), "Alles für ihn, nur die Wäsche nicht.") is None


def test_a_watch_reminding_is_still_independent_medication():
    text = "Die Tabletten nimmt er selbst, seine Uhr erinnert ihn."
    assert fast_path.rules(snapshot("medication", subject=FATHER), text).facts.ability == "independent"
    assert fast_path.rules(snapshot("medication", subject=FATHER), "Ich erinnere ihn, die Uhr allein reicht nicht.") is None


def test_das_weiss_ich_nicht_genau_is_unknown():
    assert fast_path.rules(snapshot(), "Das weiß ich nicht genau.").action == "unknown"


def test_cannot_do_it_at_all_with_a_cause_needs_no_follow_up_question():
    text = "I think since she got in the car crash, since both of her arms are currently broken, she cannot do it herself."
    result = fast_path.rules(snapshot("dressing", subject=FATHER), text)
    assert result.facts.ability == "dependent" and result.facts.reason == text
    from app import implications
    facts = implications.complete("dressing", result.facts)
    assert facts.frequency == "daily" and facts.physical_help
    assert fast_path.rules(snapshot("dressing", subject=FATHER), "Er kann es nicht selbst.").facts.reason is None
