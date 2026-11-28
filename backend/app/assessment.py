"""Ephemeral assessment state and progression, independent of the voice provider.

Only explicit browser actions may start an interview or approve a section. Tools
can propose facts, but every mutation passes the same phase/revision checks.
"""
from collections import OrderedDict
from dataclasses import dataclass, field
from hashlib import sha256
import hmac
import json
import math
import secrets
from threading import RLock
import time
from typing import Callable

from pydantic import ValidationError

from .assessment_models import (Answer, Facts, Language, Localized, Question, Section, Subject,
                                SessionSnapshot, Source, StartResponse)
from .config import settings
from .privacy import redact
from .subject import describe, is_self


def _question(identifier, de, en, prompt_de, prompt_en, guidance_de, guidance_en, tasks):
    return Question(id=identifier, label={"de": de, "en": en},
                    prompt={"de": prompt_de, "en": prompt_en},
                    guidance={"de": guidance_de, "en": guidance_en}, subtasks=tasks)


# Prompts address the person receiving care directly ("you" / "Sie"); a relative
# can still answer, and the conversation then records them as the source.
# Guidance is background for the model's interpretation, not a list of questions.
SECTIONS = [
    Section(id="personal_care", title={"de": "Persönliche Pflege", "en": "Personal care"}, questions=[
        _question("dressing", "An- und Auskleiden", "Dressing",
                  "Wie kommen Sie morgens mit dem Anziehen zurecht?",
                  "How do you get on with getting dressed in the morning?",
                  "Umfasst Kleidung auswählen, anziehen und ausziehen. Hilfe kann körperlich sein, aus Erinnerungen oder Anleitung bestehen oder Aufsicht sein. Die übliche Aufgabenteilung belegt keinen Hilfebedarf.",
                  "Covers choosing clothes, putting them on and taking them off. Help may be physical, reminders or guidance, or supervision. Usual task sharing does not establish a care need.",
                  ["select_clothes", "put_on_clothes", "remove_clothes"]),
        _question("body_care", "Körperpflege", "Personal hygiene",
                  "Wie kommen Sie beim Waschen und bei der Körperpflege zurecht?",
                  "How do you manage washing and personal hygiene?",
                  "Umfasst Waschen, Zähne oder Prothesen und Duschen oder Baden, auch mit Hilfsmitteln. Niemand soll Fähigkeiten vorführen.",
                  "Covers washing, teeth or dentures, and showering or bathing, including aids. Do not ask anyone to demonstrate abilities.",
                  ["washing", "teeth_or_dentures", "shower_or_bath"]),
        _question("medication", "Medikamente", "Medication",
                  "Wie kommen Sie mit Ihren Medikamenten zurecht?",
                  "How do you manage taking your medication?",
                  "Umfasst Vorbereiten und Einnehmen sowie nötige Erinnerungen und Aufsicht. Keine Medikamentenänderung empfehlen. Falls keine Medikamente nötig sind, gilt das als selbstständig mit diesem Grund.",
                  "Covers organising and taking medication, plus necessary reminders and supervision. Do not recommend medication changes. If no medication is needed, record independent with that as the reason.",
                  ["organise_medication", "take_medication"]),
        _question("toilet", "Toilette und Inkontinenz", "Toilet and incontinence",
                  "Wie klappt der Toilettengang bei Ihnen?",
                  "How do you manage using the toilet?",
                  "Umfasst den Toilettengang (Hinsetzen, Aufstehen, Kleidung, Reinigung) und die Versorgung bei Inkontinenz; beide Teile zählen getrennt. Ohne Inkontinenz gilt dieser Teil als selbstständig. Sachlich und respektvoll bleiben.",
                  "Covers using the toilet (sitting down, getting up, clothing, cleaning) and incontinence care; both parts count separately. Without incontinence that part is independent. Stay factual and respectful.",
                  ["use_toilet", "incontinence_care"]),
    ]),
    Section(id="everyday_support", title={"de": "Unterstützung im Alltag", "en": "Everyday support"}, questions=[
        _question("meal_prep", "Mahlzeiten zubereiten und essen", "Preparing and eating meals",
                  "Wie klappt es, sich eine einfache Mahlzeit zuzubereiten und zu essen?",
                  "How do you manage preparing and eating a simple meal?",
                  "Umfasst die Arbeitsschritte, den sicheren Umgang mit Küchengeräten und das Essen selbst (Schneiden, Anreichen, Erinnern); Zubereiten und Essen zählen getrennt. Notwendige Hilfe von der üblichen Aufgabenverteilung unterscheiden. Teilhilfe nicht als vollständige Übernahme einstufen.",
                  "Covers the preparation steps, safe use of kitchen equipment and eating itself (cutting, feeding, reminders); preparing and eating count separately. Distinguish necessary help from usual task sharing. Do not describe partial help as complete dependence.",
                  ["prepare_meal", "use_kitchen_safely", "eat_meal"]),
        _question("moving_inside", "Bewegung in der Wohnung", "Moving around the home",
                  "Wie bewegen Sie sich in Ihrer Wohnung?",
                  "How do you get around at home?",
                  "Umfasst Aufstehen, Umsetzen, Gehen, Hilfsmittel und nötige Begleitung. Keine Gehversuche verlangen.",
                  "Covers getting up, transfers, walking, aids and necessary assistance. Do not ask anyone to attempt walking.",
                  ["get_up_or_transfer", "move_around_home"]),
        _question("shopping", "Haushalt und Besorgungen", "Household and errands",
                  "Wie kommen Sie im Haushalt zurecht, zum Beispiel beim Einkaufen, Putzen oder bei der Wäsche?",
                  "How do you manage the household, for example shopping, cleaning or laundry?",
                  "Umfasst fünf Bereiche, die einzeln zählen: Besorgungen (Lebensmittel, Medikamente), Wohnung reinigen, Wäsche, Heizen und Begleitung außer Haus (z. B. Arzt). Jeden genannten Bereich als Teilschritt erfassen. Dass Angehörige etwas übernehmen, beweist allein keinen behinderungsbedingten Bedarf.",
                  "Covers five areas that count separately: errands (food, medication), cleaning the home, laundry, heating and going out with someone (e.g. the doctor). Record each area mentioned as a subtask. A relative doing something alone does not establish a disability-related need.",
                  ["obtain_necessities", "clean_home", "laundry", "heating", "go_outside"]),
        _question("supervision", "Aufsicht und Orientierung", "Supervision and orientation",
                  "Können Sie sicher allein in der Wohnung bleiben, oder sollte jemand in der Nähe sein?",
                  "Can you safely stay alone at home, or should someone be nearby?",
                  "Umfasst nötige Aufsicht oder Anleitung (Orientierung, Weglaufen, Gefahren wie Herd oder Stürze) und ob ein Arzt eine Demenz oder schwere psychische Beeinträchtigung festgestellt hat (ja/nein). Nie eine Diagnose vermuten oder stellen; ohne ärztliche Feststellung nein oder unbekannt.",
                  "Covers necessary supervision or guidance (orientation, wandering, dangers such as the stove or falls) and whether a doctor has diagnosed dementia or a severe psychological impairment (yes/no). Never guess or make a diagnosis; without a medical finding, no or unknown.",
                  ["stay_safe_alone"]),
    ]),
]
# The same questions about someone the user cares for. {who}: "your mother";
# {nom}/{dat}: "Ihre Mutter"/"Ihrer Mutter".
THIRD_PERSON_PROMPTS = {
    "dressing": ("Wie kommt {nom} morgens mit dem Anziehen zurecht?", "How does {who} get on with getting dressed in the morning?"),
    "body_care": ("Wie kommt {nom} beim Waschen und bei der Körperpflege zurecht?", "How does {who} manage washing and personal hygiene?"),
    "medication": ("Wie kommt {nom} mit den Medikamenten zurecht?", "How does {who} manage taking medication?"),
    "toilet": ("Wie klappt der Toilettengang bei {dat}?", "How does {who} manage using the toilet?"),
    "meal_prep": ("Wie klappt es bei {dat}, eine einfache Mahlzeit zuzubereiten und zu essen?",
                  "How does {who} manage preparing and eating a simple meal?"),
    "moving_inside": ("Wie bewegt sich {nom} in der Wohnung?", "How does {who} get around at home?"),
    "shopping": ("Wie kommt {nom} im Haushalt zurecht, zum Beispiel beim Einkaufen, Putzen oder bei der Wäsche?",
                 "How does {who} manage the household, for example shopping, cleaning or laundry?"),
    "supervision": ("Kann {nom} sicher allein in der Wohnung bleiben, oder sollte jemand in der Nähe sein?",
                    "Can {who} safely stay alone at home, or should someone be nearby?"),
}


def phrase(template_de: str, template_en: str, subject: Subject | None, lang: str) -> str:
    """Fill {who}/{nom}/{dat}/{acc} for the person the interview is about."""
    if lang == "de":
        return template_de.format(nom=describe(subject, "de", "nom"), dat=describe(subject, "de", "dat"),
                                  acc=describe(subject, "de", "acc"))
    return template_en.format(who=describe(subject, "en"))


def prompt_for(question_id: str, subject: Subject | None, lang: str) -> str:
    question = QUESTIONS[question_id]
    if is_self(subject):
        return question.prompt.model_dump()[lang]
    return phrase(*THIRD_PERSON_PROMPTS[question_id], subject, lang)


def _personalized(subject: Subject | None) -> list[Section]:
    sections = [value.model_copy(deep=True) for value in SECTIONS]
    if not is_self(subject):
        for section in sections:
            for question in section.questions:
                question.prompt = Localized(de=prompt_for(question.id, subject, "de"), en=prompt_for(question.id, subject, "en"))
    return sections


QUESTIONS = {question.id: question for section in SECTIONS for question in section.questions}


class AssessmentError(Exception):
    """`reason` is a stable, non-sensitive code the browser maps to a localized message.

    Codes: not_understood, no_speech, too_long, unsupported_audio, speech_busy,
    speech_unavailable, assistant_failed, ai_limit, ai_unavailable, busy.
    """
    def __init__(self, status_code: int, detail: str, reason: str | None = None):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.reason = reason


@dataclass
class _Session:
    id: str
    token_hash: str
    lang: Language
    expires_at: float
    revision: int = 0
    phase: str = "awaiting_ready"
    section_index: int = 0
    question_index: int = 0
    # None is the ordinary interview. A list contains the remaining selected
    # questions (including the active one) during a section correction pass.
    repeat_question_indices: list[int] | None = None
    answers: dict[str, Answer] = field(default_factory=dict)
    commands: OrderedDict[str, str] = field(default_factory=OrderedDict)
    # Who the answers are about; chosen before the interview starts.
    subject: Subject | None = None
    subject_check: bool = False
    clarification_prompt: Localized | None = None


def _validated_facts(value: Facts | dict) -> Facts:
    try:
        facts = value if isinstance(value, Facts) else Facts.model_validate(value)
    except ValidationError:
        raise AssessmentError(422, "Invalid structured facts") from None
    data = facts.model_dump(exclude_unset=True)
    for key, value in data.items():
        if isinstance(value, str) and key not in {"ability", "frequency", "source"}:
            data[key] = redact(value)
    return Facts.model_validate(data)


def _merge(previous: Facts | None, proposed: Facts) -> Facts:
    data = previous.model_dump(exclude_unset=True) if previous else {}
    update = proposed.model_dump(exclude_unset=True)
    if isinstance(update.get("tasks"), dict):
        update["tasks"] = {**(data.get("tasks") or {}), **update["tasks"]}
    return Facts.model_validate({**data, **update})


_HELP_FLAGS = ("physical_help", "guidance", "supervision")


def _implied(facts: Facts) -> Facts:
    """Fill in what an answer already states, so the interview never asks it again.

    "No help is needed" means independent, with no kind of help and no frequency.
    Nothing is inferred from silence: a flag stays unknown unless the answer
    rules it out.
    """
    data = facts.model_dump(exclude_unset=True)
    flags = [data.get(key) for key in _HELP_FLAGS]
    if data.get("ability") is None and not any(flag is True for flag in flags) and (
            all(flag is False for flag in flags) or data.get("frequency") == "not_applicable"):
        data["ability"] = "independent"
    if data.get("ability") == "independent":
        for key in _HELP_FLAGS:
            if data.get(key) is None:
                data[key] = False
        if data.get("frequency") is None:
            data["frequency"] = "not_applicable"
    return Facts.model_validate(data)


def missing_fields(question_id: str, facts: Facts) -> list[str]:
    """Only what the assessor needs, in the order the interview should ask it.

    Subtasks, aids and notes are optional detail. `help_type` means at least one
    kind of help (physical, guidance, supervision) has been named.
    """
    question = QUESTIONS[question_id]
    invalid_tasks = set(facts.tasks or {}) - set(question.subtasks)
    if invalid_tasks:
        raise AssessmentError(422, "Unknown subtask identifier for this question")
    if facts.ability == "unknown":
        return [key for key in ("unknown_reason", "source") if not getattr(facts, key)]
    missing = [] if facts.ability else ["ability"]
    if facts.ability == "independent":
        if any(getattr(facts, key) is True for key in _HELP_FLAGS):
            raise AssessmentError(422, "Independent ability conflicts with necessary assistance; clarify the answer")
        if facts.frequency not in (None, "not_applicable"):
            raise AssessmentError(422, "Independent ability requires not_applicable frequency")
        if any(value != "independent" for value in (facts.tasks or {}).values()):
            raise AssessmentError(422, "Independent ability conflicts with reported subtask limitations")
    elif facts.ability in {"partial", "dependent"}:
        flags = [getattr(facts, key) for key in _HELP_FLAGS]
        if all(flag is False for flag in flags):
            raise AssessmentError(422, "Assistance is reported but no type of assistance is identified")
        if facts.frequency == "not_applicable":
            raise AssessmentError(422, "Reported assistance requires a frequency or explicit unknown")
        if not any(flag is True for flag in flags):
            missing.append("help_type")
        if facts.frequency is None:
            missing.append("frequency")
        if not facts.reason:
            missing.append("reason")
    if question_id == "supervision" and facts.diagnosed_dementia is None:
        missing.append("diagnosed_dementia")
    missing.extend(key for key in ("source", "source_quote") if not getattr(facts, key))
    return missing


def _answer(question_id: str, facts: Facts) -> Answer:
    facts = _implied(facts)
    missing = missing_fields(question_id, facts)
    status = "partial" if missing else "unknown" if facts.ability == "unknown" else "pending_review"
    return Answer(question_id=question_id, facts=facts, status=status)


_HELP_ABILITIES = ("partial", "dependent")
_SCOPE_NOTE = {"de": "Genauer Umfang der Hilfe nach Rückfrage unklar – bei der Begutachtung klären.",
               "en": "Exact scope of help unclear after one follow-up – clarify at the visit."}


def _established_help(question_id: str, previous: Facts | None, combined: Facts, lang: str) -> Answer | None:
    """Keep help that an earlier answer stated when the follow-up stays unclear.

    Only when the help and how often were both stated (e.g. "my son helps with buttons"
    + "every day"). Ability becomes the stated one, otherwise partial. Someone else
    doing household tasks counts as weekly physical help; a stated need for supervision
    (can't be left alone) is daily by nature. Nothing else is
    invented: without a stated kind of help or frequency the activity stays unknown.
    """
    sources = [facts for facts in (combined, previous) if facts is not None]
    ability = next((f.ability for f in sources if f.ability in _HELP_ABILITIES), None)
    flags = {key: next((getattr(f, key) for f in sources if getattr(f, key) is True), None) for key in _HELP_FLAGS}
    if ability is None and not any(flags.values()):
        return None
    data = combined.model_dump(exclude_unset=True)
    data.pop("unknown_reason", None)
    data["ability"] = ability or "partial"
    for key, value in flags.items():
        if value:
            data[key] = True
    household = question_id == "shopping"
    if not any(data.get(key) is True for key in _HELP_FLAGS):
        if question_id == "supervision":
            data["supervision"] = True
        elif household:
            data["physical_help"] = True  # someone else does (part of) the household tasks
        else:
            return None  # the kind of help was never stated: not invented here
    for key in _HELP_FLAGS:
        if data.get(key) is None and previous is not None and getattr(previous, key) is False:
            data[key] = False
    if data.get("frequency") in (None, "not_applicable"):
        data["frequency"] = next((f.frequency for f in sources if f.frequency not in (None, "not_applicable", "unknown")),
                                 "weekly" if household else "daily" if question_id == "supervision" else None)
    if data["frequency"] in (None, "unknown"):
        return None  # how often was never stated: stays unknown, as before
    note = _SCOPE_NOTE["de" if lang == "de" else "en"]
    base = next((f.reason for f in sources if f.reason), None) or next((f.source_quote for f in sources if f.source_quote), None)
    data["reason"] = f"{base} ({note})" if base else note
    if previous is not None:
        if data.get("source") in (None, "unknown") and previous.source:
            data["source"] = previous.source
        for key in ("source_quote", "diagnosed_dementia"):
            if data.get(key) is None and getattr(previous, key) is not None:
                data[key] = getattr(previous, key)
    try:
        answer = _answer(question_id, Facts.model_validate(data))
    except AssessmentError:
        return None
    return answer if answer.status == "pending_review" else None


class AssessmentStore:
    def __init__(self, ttl_seconds: float = 1800, max_sessions: int = 128,
                 clock: Callable[[], float] = time.monotonic):
        if not math.isfinite(ttl_seconds) or ttl_seconds <= 0 or max_sessions < 1:
            raise ValueError("Session lifetime and capacity must be positive")
        self.ttl_seconds = ttl_seconds
        self.max_sessions = max_sessions
        self._clock = clock
        self._lock = RLock()
        self._sessions: dict[str, _Session] = {}

    def cleanup(self) -> int:
        with self._lock:
            now = self._clock()
            expired = [key for key, value in self._sessions.items() if value.expires_at <= now]
            for key in expired:
                del self._sessions[key]
            return len(expired)

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()

    def create(self, lang: Language = "de") -> StartResponse:
        if lang not in {"de", "en"}:
            raise AssessmentError(422, "Unsupported language")
        with self._lock:
            self.cleanup()
            if len(self._sessions) >= self.max_sessions:
                raise AssessmentError(503, "All temporary interview slots are in use; please try again later")
            token = secrets.token_urlsafe(32)
            session = _Session(id=secrets.token_urlsafe(18), token_hash=sha256(token.encode()).hexdigest(),
                               lang=lang, expires_at=self._clock() + self.ttl_seconds)
            self._sessions[session.id] = session
            return StartResponse(access_token=token, session=self._snapshot(session))

    def _access(self, session_id: str, token: str) -> _Session:
        session = self._sessions.get(session_id)
        if session is None or not isinstance(token, str) or not hmac.compare_digest(
                session.token_hash, sha256(token.encode()).hexdigest()):
            raise AssessmentError(404, "Session not found or no longer available")
        if session.expires_at <= self._clock():
            del self._sessions[session_id]
            raise AssessmentError(410, "Session expired; start a new interview")
        return session

    def _snapshot(self, session: _Session) -> SessionSnapshot:
        section = SECTIONS[session.section_index] if session.phase != "completed" else None
        question = section.questions[session.question_index] if section and session.phase == "interview" else None
        current_answer = session.answers.get(question.id) if question else None
        missing = missing_fields(question.id, current_answer.facts if current_answer else Facts()) if question else []
        return SessionSnapshot(id=session.id, lang=session.lang, revision=session.revision, phase=session.phase,
                               section_id=section.id if section else None, question_id=question.id if question else None,
                               sections=_personalized(session.subject),
                               answers={key: value.model_copy(deep=True) for key, value in session.answers.items()},
                               missing_fields=missing,
                               expires_in_seconds=max(0, math.ceil(session.expires_at - self._clock())),
                               subject=session.subject.model_copy() if session.subject else None,
                               subject_check=session.subject_check,
                               interview_state=("subject" if session.phase == "awaiting_ready" else
                                   "clarification" if question and session.clarification_prompt else
                                   "question" if question else session.phase),
                               clarification_used=bool(question and session.clarification_prompt),
                               active_prompt=(session.clarification_prompt.model_copy() if question and session.clarification_prompt else
                                   Localized(de=prompt_for(question.id, session.subject, "de"),
                                             en=prompt_for(question.id, session.subject, "en")) if question else None))

    def get(self, session_id: str, token: str) -> SessionSnapshot:
        with self._lock:
            return self._snapshot(self._access(session_id, token))

    def touch(self, session_id: str, token: str, *, expected_revision: int | None = None) -> SessionSnapshot:
        """Record successful user interaction without changing assessed facts.

        Internal conversational handlers use this after a verified reply. Polling
        and retries use get(), so they cannot keep an abandoned session alive.
        """
        with self._lock:
            session = self._access(session_id, token)
            if expected_revision is not None and session.revision != expected_revision:
                raise AssessmentError(409, "The interview changed while the assistant was replying. Please review the current question.")
            session.expires_at = self._clock() + self.ttl_seconds
            return self._snapshot(session)

    def delete(self, session_id: str, token: str) -> None:
        with self._lock:
            self._access(session_id, token)
            del self._sessions[session_id]

    def _mutate(self, session_id, token, revision, command_id, operation, payload, action):
        if type(revision) is not int or revision < 0 or not isinstance(command_id, str) or not 1 <= len(command_id.strip()) <= 100:
            raise AssessmentError(422, "A valid revision and command identifier are required")
        fingerprint = sha256(json.dumps({"operation": operation, "revision": revision, "payload": payload},
                                        sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        with self._lock:
            session = self._access(session_id, token)
            if command_id in session.commands:
                if session.commands[command_id] != fingerprint:
                    raise AssessmentError(409, "Command identifier has already been used with different data")
                return self._snapshot(session)
            if revision != session.revision:
                raise AssessmentError(409, "Stale session revision; refresh the session before retrying")
            action(session)
            session.revision += 1
            session.expires_at = self._clock() + self.ttl_seconds
            session.commands[command_id] = fingerprint
            if len(session.commands) > 256:
                session.commands.popitem(last=False)
            return self._snapshot(session)

    def ready(self, session_id: str, token: str, revision: int, command_id: str) -> SessionSnapshot:
        def action(session):
            if session.phase != "awaiting_ready":
                raise AssessmentError(409, "The interview has already started")
            session.phase = "interview"
            # The explicit start button (structured form, API) defaults to the user themselves.
            session.subject = session.subject or Subject(kind="self")
        return self._mutate(session_id, token, revision, command_id, "ready", {}, action)

    def choose_subject(self, session_id: str, token: str, revision: int, command_id: str,
                       subject: Subject, start: bool) -> SessionSnapshot:
        """Record who the interview is about; `start` begins the first question."""
        def action(session):
            if session.phase != "awaiting_ready":
                raise AssessmentError(409, "The interview has already started")
            session.subject = subject
            if start:
                session.phase = "interview"
        return self._mutate(session_id, token, revision, command_id, "subject",
                            {"subject": subject.model_dump(), "start": start}, action)

    def check_subject(self, session_id: str, token: str, revision: int, command_id: str) -> SessionSnapshot:
        """Pause on the current question until the user says who the answers are about."""
        def action(session):
            if session.phase != "interview":
                raise AssessmentError(409, "Who the answers are about can only be checked during the interview")
            session.subject_check = True
        return self._mutate(session_id, token, revision, command_id, "check_subject", {}, action)

    def resolve_subject(self, session_id: str, token: str, revision: int, command_id: str,
                        subject: Subject, restart: bool) -> SessionSnapshot:
        """Continue with the same person, or start again from the first question for another one."""
        def action(session):
            if session.phase != "interview" or not session.subject_check:
                raise AssessmentError(409, "There is nothing to clarify")
            session.subject_check = False
            session.subject = subject
            if restart:
                session.answers = {}
                session.section_index = session.question_index = 0
                session.repeat_question_indices = None
                session.clarification_prompt = None
        return self._mutate(session_id, token, revision, command_id, "resolve_subject",
                            {"subject": subject.model_dump(), "restart": restart}, action)

    def set_language(self, session_id: str, token: str, revision: int, command_id: str,
                     lang: Language) -> SessionSnapshot:
        if lang not in {"de", "en"}:
            raise AssessmentError(422, "Unsupported language")
        def action(session):
            session.lang = lang
        return self._mutate(session_id, token, revision, command_id, "language", {"lang": lang}, action)

    def _check_question(self, session: _Session, question_id: str):
        if session.phase != "interview":
            raise AssessmentError(409, "Answers are only accepted during the interview; use the section review controls")
        current = SECTIONS[session.section_index].questions[session.question_index]
        if current.id != question_id:
            raise AssessmentError(409, "This is not the active question")

    def _advance(self, session: _Session, answer: Answer):
        session.answers[answer.question_id] = answer
        if answer.status == "partial":
            return
        session.clarification_prompt = None
        session.subject_check = False
        if session.repeat_question_indices is not None:
            session.repeat_question_indices.pop(0)
            if session.repeat_question_indices:
                session.question_index = session.repeat_question_indices[0]
            else:
                session.repeat_question_indices = None
                session.phase = "section_review"
            return
        section = SECTIONS[session.section_index]
        if session.question_index == len(section.questions) - 1:
            session.phase = "section_review"
        else:
            session.question_index += 1

    def answer(self, session_id: str, token: str, revision: int, command_id: str,
               question_id: str, facts: Facts | dict, *, force_partial: bool = False) -> SessionSnapshot:
        proposed = _validated_facts(facts)
        def action(session):
            self._check_question(session, question_id)
            previous = session.answers.get(question_id)
            combined = _merge(previous.facts if previous else None, proposed)
            answer = _answer(question_id, combined)
            if force_partial:
                answer.status = "partial"
            self._advance(session, answer)
        return self._mutate(session_id, token, revision, command_id, "answer",
                            {"question_id": question_id, "facts": proposed.model_dump(exclude_unset=True),
                             "force_partial": force_partial}, action)

    def unknown(self, session_id: str, token: str, revision: int, command_id: str,
                question_id: str, reason: str, source: Source) -> SessionSnapshot:
        facts = _validated_facts({"ability": "unknown", "unknown_reason": reason, "source": source})
        if not facts.unknown_reason or facts.source is None:
            raise AssessmentError(422, "An unknown answer requires a reason and source")
        def action(session):
            self._check_question(session, question_id)
            previous = session.answers.get(question_id)
            combined = _merge(previous.facts if previous else None, facts)
            self._advance(session, _answer(question_id, combined))
        return self._mutate(session_id, token, revision, command_id, "unknown",
                            {"question_id": question_id, "facts": facts.model_dump(exclude_unset=True)}, action)

    def interview_turn(self, session_id: str, token: str, revision: int, command_id: str,
                       question_id: str, facts: Facts, clarification: Localized, *,
                       force_unclear: bool = False, explicit_unknown: bool = False,
                       check_subject: bool = False) -> SessionSnapshot:
        """Atomic FSM: clear -> next; unclear -> clarify once -> unknown + next.

        The LLM's action/reply never controls progression. Unspecified facts stay
        unspecified; missing observations are not fabricated to finish a question.
        """
        proposed = _validated_facts(facts.model_dump(exclude_none=True))
        def action(session):
            self._check_question(session, question_id)
            previous = session.answers.get(question_id)
            try:
                combined = _merge(previous.facts if previous else None, proposed)
                candidate = _answer(question_id, combined)
            except AssessmentError as error:
                if error.status_code != 422:
                    raise
                # Retain previously supported observations; rejected proposals
                # cannot silently overwrite them or buy another clarification.
                combined = previous.facts.model_copy(deep=True) if previous else Facts()
                for key in ("source", "source_quote"):
                    value = getattr(proposed, key)
                    if value:
                        combined = combined.model_copy(update={key: value})
                candidate = Answer(question_id=question_id, facts=combined, status="partial")
            if force_unclear:
                # Identity/helper ambiguity makes the proposed abilities unsafe
                # to stage, even if the model calls them complete/independent.
                combined = previous.facts.model_copy(deep=True) if previous else Facts()
                combined = combined.model_copy(update={key: getattr(proposed, key)
                    for key in ("source", "source_quote") if getattr(proposed, key)})
                candidate = Answer(question_id=question_id, facts=combined, status="partial")
            if not force_unclear and not explicit_unknown and candidate.status != "partial":
                self._advance(session, candidate)
                return
            if explicit_unknown or session.clarification_prompt is not None:
                # Help already stated ("I do her shopping", "she gets confused"): an unclear
                # follow-up about its scope keeps the help, it doesn't erase the activity.
                kept = None if force_unclear else _established_help(question_id, previous.facts if previous else None, combined, session.lang)
                if kept is not None:
                    self._advance(session, kept)
                    return
                reason = combined.unknown_reason if explicit_unknown else None
                if not reason:
                    if explicit_unknown:
                        reason = ("Die befragte Person konnte dazu keine Angabe machen." if session.lang == "de" else
                                  "The respondent could not provide this information.")
                    else:
                        reason = ("Die Antwort blieb nach einer Rückfrage unklar. Bitte beim Begutachtungstermin klären."
                                  if session.lang == "de" else
                                  "The answer remained unclear after one clarification. Please clarify at the assessment visit.")
                unknown = combined.model_copy(update={"ability": "unknown", "unknown_reason": reason,
                                                       "source": combined.source or "unknown"})
                self._advance(session, _answer(question_id, unknown))
                return
            # Exactly one pending clarification is stored in the authoritative
            # session, rather than a conversation cache that can be evicted.
            if candidate.facts.model_dump(exclude_none=True):
                session.answers[question_id] = candidate.model_copy(update={"status": "partial"})
            session.clarification_prompt = clarification.model_copy(deep=True)
            session.subject_check = check_subject
        return self._mutate(session_id, token, revision, command_id, "interview-turn",
            {"question_id": question_id, "facts": proposed.model_dump(exclude_unset=True),
             "clarification": clarification.model_dump(), "force_unclear": force_unclear,
             "explicit_unknown": explicit_unknown, "check_subject": check_subject}, action)

    def confirm_section(self, session_id: str, token: str, revision: int, command_id: str,
                        section_id: str, corrections: dict[str, Facts] | None = None) -> SessionSnapshot:
        proposals = {key: _validated_facts(value) for key, value in (corrections or {}).items()}
        def action(session):
            if session.phase != "section_review" or SECTIONS[session.section_index].id != section_id:
                raise AssessmentError(409, "This section is not awaiting review")
            section = SECTIONS[session.section_index]
            allowed = {question.id for question in section.questions}
            if set(proposals) - allowed:
                raise AssessmentError(422, "Corrections must belong to the section under review")
            reviewed = {}
            for question in section.questions:
                previous = session.answers.get(question.id)
                if previous is None:
                    raise AssessmentError(409, "Every question must be addressed before section confirmation")
                facts = _merge(previous.facts, proposals.get(question.id, Facts()))
                answer = _answer(question.id, facts)
                if answer.status == "partial":
                    raise AssessmentError(422, "Review corrections are incomplete; include all required facts or an explicit unknown")
                answer.confirmed = True
                if answer.status != "unknown":
                    answer.status = "confirmed"
                reviewed[question.id] = answer
            session.answers.update(reviewed)
            if session.section_index == len(SECTIONS) - 1:
                session.phase = "completed"
            else:
                session.section_index += 1
                session.question_index = 0
                session.phase = "interview"
        return self._mutate(session_id, token, revision, command_id, "confirm-section",
                            {"section_id": section_id, "corrections": {
                                key: value.model_dump(exclude_unset=True) for key, value in proposals.items()}}, action)


    def repeat_section(self, session_id: str, token: str, revision: int, command_id: str,
                       section_id: str, question_ids: list[str]) -> SessionSnapshot:
        if (not isinstance(question_ids, list) or not 1 <= len(question_ids) <= 6
                or any(not isinstance(identifier, str) or not 1 <= len(identifier) <= 64
                       for identifier in question_ids)
                or len(set(question_ids)) != len(question_ids)):
            raise AssessmentError(422, "Select one or more distinct questions to repeat")
        requested = set(question_ids)

        def action(session):
            if session.phase != "section_review" or SECTIONS[session.section_index].id != section_id:
                raise AssessmentError(409, "This section is not awaiting review")
            section = SECTIONS[session.section_index]
            allowed = {question.id for question in section.questions}
            if requested - allowed:
                raise AssessmentError(422, "Repeated questions must belong to the section under review")
            indices = [index for index, question in enumerate(section.questions) if question.id in requested]
            # Removing the old facts prevents their accidental merger with the
            # replacement answer or their use in subsequent AI context/PDFs.
            for identifier in requested:
                session.answers.pop(identifier, None)
            session.repeat_question_indices = indices
            session.question_index = indices[0]
            session.phase = "interview"
            session.clarification_prompt = None
            session.subject_check = False

        return self._mutate(session_id, token, revision, command_id, "repeat-section",
                            {"section_id": section_id, "question_ids": sorted(requested)}, action)


store = AssessmentStore(ttl_seconds=settings.assessment_ttl_seconds,
                        max_sessions=settings.assessment_max_sessions)
