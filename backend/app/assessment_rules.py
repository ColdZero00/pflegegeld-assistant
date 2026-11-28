import re
"""Deterministic care-hours estimate for the 8-question interview. NO AI in here.

Reads rules/einstv.yaml. Rules (see docs/14-rules-and-levels.md):
  * only answers the user confirmed in a section review count;
  * independent -> 0 h; unknown -> 0 h + "clarify before the visit";
  * help (partial or dependent) needed regularly -> the full official value
    (the EinstV has no partial-help rule);
  * care activities need DAILY help; weekly/occasional help is a note, not hours;
  * household activities count with daily or weekly help;
  * a confirmed medical dementia finding adds the fixed 45 h supplement.
The result is an estimate. The assessor and the PVA decide.
"""
from typing import Literal

from pydantic import BaseModel

from .assessment_models import Answer, SessionSnapshot
from .engine import load_rules

NoteKind = Literal["occasional", "weekly", "unknown", "frequency_unknown", "medical_finding", "detail_missing"]


class EstimateLine(BaseModel):
    question_id: str
    activity_id: str
    label: str
    hours: float
    source: str


class EstimateNote(BaseModel):
    question_id: str
    label: str = ""
    kind: NoteKind
    text: str


class Band(BaseModel):
    id: str
    label: str
    levels: str


class Estimate(BaseModel):
    total_hours: float
    band: Band
    official_level: int                  # 0 = below level 1; 4 also covers "more than 180 h"
    amount_eur: float | None
    beyond_level_4: bool
    beyond_note: str | None
    subsidy_possible: bool
    subsidy_text: str | None
    thresholds: list[int]
    lines: list[EstimateLine]
    notes: list[EstimateNote]
    counted_questions: int
    rules_verified: bool
    disclaimer: str


_HELP = {"partial", "dependent"}
_TEXT = {
    "occasional": ("Hilfe nur an manchen Tagen: nicht automatisch gezählt. Beim Termin genau beschreiben.",
                   "Help only on some days: not counted automatically. Describe it at the visit."),
    "weekly": ("Hilfe nicht täglich: nicht automatisch gezählt. Beim Termin beschreiben, wie oft.",
               "Help not daily: not counted automatically. Describe at the visit how often."),
    "unknown": ("Unbekannt: vor dem Termin mit jemandem klären, der es weiß.",
                "Unknown: clarify before the visit with someone who knows."),
    "frequency_unknown": ("Häufigkeit unbekannt: nicht gezählt. Vor dem Termin klären.",
                          "Frequency unknown: not counted. Clarify before the visit."),
    "detail_missing": ("Nicht alle Teilbereiche genannt: nur der Hauptbereich ist gezählt. Beim Termin jeden Bereich beschreiben, bei dem Hilfe nötig ist.",
                       "Not every part was named: only the main part is counted. At the visit, describe every part that needs help."),
    "medical_finding": ("Ärztlichen Befund zur Demenz zum Termin mitnehmen.",
                        "Bring the medical finding on dementia to the visit."),
}
DISCLAIMER = ("Schätzung auf Basis Ihrer bestätigten Angaben und der Richtwerte der Einstufungsverordnung. "
              "Keine Entscheidung: Die Einstufung trifft die Begutachtung bzw. die PVA.",
              "Estimate based on your confirmed answers and the reference values of the Einstufungsverordnung. "
              "Not a decision: the assessment and the PVA decide the level.")


def _note(question_id: str, kind: NoteKind, lang: str) -> EstimateNote:
    from .assessment import QUESTIONS
    question = QUESTIONS.get(question_id)
    label = getattr(question.label, lang) if question else question_id
    return EstimateNote(question_id=question_id, label=label, kind=kind, text=_TEXT[kind][0 if lang == "de" else 1])


# Words in the person's own answer that name a sub-step, for when the model did not record
# sub-steps ("I do the cleaning and laundry"). Only adds parts the person actually named.
_SUBTASK_WORDS = {
    "obtain_necessities": r"einkauf|besorg|supermarkt|apotheke|shop|grocer|errand",
    "clean_home": r"putz|sauber|reinig|staub|wisch|clean|hoover|vacuum",
    "laundry": r"wäsche|wasch(?!en (?:sich|sie|ihn|mich))|bügel|bettwäsche|laundry|washing clothes|ironing",
    "heating": r"heiz|ofen|holz|heating|stove wood",
    "go_outside": r"arzt|termin|begleit|spazier|doctor|appointment|accompan",
    "use_toilet": r"toilette|wc|klo|toilet",
    "incontinence_care": r"inkontinen|einlage|windel|incontinen|pad",
    "prepare_meal": r"koch|zubereit|essen mach|cook|prepare",
    "eat_meal": r"füttern|anreich|schneid|beim essen helf|feed|cut (?:her|his|the) food",
}
_AS_ALWAYS = re.compile(r"wie (?:schon )?immer|schon immer|as (?:we )?always|like always")
_TOGETHER = re.compile(r"\b(?:zusammen|gemeinsam|together)\b")
_HELP_VERB = re.compile(r"helf|hilf|unterstütz|help|assist")


def _non_habit_clauses(words: str) -> list[str]:
    """Clauses that may name help: drops "together as always" and "together" with no help said."""
    kept = []
    for sentence in re.split(r"[.;:!?\n]", words):
        clauses = re.split(r",|\bund\b|\band\b|\baber\b|\bbut\b", sentence)
        for index, clause in enumerate(clauses):
            rest = " ".join(clauses[index:])
            if _AS_ALWAYS.search(clause) or (_TOGETHER.search(clause) and not _HELP_VERB.search(rest)):
                continue
            kept.append(clause)
    return kept
_EVERYTHING = r"\balles\b|\bganz(?:en)? haushalt|everything|all of it|whole household"


def _activities_for(answer: Answer, rule: dict) -> list[str]:
    if "subtasks" in rule:
        tasks = answer.facts.tasks or {}
        picked = [rule["subtasks"][key] for key, ability in tasks.items()
                  if key in rule["subtasks"] and ability in _HELP]
        if picked:
            return list(dict.fromkeys(picked))
        words = " ".join(filter(None, [answer.facts.source_quote, answer.facts.notes, answer.facts.reason])).lower()
        # "Die Wäsche machen wir zusammen wie immer": shared as always is a habit, not help.
        clauses = _non_habit_clauses(words)
        named = [rule["subtasks"][key] for key, pattern in _SUBTASK_WORDS.items()
                 if key in rule["subtasks"] and any(re.search(pattern, c) for c in clauses)]
        if rule.get("group") == "household" and answer.facts.ability == "dependent" and re.search(_EVERYTHING, words):
            named = list(rule["subtasks"].values())  # "I do everything in the household"
        return list(dict.fromkeys(named))
    return [rule["activity"]]


def estimate(session: SessionSnapshot, rules: dict | None = None) -> Estimate:
    rules = rules or load_rules()
    lang = session.lang
    idx = 0 if lang == "de" else 1
    acts = rules["activities"]
    caps = rules.get("group_caps", {})
    lines: list[EstimateLine] = []
    notes: list[EstimateNote] = []
    counted: set[str] = set()
    group_totals: dict[str, float] = {}
    questions_counted = 0

    for section in session.sections:
        for question in section.questions:
            answer = session.answers.get(question.id)
            rule = rules["questions"].get(question.id)
            if answer is None or not answer.confirmed or rule is None:
                continue
            facts = answer.facts
            if rule.get("flag"):
                if getattr(facts, rule["flag"]) is True:
                    activity_ids = [rule["activity"]]
                    notes.append(_note(question.id, "medical_finding", lang))
                else:
                    activity_ids = []
                    if answer.status == "unknown" or getattr(facts, rule["flag"]) is None:
                        notes.append(_note(question.id, "unknown", lang))
            elif answer.status == "unknown" or facts.ability in (None, "unknown"):
                notes.append(_note(question.id, "unknown", lang))
                continue
            elif facts.ability not in _HELP:
                continue
            elif facts.frequency == "occasional":
                notes.append(_note(question.id, "occasional", lang))
                continue
            elif facts.frequency in (None, "unknown", "not_applicable"):
                notes.append(_note(question.id, "frequency_unknown", lang))
                continue
            elif rule["group"] == "care" and facts.frequency != "daily":
                notes.append(_note(question.id, "weekly", lang))
                continue
            else:
                activity_ids = _activities_for(answer, rule)
                if not activity_ids and rule.get("default"):
                    activity_ids = [rule["default"]]
                    notes.append(_note(question.id, "detail_missing", lang))

            added = False
            for activity_id in activity_ids:
                if activity_id in counted:
                    continue
                activity = acts[activity_id]
                hours = float(activity["hours"])
                group = activity.get("group")
                if group in caps:
                    hours = max(0.0, min(hours, caps[group] - group_totals.get(group, 0.0)))
                    group_totals[group] = group_totals.get(group, 0.0) + hours
                counted.add(activity_id)
                lines.append(EstimateLine(question_id=question.id, activity_id=activity_id,
                                          label=activity[lang], hours=hours, source=activity["source"]))
                added = True
            questions_counted += added

    total = sum(line.hours for line in lines)
    level = 0
    for item in rules["levels"]:
        if total > item["more_than_hours"]:
            level = item["level"]
    amount = next((item["amount_eur"] for item in rules["levels"] if item["level"] == level), None)
    band_rule = next(b for b in rules["bands"] if b["up_to_hours"] is None or total <= b["up_to_hours"])
    beyond = total > rules["beyond_level_4"]["more_than_hours"]
    subsidy = level >= rules["subsidy_24h"]["min_level"]
    return Estimate(
        total_hours=total,
        band=Band(id=band_rule["id"], label=band_rule[lang], levels=band_rule["levels"]),
        official_level=level, amount_eur=amount, beyond_level_4=beyond,
        beyond_note=rules["beyond_level_4"]["note_" + lang] if beyond else None,
        subsidy_possible=subsidy,
        subsidy_text=rules["subsidy_24h"]["conditions_" + lang] if subsidy else None,
        thresholds=[item["more_than_hours"] for item in rules["levels"]] + [rules["beyond_level_4"]["more_than_hours"]],
        lines=lines, notes=notes, counted_questions=questions_counted,
        rules_verified=bool(rules["meta"].get("verified", False)), disclaimer=DISCLAIMER[idx])
