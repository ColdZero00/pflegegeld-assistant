"""Obvious consequences of earlier answers: confirmation questions and completed parts."""
from app import assessment, implications
from app.assessment_models import Answer, Facts, Subject
import app.conversation as chat


def snap(lang="de", subject=Subject(kind="other", relation="father"), moving=None, question="shopping"):
    store = assessment.AssessmentStore()
    created = store.create(lang)
    base = store.get(created.session.id, created.access_token)
    answers = {}
    if moving:
        answers["moving_inside"] = Answer(question_id="moving_inside", facts=Facts(**moving), status="pending_review")
    return base.model_copy(update={"phase": "interview", "question_id": question, "missing_fields": ["ability"],
                                   "subject": subject, "answers": answers})


def test_cannot_move_turns_the_household_question_into_a_confirmation():
    s = snap(moving={"ability": "dependent", "physical_help": True, "aids": "Rollstuhl"})
    question = chat.current_question(s)
    assert question.startswith("Da Ihr Vater sich in der Wohnung nicht allein fortbewegen kann")
    assert question.endswith("Stimmt das so, oder macht Ihr Vater davon noch etwas selbst?")
    english = chat.current_question(s.model_copy(update={"lang": "en"}))
    assert english.startswith("Since your father can't get around at home without help")
    facts = implications.confirmed(s, "Ja, genau.")
    assert facts.ability == "dependent" and facts.frequency == "weekly" and len(facts.tasks) == 5
    assert implications.confirmed(s, "Ja, aber einkaufen geht er noch selbst.") is None


def test_no_assumption_without_a_reason():
    assert implications.for_question(snap(moving={"ability": "independent"})) is None
    assert chat.current_question(snap(moving={"ability": "independent"})).startswith("Wie kommt Ihr Vater im Haushalt zurecht")


def test_someone_who_must_be_fed_cannot_cook():
    facts = implications.complete("meal_prep", Facts(ability="dependent", tasks={"eat_meal": "dependent"}))
    assert facts.tasks == {"eat_meal": "dependent", "prepare_meal": "dependent"} and facts.physical_help is True
    untouched = implications.complete("meal_prep", Facts(ability="partial", tasks={"eat_meal": "dependent", "prepare_meal": "independent"}))
    assert untouched.tasks["prepare_meal"] == "independent"


def test_earlier_answers_summary_has_no_quotes():
    s = snap(moving={"ability": "dependent", "physical_help": True, "aids": "wheelchair", "source_quote": "Herr Muster ..."})
    summary = implications.summary(s)
    assert summary == {"moving_inside": "dependent, hands-on help, aid: wheelchair"}


def test_technical_or_recap_bridges_are_dropped():
    assert chat._TECHNICAL.search("I'll note this as dependent with your input.")
    assert chat._TECHNICAL.search("Your father relies on you to administer his medication.")
    assert not chat._TECHNICAL.search("That sounds like a lot for you both.")
