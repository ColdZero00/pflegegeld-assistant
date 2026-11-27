"""Deterministic rule engine. NO LLM in here, ever. Only confirmed, regular cards count."""
from functools import lru_cache
from pathlib import Path

import yaml

from .config import settings
from .schemas import AssessorNote, CalcLine, Calculation, Card, CardStatus, Regularity

DISCLAIMER = {
    "en": "This is a preparation aid, not a decision. The decision is made by the assessor and the PVA.",
    "de": "Dies ist eine Vorbereitungshilfe, keine Entscheidung. Die Entscheidung trifft der Gutachter / die PVA.",
}


@lru_cache(maxsize=4)
def load_rules(path: str | None = None) -> dict:
    p = Path(path) if path else settings.rules_dir / "einstv.yaml"
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=2)
def load_questions(path: str | None = None) -> list[dict]:
    p = Path(path) if path else settings.rules_dir / "questions.yaml"
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f)["questions"]


def level_range_for(hours: float, rules: dict) -> int:
    level = 0
    for lv in rules["levels"]:
        if hours > lv["more_than_hours"]:
            level = lv["level"]
    return level


def calculate(cards: list[Card], rules: dict | None = None, lang: str = "de") -> Calculation:
    rules = rules or load_rules()
    acts = rules["activities"]
    caps = rules.get("group_caps", {})
    label_key = "de" if lang == "de" else "en"

    lines: list[CalcLine] = []
    notes: list[AssessorNote] = []
    seen: set[str] = set()
    group_totals: dict[str, float] = {}
    ignored = 0

    for c in cards:
        if c.activity_id not in acts:
            raise ValueError(f"Unknown activity_id: {c.activity_id}")
        a = acts[c.activity_id]
        if c.status == CardStatus.removed or not c.needs_help:
            continue
        if c.status != CardStatus.confirmed:
            ignored += 1
            continue
        if c.regularity == Regularity.occasional:
            notes.append(AssessorNote(
                card_id=c.id, activity_id=c.activity_id, label=a[label_key],
                text=("Occasional help, not counted automatically. Tell the assessor."
                      if lang == "en" else
                      "Gelegentliche Hilfe, wird nicht automatisch gezählt. Bitte beim Termin erwähnen."),
            ))
            continue
        if c.activity_id in seen:  # each activity counts once
            continue
        seen.add(c.activity_id)

        hours = float(a["hours"])
        group = a.get("group")
        if group in caps:
            room = caps[group] - group_totals.get(group, 0.0)
            hours = max(0.0, min(hours, room))
            group_totals[group] = group_totals.get(group, 0.0) + hours
        lines.append(CalcLine(card_id=c.id, activity_id=c.activity_id, label=a[label_key],
                              hours=hours, rule_id=f"EinstV:{c.activity_id}"))

    total = sum(l.hours for l in lines)
    level = level_range_for(total, rules)
    amount = next((lv["amount_eur"] for lv in rules["levels"] if lv["level"] == level), None)
    nxt = next((lv["more_than_hours"] for lv in rules["levels"] if lv["more_than_hours"] >= total), None)
    sub = rules["subsidy_24h"]
    subsidy = level >= sub["min_level"]
    return Calculation(
        total_hours=total,
        level_range=level,
        pflegegeld_eur=amount,
        next_threshold=nxt,
        margin_to_next=(nxt - total) if nxt is not None else None,
        beyond_level_4=total > rules["beyond_level_4"]["more_than_hours"],
        lines=lines,
        assessor_notes=notes,
        ignored_unconfirmed=ignored,
        subsidy_hint=subsidy,
        subsidy_conditions=sub["conditions_de" if lang == "de" else "conditions_en"] if subsidy else None,
        rules_verified=bool(rules["meta"].get("verified", False)),
        disclaimer=DISCLAIMER[lang if lang in DISCLAIMER else "en"],
    )
