"""What earlier answers already make obvious (docs/20-fast-engine.md, "Implications").

Someone who cannot move around the home without help cannot go shopping either. Instead of
asking such questions as if nothing were known, the assistant states the assumption and asks
the person to confirm it; a plain "yes" records it at once. Inside one activity, obvious parts are
completed too (someone who must be fed cannot cook). Every implication is shown on the card and
can be edited like any other answer.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import assessment
from .assessment_models import Facts, SessionSnapshot
from .subject import is_self

_HOUSEHOLD = ("obtain_necessities", "clean_home", "laundry", "heating", "go_outside")
_WHEELS = re.compile(r"rollstuhl|bettlägerig|bett|wheelchair|bedridden|bed\b", re.IGNORECASE)


@dataclass
class Implication:
    facts: Facts
    prompt_de: str
    prompt_en: str
    hint: str           # for the model: why this is assumed


def _cannot_move(snapshot: SessionSnapshot) -> bool:
    moving = snapshot.answers.get("moving_inside")
    if not moving:
        return False
    facts = moving.facts
    return facts.ability == "dependent" or bool(facts.aids and _WHEELS.search(facts.aids))


def for_question(snapshot: SessionSnapshot) -> Implication | None:
    """An assumption for the current question that follows from earlier answers, if any."""
    question = snapshot.question_id
    if not question or snapshot.answers.get(question):
        return None
    if question == "shopping" and _cannot_move(snapshot):
        note = ("Aus früheren Antworten: kann sich nicht selbstständig fortbewegen." if snapshot.lang == "de"
                else "From earlier answers: cannot get around without help.")
        facts = Facts(ability="dependent", physical_help=True, frequency="weekly", reason=note,
                      tasks={key: "dependent" for key in _HOUSEHOLD})
        templates = (
            "Da {nom} sich in der Wohnung nicht allein fortbewegen kann, nehme ich an, dass jemand anderes regelmäßig "
            "einkauft, putzt, die Wäsche macht und zum Arzt begleitet. Stimmt das so, oder macht {nom} davon noch etwas selbst?",
            "Since {who} can't get around at home without help, I assume someone else regularly does the shopping, cleaning "
            "and laundry, and goes along to the doctor. Is that right, or does {who} still do some of it?")
        if is_self(snapshot.subject):
            templates = (
                "Da Sie sich in der Wohnung nicht allein fortbewegen können, nehme ich an, dass jemand anderes regelmäßig "
                "für Sie einkauft, putzt, die Wäsche macht und Sie zum Arzt begleitet. Stimmt das so, oder machen Sie davon noch etwas selbst?",
                "Since you can't get around at home without help, I assume someone else regularly does your shopping, cleaning "
                "and laundry, and goes along to the doctor with you. Is that right, or do you still do some of it?")
        prompt_de = assessment.phrase(templates[0], templates[1], snapshot.subject, "de")
        prompt_en = assessment.phrase(templates[0], templates[1], snapshot.subject, "en")
        return Implication(facts, prompt_de, prompt_en,
                           "The person cannot move around the home without help, so shopping, cleaning, laundry, "
                           "heating and going to the doctor are very likely done by others. A yes confirms this.")
    return None


def prompt(snapshot: SessionSnapshot) -> str | None:
    implication = for_question(snapshot)
    if not implication:
        return None
    return implication.prompt_de if snapshot.lang == "de" else implication.prompt_en


_YES = re.compile(r"^\W*(?:ja|jaja|genau|stimmt|richtig|so ist es|das stimmt|ja,? genau|ja,? stimmt|ja,? das stimmt|"
                  r"natürlich|sicher|yes|yeah|yep|right|correct|exactly|that'?s right|of course|sure|true)\b[\w\s,.!]{0,30}$",
                  re.IGNORECASE)
_BUT = re.compile(r"aber|außer|nur|noch selbst|selbst noch|but|except|only|still does|still do|himself|herself|myself",
                  re.IGNORECASE)


def confirmed(snapshot: SessionSnapshot, answer: str) -> Facts | None:
    """The implied facts, if the answer simply confirms the assumption."""
    implication = for_question(snapshot)
    if implication and _YES.match(answer) and not _BUT.search(answer):
        return implication.facts
    return None


# Activities done every day: someone who cannot do one at all needs that help every day.
DAILY_ACTIVITIES = {"dressing", "body_care", "toilet", "meal_prep", "moving_inside", "medication"}


def complete(question_id: str | None, facts: Facts) -> Facts:
    """Fill in parts of the same activity that follow from what was said."""
    if question_id in DAILY_ACTIVITIES and facts.ability == "dependent":
        # "Both arms are broken, she cannot do it herself": no need to ask how often or what kind.
        update = {}
        if facts.frequency is None:
            update["frequency"] = "daily"
        if not any(getattr(facts, key) is True for key in ("physical_help", "guidance", "supervision")) \
                and facts.physical_help is None:
            update["physical_help"] = True
        facts = facts.model_copy(update=update)
    tasks = dict(facts.tasks or {})
    if question_id == "meal_prep" and tasks.get("eat_meal") == "dependent" and "prepare_meal" not in tasks:
        # Someone who must be fed cannot prepare a meal either.
        tasks["prepare_meal"] = "dependent"
        return facts.model_copy(update={"tasks": tasks, "physical_help": True if facts.physical_help is None else facts.physical_help})
    return facts


def summary(snapshot: SessionSnapshot) -> dict[str, str]:
    """Earlier answers in a few words, so the model reads short replies in context (no quotes, no names)."""
    out = {}
    for question_id, answer in snapshot.answers.items():
        if question_id == snapshot.question_id:
            continue
        facts = answer.facts
        kinds = [label for key, label in (("physical_help", "hands-on help"), ("guidance", "reminders"),
                                          ("supervision", "someone nearby")) if getattr(facts, key)]
        parts = [facts.ability or "not answered", *kinds]
        if facts.aids:
            parts.append(f"aid: {facts.aids[:40]}")
        out[question_id] = ", ".join(parts)
    return out
