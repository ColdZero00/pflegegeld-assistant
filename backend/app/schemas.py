"""The data contract between frontend, backend and rule engine. Change with the whole team."""
from enum import Enum

from pydantic import BaseModel, Field


class CardStatus(str, Enum):
    proposed = "proposed"    # created from the user's sentence, NOT counted yet
    confirmed = "confirmed"  # the user said "yes" -> counted
    removed = "removed"      # the user removed it -> never counted


class Regularity(str, Enum):
    regular = "regular"        # needed every day / as a rule -> counted when confirmed
    occasional = "occasional"  # bad days only -> NOT counted, shown as a note for the assessor


class Card(BaseModel):
    id: str
    activity_id: str                      # key in rules/einstv.yaml
    needs_help: bool = True
    regularity: Regularity = Regularity.regular
    frequency_note: str | None = None     # e.g. "2x per night" (display only, hours are fixed values)
    source_quote: str                     # the user's own sentence (PII already removed)
    status: CardStatus = CardStatus.proposed


class ExtractRequest(BaseModel):
    question_id: str
    answer: str
    lang: str = "de"
    existing_card_ids: list[str] = Field(default_factory=list)


class ExtractResponse(BaseModel):
    cards: list[Card]
    redacted_answer: str


class CalcLine(BaseModel):
    card_id: str
    activity_id: str
    label: str
    hours: float
    rule_id: str                          # e.g. "EinstV:medication" -> link to rules/SOURCES.md


class AssessorNote(BaseModel):
    card_id: str
    activity_id: str
    label: str
    text: str                             # "occasional help, not counted automatically"


class Calculation(BaseModel):
    total_hours: float
    level_range: int                      # 0 = below level 1. Indicative only, never "the level".
    pflegegeld_eur: float | None
    next_threshold: int | None            # next level applies when hours are MORE THAN this
    margin_to_next: float | None          # next_threshold - total_hours (can be 0.0)
    beyond_level_4: bool
    lines: list[CalcLine]
    assessor_notes: list[AssessorNote]
    ignored_unconfirmed: int
    subsidy_hint: bool                    # level range >= 3
    subsidy_conditions: str | None
    rules_verified: bool
    disclaimer: str


class CalculateRequest(BaseModel):
    cards: list[Card]
    lang: str = "de"


class ExplainRequest(BaseModel):
    calculation: Calculation
    lang: str = "de"


class ExplainResponse(BaseModel):
    text: str


class VoiceCommandRequest(BaseModel):
    text: str
    lang: str = "de"


class VoiceCommand(BaseModel):
    action: str                           # confirm | remove | correction
    correction_text: str | None = None


class ReportRequest(BaseModel):
    cards: list[Card]
    lang: str = "de"
    persona_label: str | None = None      # e.g. "Maria K." for the demo
