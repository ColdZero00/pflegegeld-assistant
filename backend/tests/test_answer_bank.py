"""The answer bank: valid entries, safe instant matches, useful examples for the small model."""
import subprocess
import sys
from pathlib import Path

from app import answer_bank, assessment, fast_path
from app.assessment_models import Subject
from app.config import settings

ROOT = Path(__file__).resolve().parents[2]


def snap(question="dressing", focus="ability", lang="de", person="other"):
    store = assessment.AssessmentStore()
    created = store.create(lang)
    subject = Subject(kind="self") if person == "self" else Subject(kind="other", relation="mother")
    return store.get(created.session.id, created.access_token).model_copy(update={
        "phase": "interview", "question_id": question, "missing_fields": [focus], "subject": subject})


def test_bank_loads_and_every_entry_is_valid_facts():
    examples = answer_bank.load()
    assert len(examples) > 400
    assert {example.lang for example in examples} == {"de", "en"}
    assert {example.person for example in examples} == {"self", "other"}
    questions = {example.question_id for example in examples}
    assert set(assessment.QUESTIONS) <= questions


def test_near_identical_answers_match_and_negation_never_does(monkeypatch):
    monkeypatch.setattr(settings, "fast_engine", True)
    result = fast_path.bank(snap("medication"), "Ich muss sie an die Tabletten erinnern")
    assert result.engine == "answer_bank" and result.facts.guidance is True and result.facts.ability == "partial"
    assert fast_path.bank(snap("toilet"), "Sie geht nicht allein auf die Toilette.") is None
    assert fast_path.bank(snap("dressing", lang="en", person="self"), "I used to dress myself.") is None
    asked = snap("supervision", focus="diagnosed_dementia")
    assert fast_path.bank(asked, "Nein, das nicht.").facts.diagnosed_dementia is False


def test_examples_for_the_small_model_are_similar_and_distinct():
    picked = answer_bank.examples(snap("medication"), "Ich erinnere sie jeden Morgen an ihre Medikamente")
    assert len(picked) == 3 and any(example.facts.get("guidance") for example in picked)
    assert len({str(example.facts) for example in picked}) == 3


def test_evaluation_script_passes():
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "eval_answer_bank.py")], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "100% precision" in result.stdout and "12 of 12" in result.stdout
