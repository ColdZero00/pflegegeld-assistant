"""Care-hours estimate for the 8-question interview (deterministic, no AI)."""
import importlib.util
from pathlib import Path

import pytest

from app.assessment import QUESTIONS, missing_fields
from app.assessment_models import Answer, Facts
from app.assessment_rules import estimate

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("render", ROOT / "scripts" / "render_sample_report.py")
render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render)


def maria(**kwargs):
    return render.sample_session(**kwargs)


def test_maria_case_is_complete_valid_and_lands_in_band_c():
    session = maria()
    for qid, answer in session.answers.items():
        assert missing_fields(qid, answer.facts) == [], qid
    result = estimate(session)
    assert (result.total_hours, result.band.id, result.official_level) == (143, "C", 3)
    assert result.subsidy_possible and result.amount_eur == 592.60
    assert {n.question_id: n.kind for n in result.notes} == {"dressing": "occasional"}


def test_forgetting_the_toilet_question_drops_to_band_b():
    result = estimate(maria(drop=("toilet",)))
    assert (result.total_hours, result.band.id, result.official_level) == (113, "B", 2)
    assert any(n.question_id == "toilet" and n.kind == "unknown" for n in result.notes)


def test_every_line_has_an_official_source():
    assert all(line.source.startswith("EinstV") for line in estimate(maria()).lines)


def test_unconfirmed_answers_never_count():
    session = maria()
    session.answers["toilet"] = session.answers["toilet"].model_copy(update={"confirmed": False})
    assert estimate(session).total_hours == 113


def set_facts(session, qid, **updates):
    facts = session.answers[qid].facts.model_copy(update=updates)
    session.answers[qid] = Answer(question_id=qid, facts=facts, status="confirmed", confirmed=True)


def test_weekly_help_with_a_care_activity_is_a_note_but_household_weekly_counts():
    session = maria()
    set_facts(session, "body_care", frequency="weekly")
    result = estimate(session)
    assert result.total_hours == 118 and any(n.kind == "weekly" and n.question_id == "body_care" for n in result.notes)
    assert any(line.activity_id == "cleaning" for line in result.lines)


def test_dementia_finding_adds_45_hours_and_reaches_band_d():
    session = maria()
    set_facts(session, "supervision", diagnosed_dementia=True)
    result = estimate(session)
    assert result.total_hours == 188 and result.band.id == "D" and result.beyond_level_4
    assert result.official_level == 4 and result.beyond_note
    assert any(n.kind == "medical_finding" for n in result.notes)


def test_household_tasks_cap_at_50():
    session = maria()
    set_facts(session, "shopping", tasks={key: "dependent" for key in QUESTIONS["shopping"].subtasks})
    lines = [l for l in estimate(session).lines if l.question_id == "shopping"]
    assert sum(l.hours for l in lines) == 50 and len(lines) == 5


def test_independent_answers_give_zero():
    session = maria()
    for qid in list(session.answers):
        set_facts(session, qid, ability="independent", physical_help=False, guidance=False, supervision=False,
                  frequency="not_applicable", diagnosed_dementia=False if qid == "supervision" else None,
                  tasks={key: "independent" for key in QUESTIONS[qid].subtasks})
    result = estimate(session)
    assert result.total_hours == 0 and result.band.id == "A" and result.official_level == 0 and not result.subsidy_possible


@pytest.mark.parametrize("hours, band, level", [(65, "A", 0), (66, "B", 1), (96, "B", 2), (120, "B", 2),
                                                (121, "C", 3), (161, "C", 4), (180, "C", 4), (181, "D", 4)])
def test_band_and_level_boundaries(hours, band, level):
    rules = {
        "meta": {"verified": False},
        "activities": {"x": {"de": "x", "en": "x", "hours": hours, "group": "personal", "source": "EinstV test"}},
        "questions": {"dressing": {"group": "care", "activity": "x"}},
    }
    from app.engine import load_rules
    base = load_rules()
    rules.update({k: base[k] for k in ("levels", "beyond_level_4", "bands", "subsidy_24h")})
    session = maria()
    result = estimate(session.model_copy(update={"answers": {"dressing": Answer(
        question_id="dressing", status="confirmed", confirmed=True,
        facts=Facts(ability="dependent", physical_help=True, frequency="daily"))}}), rules)
    assert (result.total_hours, result.band.id, result.official_level) == (hours, band, level)


def test_estimate_endpoint_requires_auth(client=None):
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    created = c.post("/api/assessment/start", json={"lang": "de", "consent": True}).json()
    sid = created["session"]["id"]
    assert c.get(f"/api/assessment/{sid}/estimate").status_code == 401
    ok = c.get(f"/api/assessment/{sid}/estimate", headers={"Authorization": f"Bearer {created['access_token']}"})
    assert ok.status_code == 200 and ok.json()["total_hours"] == 0 and ok.json()["band"]["id"] == "A"


def test_help_without_named_parts_counts_the_main_part_and_asks_for_detail():
    session = maria()
    set_facts(session, "shopping", tasks=None, source_quote="She needs help there.", notes=None, reason="Weak", ability="partial")
    set_facts(session, "meal_prep", tasks={}, source_quote="She needs help there.", notes=None, reason="Weak")
    result = estimate(session)
    shopping = [l for l in result.lines if l.question_id == "shopping"]
    meals = [l for l in result.lines if l.question_id == "meal_prep"]
    assert [l.activity_id for l in shopping] == ["shopping"] and [l.activity_id for l in meals] == ["meal_prep"]
    assert result.total_hours == 143 - 40 + 10
    assert {n.question_id for n in result.notes if n.kind == "detail_missing"} == {"shopping", "meal_prep"}


def test_parts_named_in_the_answer_count_when_the_model_recorded_none():
    session = maria()
    set_facts(session, "shopping", tasks=None, ability="partial", notes=None,
              source_quote="She doesn't shop. It's usually me who does the cleaning and laundry.")
    parts = {l.activity_id for l in estimate(session).lines if l.question_id == "shopping"}
    assert parts == {"shopping", "cleaning", "laundry"}


def test_help_with_everything_in_the_household_counts_all_parts():
    session = maria()
    set_facts(session, "shopping", tasks=None, ability="dependent", notes=None,
              source_quote="She needs help with everything.")
    parts = {l.activity_id for l in estimate(session).lines if l.question_id == "shopping"}
    assert parts == {"shopping", "cleaning", "laundry", "heating", "mobility_outside"}


def test_household_task_done_together_as_always_is_not_help():
    from app.assessment_rules import _activities_for
    from app.assessment_models import Answer
    rule = {"group": "household", "subtasks": {"obtain_necessities": "shopping", "clean_home": "cleaning", "laundry": "laundry"}}
    answer = Answer(question_id="shopping", status="confirmed", facts=Facts(
        ability="partial", physical_help=True, frequency="weekly", source="relative",
        source_quote="Einkaufen und Putzen mache ich für ihn, die Wäsche machen wir zusammen wie immer.",
        reason="Einkaufen und Putzen übernommen, Wäsche gemeinsam gemacht."))
    assert _activities_for(answer, rule) == ["shopping", "cleaning"]
    helped = answer.model_copy(update={"facts": answer.facts.model_copy(update={
        "source_quote": "Die Wäsche machen wir zusammen, ich helfe beim Aufhängen.", "reason": None})})
    assert _activities_for(helped, rule) == ["laundry"]
