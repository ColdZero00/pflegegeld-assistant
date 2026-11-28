"""LLM wrapper. The LLM only (1) extracts card proposals from a sentence and (2) explains numbers it is given.
It never calculates hours or decides a level. MOCK mode (no API key) is fully deterministic."""
import json
import re
import uuid

from .config import settings
from .engine import load_questions, load_rules
from .privacy_guard import sanitize_for_external, sanitize_payload
from .schemas import Calculation, Card, CardStatus, Regularity

_KEYWORDS = {
    "dressing": r"anzieh|ankleid|auskleid|anzuz|dress|clothes",
    "body_care": r"wasch|dusch|zähne|körperpflege|bath|shower|wash",
    "meal_prep": r"koch|zubereit|mahlzeit|cook|prepar",
    "eating": r"essen|füttern|anreich|schneid|eating|feed",
    "toilet": r"toilett|notdurft|wc\b|toilet",
    "incontinence": r"inkontinenz|windel|einnäss|incontinen|diaper",
    "medication": r"medikament|tablette|tabletten|pillen|medication|pills",
    "moving_inside": r"bewegen|aufsteh|steht .*auf|gehen|treppe|nachts|night|walk|stairs",
    "shopping": r"einkauf|einkaufen|shopping|groceries",
    "cleaning": r"putz|reinig|clean",
    "laundry": r"wäsche|waschen der|laundry",
    "heating": r"heiz|holz|heating",
    "mobility_outside": r"begleit|arzt|außer haus|outside|appointments",
}
_OCCASIONAL = re.compile(r"manchmal|gelegentlich|schlechte tage|(ein|zwei|drei)[- ,]*(bis )?(zwei|drei|vier)?[- ]*mal die woche|sometimes|occasionally|bad days|times a week", re.I)
_NO_HELP = re.compile(r"^\W*(nein|nö|no|nope)\b|selbst(ständig)?\b|allein(e)?\b(?! anziehen)|on her own|by herself|no help", re.I)
_FREQ = re.compile(r"\b(?:ein|zwei|drei|vier|fünf|\d+)\s*mal\b(?:\s+(?:pro|die)\s+\w+)?|\b(?:once|twice|\d+ times)\b(?:\s+(?:a|per)\s+\w+)?", re.I)


def _new_id() -> str:
    return uuid.uuid4().hex[:8]


def _question(question_id: str) -> dict:
    for q in load_questions():
        if q["id"] == question_id:
            return q
    raise ValueError(f"Unknown question_id: {question_id}")


def _allowed_activities(question: dict) -> list[str]:
    return question["activity_ids"] or list(load_rules()["activities"].keys())


# ---------------------------------------------------------------- extraction
def _mock_extract(question: dict, answer: str) -> list[dict]:
    allowed = _allowed_activities(question)
    if _NO_HELP.search(answer) and not _OCCASIONAL.search(answer):
        return []
    hits = [a for a in allowed if re.search(_KEYWORDS.get(a, "$^"), answer, re.I)]
    if not hits and len(question["activity_ids"]) == 1:
        hits = list(question["activity_ids"])          # the answer is about the asked activity
    regularity = "occasional" if _OCCASIONAL.search(answer) else "regular"
    freq = _FREQ.search(answer)
    return [{"activity_id": a, "needs_help": True, "regularity": regularity,
             "frequency_note": freq.group(0).strip() if freq else None} for a in hits]


def _anthropic_extract(question: dict, answer: str, lang: str) -> list[dict]:
    # This boundary also protects direct calls that bypass the HTTP API.
    safe_answer = sanitize_for_external(answer)
    import anthropic  # imported lazily so mock mode needs no key

    allowed = _allowed_activities(question)
    tool = {
        "name": "propose_cards",
        "description": "Propose care-activity cards that the family member's sentence supports.",
        "input_schema": {
            "type": "object",
            "properties": {"cards": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "activity_id": {"type": "string", "enum": allowed},
                    "needs_help": {"type": "boolean"},
                    "regularity": {"type": "string", "enum": ["regular", "occasional"]},
                    "frequency_note": {"type": ["string", "null"]},
                },
                "required": ["activity_id", "needs_help", "regularity"],
            }}},
            "required": ["cards"],
        },
    }
    system = (
        "You extract care activities from one sentence of a family member. "
        "Use only the allowed activity ids. Do NOT estimate hours. "
        "regularity=regular if help is needed as a rule, occasional if only on some days. "
        "If no help is needed, return an empty list. Never invent facts that are not in the sentence."
    )
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    msg = client.messages.create(
        model=settings.llm_model, max_tokens=500, system=system, tools=[tool],
        tool_choice={"type": "tool", "name": "propose_cards"},
        messages=[{"role": "user", "content": f"Question asked: {question[lang if lang in question else 'en']}\nAnswer: {safe_answer}"}],
    )
    for block in msg.content:
        if block.type == "tool_use":
            return [c for c in block.input.get("cards", []) if c.get("activity_id") in allowed]
    return []


def extract_cards(question_id: str, redacted_answer: str, lang: str = "de") -> list[Card]:
    """`redacted_answer` must already have passed app.privacy.redact."""
    q = _question(question_id)
    raw = _mock_extract(q, redacted_answer) if settings.use_mock else _anthropic_extract(q, redacted_answer, lang)
    return [Card(id=_new_id(), activity_id=r["activity_id"], needs_help=r.get("needs_help", True),
                 regularity=Regularity(r.get("regularity", "regular")), frequency_note=r.get("frequency_note"),
                 source_quote=redacted_answer, status=CardStatus.proposed) for r in raw]


# ---------------------------------------------------------------- explanation
def _template_explain(calc: Calculation, lang: str) -> str:
    h = f"{calc.total_hours:g}"
    de = lang == "de"
    if calc.level_range == 0:
        rng = "unterhalb der Stufe 1" if de else "below the range of level 1"
    else:
        rng = f"im Bereich der Pflegegeldstufe {calc.level_range}" if de else f"in the range of level {calc.level_range}"
    parts = [f"Auf Basis Ihrer bestätigten Angaben beträgt der geschätzte Pflegebedarf etwa {h} Stunden pro Monat, {rng}."
             if de else
             f"Based on your confirmed answers, the estimated care need is about {h} hours/month, {rng}."]
    if calc.subsidy_hint:
        parts.append("Bei Stufe 3 oder höher können Sie die Förderung der 24-Stunden-Betreuung beantragen (bis zu 800 EUR/Monat, Bedingungen gelten)."
                     if de else
                     "At level 3 or higher, you could apply for the 24h-care subsidy (up to 800 EUR/month, conditions apply).")
    if calc.assessor_notes:
        names = ", ".join(n.label for n in calc.assessor_notes)
        parts.append(f"Erwähnen Sie beim Termin unbedingt: {names} (gelegentliche Hilfe, nicht automatisch gezählt)."
                     if de else
                     f"Make sure to tell the assessor about: {names} (occasional help, not counted automatically).")
    if calc.ignored_unconfirmed:
        parts.append(f"{calc.ignored_unconfirmed} Angabe(n) sind noch nicht bestätigt und zählen nicht."
                     if de else f"{calc.ignored_unconfirmed} answer(s) are not confirmed yet and are not counted.")
    parts.append(calc.disclaimer)
    return " ".join(parts)


def _anthropic_explain(calc: Calculation, lang: str) -> str:
    # Calculation labels, notes and disclaimers can contain client-supplied
    # text. Filter every string before constructing any provider client.
    safe_calculation = sanitize_payload(calc.model_dump(mode="json"))
    # The legacy endpoint accepts a caller-supplied calculation. A numeric
    # field could also contain an identifier, so check the serialized payload.
    safe_payload = sanitize_for_external(json.dumps(safe_calculation, ensure_ascii=False))
    import anthropic

    system = (
        "You explain a care-hours estimate to a family member in plain, calm language, in "
        + ("German" if lang == "de" else "English") + ". 4 to 6 sentences. "
        "Use ONLY the numbers in the JSON. Say 'estimated' and 'in the range of level X'; never say 'qualifies', "
        "'correct level' or 'you will get'. Mention assessor_notes as things to tell the assessor. "
        "If subsidy_hint is true, say they 'could apply' and mention the conditions. End with the disclaimer text exactly."
    )
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    msg = client.messages.create(model=settings.llm_model, max_tokens=500, system=system,
                                 messages=[{"role": "user", "content": safe_payload}])
    return "".join(b.text for b in msg.content if b.type == "text").strip()


def explain(calc: Calculation, lang: str = "de") -> str:
    # TODO (hardening): check that every number in the LLM text appears in `calc`; fall back to the template if not.
    return _template_explain(calc, lang) if settings.use_mock else _anthropic_explain(calc, lang)
