"""Fast answer analysis before the big model (docs/20-fast-engine.md).

Tier 1 – rules (~0 ms): only unambiguous short answers ("she does it herself, no problem",
          "every day" when frequency is asked, "I don't know").
Tier 2 – a small local model (~1–2 s): Ollama with a tiny per-question JSON form enforced by
          the server (structured output), temperature 0, thinking off. It also says whether the
          answer was clear; anything unclear goes to tier 3.
Tier 3 – the big model (conversation.propose), only when tiers 1 and 2 are not sure.

Every tier only PROPOSES facts. The interview state machine still validates them, asks at most
one clarification and records unknown, exactly as for the big model. Text sent here never leaves
the machine (local rules and a local model).
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

import httpx

from . import answer_bank, assessment, debug_log
from .assessment_models import Facts, SessionSnapshot
from .config import settings
from .chat_providers import record_usage
from .subject import is_self, relations_in


@dataclass
class FastResult:
    engine: str            # "rules" or "fast_model"
    action: str            # "save" | "clarify" | "unknown"
    facts: Facts
    bridge: str


# ---------------------------------------------------------------- tier 1: rules
_HELP_WORDS = re.compile(
    r"hilf|helf|unterstütz|erinner|brauch|benötig|manchmal|aber|\bnur\b|nicht mehr|schwer|mühe|kann nicht|"
    r"schafft (?:es )?nicht|stürz|gefahr|vergess|vergiss|angst|tochter|sohn|pflege|"
    r"help|remind|need|sometimes|\bbut\b|\bonly\b|except|difficult|hard|can'?t|cannot|struggl|fall|forget|"
    r"daughter|\bson\b|husband|wife|"
    # Past or changed abilities ("used to", "früher") mean the opposite of managing now.
    r"used to|anymore|any more|früher|damals|konnte|war mal|nicht mehr|seit (?:kurzem|einiger)|lately|recently|"
    # Contracted negations and incontinence aids never mean "manages alone".
    r"n't\b|\bnot\b|\bnever\b|windel|einlage|inkontinen|diaper|nappy|pads?\b|incontinen", re.IGNORECASE)
# "As I said, he cannot do it himself" / "Someone needs to do it for him": the whole activity is done by others.
_CANNOT_AT_ALL = re.compile(
    r"(?:can'?t|cannot|kann|schafft)\s+(?:es\s+|das\s+)?(?:gar\s+)?(?:nicht|nichts|do\s+(?:it|that|anything))"
    r"(?:\s+mehr)?\s+(?:selbst|allein|(?:by\s+)?(?:him|her|my)self|on\s+(?:his|her|my)\s+own)|"
    r"(?:someone|somebody|jemand)\s+(?:needs?\s+to|has\s+to|must|muss)\s+(?:do\s+it|das|es)(?:\s+(?:für|for)\s+(?:ihn|sie|mich|him|her|me))?(?:\s+(?:machen|tun|übernehmen))?|"
    r"(?:i|we|ich|wir)\s+(?:do|does|mache|machen)\s+(?:it|everything|that|alles|das)\s+(?:for|für)\s+(?:him|her|ihn|sie)|"
    r"(?:gar\s+nichts|nothing)\s+(?:mehr\s+)?(?:selbst|allein|(?:him|her)self|on\s+(?:his|her)\s+own)", re.IGNORECASE)
_CAUSE = re.compile(r"\b(?:weil|wegen|seit|seitdem|nach dem|nach der|da (?:sie|er|ich)|gebrochen|gelähmt|"
                    r"because|since|due to|after (?:the|her|his|my)|broken|paralys)", re.IGNORECASE)
# When the interview is about someone else, "I" in the answer is usually the helper.
_HELPER_SELF = re.compile(r"\bich\b|\bwir\b|\bi\b|\bme\b|\bwe\b", re.IGNORECASE)
_INDEPENDENT = re.compile(
    r"\b(?:allein|alleine|selbst|selber|selbstständig|selbständig|ohne hilfe|kein problem|problemlos|keine hilfe|"
    r"klappt gut|geht gut|alles gut|herself|himself|myself|by (?:her|him|my)self|alone|on (?:her|his|my) own|"
    r"without (?:any )?help|no problem|no help|fine|independent(?:ly)?)\b", re.IGNORECASE)
_UNKNOWN = re.compile(
    r"^\W*(?:ich\s+|das\s+)?(?:weiß\s+(?:ich\s+|es\s+|das\s+)?nicht(?:\s+(?:so\s+)?genau)?|i'?m\s+not\s+sure|keine\s+ahnung|i\s+don'?t\s+know|"
    r"no\s+idea|not\s+sure|keine\s+angabe)\W*$", re.IGNORECASE)
# "Can't be left alone" leaves no doubt that someone has to be near (only the dementia finding is still open).
_NOT_ALONE = re.compile(
    r"allein\w*\s+(?:lassen|bleiben)\s+(?:kann\s+(?:ich|man)\s+(?:sie|ihn)\s+)?(?:geht\s+|kann\s+\w+\s+)?(?:gar\s+)?nicht|"
    r"(?:kann|darf)\s+(?:ich\s+)?(?:sie|ihn|man\s+\w+)\s+nicht\s+(?:mehr\s+)?allein|"
    r"nicht\s+(?:mehr\s+)?allein\s+(?:lassen|bleiben)|immer\s+jemand\s+(?:da|in der nähe|bei)|"
    r"(?:can'?t|cannot|can not)\s+(?:be\s+)?(?:left\s+|stay\s+)?alone|never\s+(?:be\s+)?left\s+alone|"
    r"someone\s+(?:always\s+)?(?:has|needs)\s+to\s+be\s+(?:there|around|with)", re.IGNORECASE)
# "Someone has to do all of it for him" – the whole household, nothing to ask about its scope.
_ALL_FOR_THEM = re.compile(
    r"\b(?:alles|den\s+ganzen\s+haushalt|komplett)\b.{0,40}\bfür\s+(?:ihn|sie|mich)\b|"
    r"\bfür\s+(?:ihn|sie|mich)\b.{0,30}\b(?:alles|komplett)\b|"
    r"\b(?:everything|all of it|the whole household)\b.{0,30}\bfor\s+(?:him|her|me)\b|"
    r"\b(?:do|does)\s+(?:everything|it all|all of it)\s+for\s+(?:him|her|me)\b", re.IGNORECASE)
# A watch, phone or app reminds – no person is needed for the tablets.
_DEVICE_REMINDER = re.compile(
    r"\b(?:uhr|handy|smartphone|wecker|app|alarm|phone|watch|smartwatch|timer)\b.{0,25}\b(?:erinner|remind)|"
    r"\b(?:erinner|remind)\w*.{0,25}\b(?:uhr|handy|wecker|app|alarm|phone|watch|timer)\b", re.IGNORECASE)
_PERSON_REMINDS = re.compile(
    r"\b(?:ich|wir|tochter|sohn|frau|mann|pflegerin|i|we|daughter|son|wife|husband|carer|nurse)\b\s+(?:\w+\s+){0,2}"
    r"(?:erinner|remind)|\b(?:wochenbox|herricht|richte|sortier|pill organi[sz]er|sorts?)\b", re.IGNORECASE)
_FREQUENCY = {
    "daily": re.compile(r"täglich|jeden (?:tag|morgen|abend)|jede nacht|morgens und abends|mal (?:am|pro) tag|"
                        r"every (?:day|morning|evening|night)|daily|each day|times a day|a day\b", re.IGNORECASE),
    "weekly": re.compile(r"wöchentlich|jede woche|(?:ein|zwei|drei)mal (?:in der|pro|die) woche|mal (?:in der|pro) woche|"
                         r"every week|weekly|times a week|once a week|a week\b", re.IGNORECASE),
    "occasional": re.compile(r"manchmal|ab und zu|gelegentlich|selten|hin und wieder|sometimes|now and then|"
                             r"occasionally|rarely|once in a while", re.IGNORECASE),
}


_STRONG = re.compile(r"\b(?:allein|alleine|ohne hilfe|kein problem|problemlos|keine hilfe|alone|on (?:her|his|my) own|"
                     r"without (?:any )?help|no problem|no help)\b", re.IGNORECASE)
_SUBJECT = re.compile(r"\b(?:er|sie|ich|he|she|i|they|mein\w*|my|das|it)\b", re.IGNORECASE)


def _independent(text: str) -> bool:
    """Clearly says "manages alone". A bare "himself/selbst" needs a subject (garbled transcripts)."""
    if not _INDEPENDENT.search(text):
        return False
    return bool(_STRONG.search(text)) or bool(re.search(
        r"\b(?:er|sie|ich|he|she|i|they)\b.{0,40}\b(?:selbst|selber|selbstständig|selbständig|himself|herself|myself|"
        r"by (?:her|him|my)self|independent(?:ly)?)\b", text, re.IGNORECASE))


def _words(text: str) -> int:
    return len(re.findall(r"\w+", text))


def rules(snapshot: SessionSnapshot, text: str) -> FastResult | None:
    """Only answers whose meaning is certain; everything else returns None."""
    if not settings.fast_engine:
        return None
    if snapshot.phase != "interview" or not snapshot.question_id or snapshot.subject_check:
        return None
    focus = snapshot.missing_fields[0] if snapshot.missing_fields else "ability"
    if _UNKNOWN.match(text) and _words(text) <= 6:
        reason = ("Die befragte Person wusste es nicht – bitte beim Begutachtungstermin klären." if snapshot.lang == "de"
                  else "The person answering did not know – please clarify at the assessment visit.")
        return FastResult("rules", "unknown", Facts(ability="unknown", unknown_reason=reason), "")
    if focus == "frequency" and _words(text) <= 12:
        found = [name for name, pattern in _FREQUENCY.items() if pattern.search(text)]
        if len(found) == 1:
            return FastResult("rules", "save", Facts(frequency=found[0]), _bridge("help", snapshot))
    if focus in ("ability", "help_type") and _words(text) <= 30 and _CANNOT_AT_ALL.search(text) \
            and not re.search(r"\b(?:aber|außer|nur|but|except|only|sometimes|manchmal)\b", text, re.IGNORECASE):
        # The answer's own words are the reason when they give one ("since both arms are broken").
        reason = text if _CAUSE.search(text) else None
        return FastResult("rules", "save", Facts(ability="dependent", physical_help=True, reason=reason), _bridge("help", snapshot))
    if snapshot.question_id == "supervision" and focus in ("ability", "help_type") and _words(text) <= 25 \
            and _NOT_ALONE.search(text):
        return FastResult("rules", "save", Facts(ability="dependent", supervision=True, frequency="daily", reason=text),
                          _bridge("help", snapshot))
    if snapshot.question_id == "shopping" and focus in ("ability", "help_type") and _words(text) <= 20 \
            and _ALL_FOR_THEM.search(text) and not re.search(r"\b(?:außer|nur|but|except|only)\b", text, re.IGNORECASE):
        return FastResult("rules", "save", Facts(ability="dependent", physical_help=True, frequency="weekly", reason=text),
                          _bridge("help", snapshot))
    if snapshot.question_id == "medication" and focus == "ability" and _words(text) <= 18 and _DEVICE_REMINDER.search(text) \
            and _INDEPENDENT.search(text) and not _PERSON_REMINDS.search(text):
        return FastResult("rules", "save", Facts(ability="independent"), _bridge("independent", snapshot))
    helper_named = not is_self(snapshot.subject) and _HELPER_SELF.search(text)
    if focus == "ability" and _words(text) <= 18 and _independent(text) and not _HELP_WORDS.search(text) \
            and not helper_named and not relations_in(text) and not re.search(r"\bnicht\b|\bnot\b|\bno\b(?! problem| help)", text, re.IGNORECASE):
        return FastResult("rules", "save", Facts(ability="independent"), _bridge("independent", snapshot))
    return None


# ---------------------------------------------------------------- tier 1b: answer bank
def bank(snapshot: SessionSnapshot, text: str) -> FastResult | None:
    """An answer that is almost word for word a known frequent answer (rules/answer_bank.yaml)."""
    if not settings.fast_engine:
        return None
    with debug_log.step("answer_bank_match"):
        found = answer_bank.match(snapshot, text)
    if not found:
        return None
    example, score = found
    debug_log.note(answer_bank_score=round(score, 2))
    facts = Facts.model_validate(example.facts)
    kind = "independent" if facts.ability == "independent" else "help"
    return FastResult("answer_bank", "save", facts, _bridge(kind, snapshot) if example.focus in ("ability", "help_type") else "")


def _as_form(facts: dict) -> str:
    """Show an example's facts in the small model's form vocabulary."""
    names = {"physical_help": "physical_help", "guidance": "reminders_or_guidance", "supervision": "someone_nearby_for_safety"}
    parts = [f"ability={facts['ability']}"] if facts.get("ability") else []
    parts += [f"{names[key]}={'yes' if facts[key] else 'no'}" for key in names if key in facts]
    if facts.get("frequency"):
        parts.append(f"frequency={facts['frequency']}")
    if "diagnosed_dementia" in facts:
        parts.append(f"diagnosed_dementia={'yes' if facts['diagnosed_dementia'] else 'no'}")
    return ", ".join(parts) or "nothing to note"


# ---------------------------------------------------------------- tier 2: small local model
_TRI = {"type": "string", "enum": ["yes", "no", "not_said"]}
_SCHEMA = {
    "type": "object",
    "properties": {
        "clear": {"type": "boolean"},
        "about_someone_else": {"type": "boolean"},
        "ability": {"type": "string", "enum": ["independent", "partial", "dependent", "unknown", "not_said"]},
        "physical_help": _TRI, "reminders_or_guidance": _TRI, "someone_nearby_for_safety": _TRI,
        "frequency": {"type": "string", "enum": ["daily", "weekly", "occasional", "not_said"]},
        "reason": {"type": "string", "maxLength": 160},
    },
    "required": ["clear", "about_someone_else", "ability", "physical_help", "reminders_or_guidance",
                 "someone_nearby_for_safety", "frequency", "reason"],
}
_PROMPT = """You fill a tiny form from ONE answer in an Austrian care-allowance interview.
Activity: {activity}. Question asked: {asked}
The answer describes {who}. Known so far: {known}
Earlier activities: {earlier}{implied}
Rules: judge like an assessor. independent = manages alone. partial = needs help with some
parts or sometimes (minor help with one small part is partial). dependent = someone must do
most of it. Help given only out of habit is not a need. Use not_said for anything the answer
does not say. reason: why it is hard, in the answer's own words, max 12 words, else "".
Examples of how similar answers are noted:
{examples}
clear = false if the answer is vague, contradictory, off-topic, a question, or you are unsure.
about_someone_else = true if it describes a different person's own abilities.
Answer: {answer}"""


def fast_model(snapshot: SessionSnapshot, text: str, known: Facts | None) -> FastResult | None:
    """One small structured call; None when unavailable, slow, unclear or about someone else."""
    if not settings.fast_engine or not settings.fast_llm_model or snapshot.subject_check:
        return None
    question = assessment.QUESTIONS.get(snapshot.question_id or "")
    if question is None:
        return None
    asked = (snapshot.active_prompt.en if snapshot.active_prompt else question.prompt.en)
    who = "the user themselves" if is_self(snapshot.subject) else f"the person the user cares for ({snapshot.subject.relation})"
    known_text = json.dumps(known.model_dump(exclude_none=True, exclude={"source_quote", "source"}), ensure_ascii=False) if known else "{}"
    with debug_log.step("answer_bank_examples"):
        shots = "\n".join(f"- \"{example.text}\" -> {_as_form(example.facts)}"
                          for example in answer_bank.examples(snapshot, text)) or "- (none)"
    from . import implications
    implied = implications.for_question(snapshot)
    prompt = _PROMPT.format(activity=question.label.en, asked=asked, who=who, known=known_text, answer=text[:1500],
                            examples=shots, earlier=json.dumps(implications.summary(snapshot), ensure_ascii=False),
                            implied=f"\nAssumed from earlier answers (the question asked to confirm it): {implied.hint}" if implied else "")
    base = settings.local_llm_base_url.rstrip("/").removesuffix("/v1")
    selected_model = settings.fast_llm_model
    try:
        debug_log.note(fast_model=selected_model)
        with debug_log.step("fast_model"), httpx.Client(timeout=settings.fast_llm_timeout_seconds) as client:
            response = client.post(base + "/api/chat", json={
                "model": selected_model, "stream": False, "think": False, "format": _SCHEMA,
                "keep_alive": settings.ollama_keep_alive,
                "options": {"temperature": 0, "num_predict": 160},
                "messages": [{"role": "user", "content": prompt}],
            }, extensions=debug_log.http_extensions())
            response.raise_for_status()
            with debug_log.step("fast_decode"):
                body = response.json()
                record_usage(body, provider="local", model=selected_model)
                data = json.loads(body["message"]["content"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        debug_log.note(fast_model_failed=type(error).__name__)
        return None
    if not isinstance(data, dict) or not data.get("clear") or data.get("about_someone_else"):
        debug_log.note(fast_model_unclear=True)
        return None
    flags = {"physical_help": data.get("physical_help"), "guidance": data.get("reminders_or_guidance"),
             "supervision": data.get("someone_nearby_for_safety")}
    values: dict = {key: value == "yes" for key, value in flags.items() if value in ("yes", "no")}
    if data.get("ability") in ("independent", "partial", "dependent"):
        values["ability"] = data["ability"]
    if data.get("frequency") in ("daily", "weekly", "occasional"):
        values["frequency"] = data["frequency"]
    if isinstance(data.get("reason"), str) and data["reason"].strip():
        values["reason"] = data["reason"].strip()[:300]
    if values.get("ability") == "independent":
        # "Manages alone" with a kind of help or a frequency is contradictory: let the big model decide.
        if any(values.get(key) for key in ("physical_help", "guidance", "supervision")) or "frequency" in values:
            return None
        values = {"ability": "independent"}
    if not values:
        return None
    try:
        facts = Facts.model_validate(values)
    except ValueError:
        return None
    kind = "independent" if facts.ability == "independent" else "help"
    return FastResult("fast_model", "save", facts, _bridge(kind, snapshot))


# ---------------------------------------------------------------- predefined warm sentences
_BRIDGES = {
    "independent": {"de": ("Schön, das klappt also gut.", "Gut zu hören, danke.", "Prima, das notiere ich so."),
                    "en": ("Good, so that works well.", "Good to hear, thank you.", "Lovely, I'll note that down.")},
    "help": {"de": ("Danke, das notiere ich mir so.", "Verstehe, danke für die Erklärung.", "Danke, das hilft mir weiter."),
             "en": ("Thank you, I'll note that down.", "I see, thanks for explaining.", "Thank you, that helps.")},
}


def _bridge(kind: str, snapshot: SessionSnapshot) -> str:
    options = _BRIDGES[kind][snapshot.lang if snapshot.lang in ("de", "en") else "de"]
    return options[(snapshot.revision + len(snapshot.answers)) % len(options)]


def bridges(lang: str) -> list[str]:
    return [text for group in _BRIDGES.values() for text in group[lang]]
