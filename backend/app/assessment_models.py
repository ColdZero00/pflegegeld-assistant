"""Typed contracts for the temporary, backend-controlled interview."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

Language = Literal["de", "en"]
Ability = Literal["independent", "partial", "dependent", "unknown"]
Frequency = Literal["daily", "weekly", "occasional", "not_applicable", "unknown"]
Source = Literal["self", "relative", "caregiver", "unknown"]
Phase = Literal["awaiting_ready", "interview", "section_review", "completed"]
InterviewState = Literal["subject", "question", "clarification", "section_review", "completed"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Localized(Model):
    de: str
    en: str


class Question(Model):
    id: str
    label: Localized
    prompt: Localized
    guidance: Localized
    subtasks: list[str]


class Section(Model):
    id: str
    title: Localized
    questions: list[Question]


class Facts(Model):
    ability: Ability | None = None
    physical_help: StrictBool | None = None
    guidance: StrictBool | None = None
    supervision: StrictBool | None = None
    frequency: Frequency | None = None
    reason: str | None = Field(default=None, max_length=1000)
    source: Source | None = None
    source_quote: str | None = Field(default=None, max_length=4000)
    notes: str | None = Field(default=None, max_length=2000)
    aids: str | None = Field(default=None, max_length=1000)
    unknown_reason: str | None = Field(default=None, max_length=1000)
    tasks: dict[str, Ability] | None = None
    # Only for the "supervision" question: has a doctor diagnosed dementia or a severe
    # psychological impairment? (EinstV § 1 Abs. 6, +45 h.) Never inferred by the AI.
    diagnosed_dementia: StrictBool | None = None

    @field_validator("tasks")
    @classmethod
    def bounded_tasks(cls, value: dict[str, Ability] | None):
        if value is not None and (len(value) > 20 or any(len(key) > 64 for key in value)):
            raise ValueError("Too many or invalid subtask identifiers")
        return value


class Answer(Model):
    question_id: str
    facts: Facts
    status: Literal["partial", "pending_review", "unknown", "confirmed"]
    confirmed: bool = False


class Subject(Model):
    """Who the interview is about. `relation` is a key from app.subject.RELATIONS, never a name."""
    kind: Literal["self", "other"]
    relation: str | None = Field(default=None, pattern=r"^[a-z_]{1,30}$")


class SessionSnapshot(Model):
    id: str
    lang: Language
    revision: int
    phase: Phase
    section_id: str | None
    question_id: str | None
    sections: list[Section]
    answers: dict[str, Answer]
    missing_fields: list[str]
    expires_in_seconds: int
    subject: Subject | None = None
    # True while the assistant asks who the answers are about after an inconsistency.
    subject_check: bool = False
    # Server-owned conversational FSM; language/poll/retry never reset its budget.
    interview_state: InterviewState = "subject"
    clarification_used: bool = False
    active_prompt: Localized | None = None


class StartRequest(Model):
    lang: Language = "de"
    consent: Literal[True]

    @field_validator("consent", mode="before")
    @classmethod
    def explicit_consent(cls, value):
        if value is not True:
            raise ValueError("Explicit consent is required")
        return value


class StartResponse(Model):
    access_token: str
    session: SessionSnapshot


class Command(Model):
    revision: int = Field(ge=0, strict=True)
    command_id: str = Field(min_length=1, max_length=100)


class AnswerRequest(Command):
    question_id: str = Field(min_length=1, max_length=64)
    facts: Facts


class LanguageRequest(Command):
    lang: Language


class UnknownRequest(Command):
    question_id: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=1000)
    source: Source


class ConfirmSectionRequest(Command):
    section_id: str = Field(min_length=1, max_length=64)
    corrections: dict[str, Facts] = Field(default_factory=dict, max_length=6)


class RepeatSectionRequest(Command):
    section_id: str = Field(min_length=1, max_length=64)
    question_ids: list[str] = Field(min_length=1, max_length=6)


class AssessmentConfig(Model):
    sections: list[Section]
    realtime_available: bool = False
    assistant_available: bool = False
    privacy_filter_configured: bool = False
    speech_available: bool = False
    tts_available: bool = False
    # Which AI profile/providers this server runs (docs/13-ai-profiles.md).
    profile: str = "hybrid"
    chat_provider: str = "openai"
    stt_provider: str = "local"
    tts_provider: str = "elevenlabs"
