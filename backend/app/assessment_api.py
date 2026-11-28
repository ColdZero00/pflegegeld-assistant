"""Bearer-scoped browser commands for the authoritative interview lifecycle."""
from typing import Annotated, Callable

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import assessment, debug_log
from .assessment_models import (AnswerRequest, AssessmentConfig, Command, ConfirmSectionRequest, LanguageRequest,
                                RepeatSectionRequest, SessionSnapshot, StartRequest, StartResponse, UnknownRequest)
from .assessment_report import build_assessment_pdf
from .config import settings
from .privacy_guard import filter_configured
from .transcription import audio_turns, speech_configured
from .synthesis import tts_configured

router = APIRouter(prefix="/api/assessment", tags=["assessment"])
bearer = HTTPBearer(auto_error=False)
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


def _token(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(401, "A session bearer token is required", headers={**NO_STORE, "WWW-Authenticate": "Bearer"})
    return credentials.credentials


Token = Annotated[str, Depends(_token)]


def error_headers(error: assessment.AssessmentError) -> dict[str, str]:
    """Expose only the stable reason code, never provider output or user text."""
    reason = getattr(error, "reason", None)
    return {**NO_STORE, "X-Error-Reason": reason} if reason else dict(NO_STORE)


def _call(response: Response, action: Callable):
    response.headers.update(NO_STORE)
    try:
        result = action()
        debug_log.mark("response_ready")
        return result
    except assessment.AssessmentError as error:
        raise HTTPException(error.status_code, error.detail, headers=error_headers(error)) from None


@router.get("/config", response_model=AssessmentConfig)
def configuration(response: Response):
    response.headers.update(NO_STORE)
    configured = filter_configured()
    from . import chat_providers
    def ready_for(component: str) -> bool:
        # The local filter is only a prerequisite when that provider is external.
        return configured if settings.is_external(component) else True
    return AssessmentConfig(sections=assessment.SECTIONS,
                            realtime_available=False, privacy_filter_configured=configured,
                            speech_available=speech_configured(),
                            tts_available=tts_configured() and ready_for("tts"),
                            assistant_available=chat_providers.configured() and ready_for("chat"),
                            profile=settings.ai_profile, chat_provider=settings.chat,
                            stt_provider=settings.stt, tts_provider=settings.tts)


@router.post("/start", response_model=StartResponse, status_code=201)
def start(req: StartRequest, response: Response):
    result = _call(response, lambda: assessment.store.create(req.lang))
    from . import session_log
    session_log.write(result.session.id, "start", lang=req.lang, **session_log.model_info())
    return result


@router.get("/{session_id}", response_model=SessionSnapshot)
def snapshot(session_id: str, token: Token, response: Response):
    return _call(response, lambda: assessment.store.get(session_id, token))


@router.post("/{session_id}/ready", response_model=SessionSnapshot)
def ready(session_id: str, req: Command, token: Token, response: Response):
    return _call(response, lambda: assessment.store.ready(session_id, token, req.revision, req.command_id))


@router.post("/{session_id}/answer", response_model=SessionSnapshot)
def answer(session_id: str, req: AnswerRequest, token: Token, response: Response):
    return _call(response, lambda: assessment.store.answer(
        session_id, token, req.revision, req.command_id, req.question_id, req.facts))


@router.post("/{session_id}/language", response_model=SessionSnapshot)
def language(session_id: str, req: LanguageRequest, token: Token, response: Response):
    return _call(response, lambda: assessment.store.set_language(
        session_id, token, req.revision, req.command_id, req.lang))


@router.post("/{session_id}/unknown", response_model=SessionSnapshot)
def unknown(session_id: str, req: UnknownRequest, token: Token, response: Response):
    return _call(response, lambda: assessment.store.unknown(
        session_id, token, req.revision, req.command_id, req.question_id, req.reason, req.source))


@router.post("/{session_id}/confirm-section", response_model=SessionSnapshot)
def confirm_section(session_id: str, req: ConfirmSectionRequest, token: Token, response: Response):
    return _call(response, lambda: assessment.store.confirm_section(
        session_id, token, req.revision, req.command_id, req.section_id, req.corrections))


@router.post("/{session_id}/repeat-section", response_model=SessionSnapshot)
def repeat_section(session_id: str, req: RepeatSectionRequest, token: Token, response: Response):
    return _call(response, lambda: assessment.store.repeat_section(
        session_id, token, req.revision, req.command_id, req.section_id, req.question_ids))


@router.get("/{session_id}/estimate")
def estimate(session_id: str, token: Token, response: Response):
    """Live estimate from confirmed answers only (deterministic rules, no AI)."""
    from .assessment_rules import estimate as run_estimate
    response.headers.update(NO_STORE)
    return _call(response, lambda: run_estimate(assessment.store.get(session_id, token)))


@router.get("/{session_id}/report")
def report(session_id: str, token: Token, response: Response):
    with debug_log.step("report_build"):
        pdf = _call(response, lambda: build_assessment_pdf(assessment.store.get(session_id, token)))
    return Response(content=pdf, media_type="application/pdf", headers={
        **NO_STORE, "Content-Disposition": 'attachment; filename="pflegebedarfsbericht.pdf"'})


@router.delete("/{session_id}", status_code=204)
def finish(session_id: str, token: Token, response: Response):
    _call(response, lambda: assessment.store.delete(session_id, token))
    from .conversation import conversation
    conversation.delete(session_id)
    audio_turns.delete(session_id)
    from . import speech_cache
    speech_cache.delete_session(session_id)
    from . import session_log
    session_log.write(session_id, "end")
    session_log.forget(session_id)
    return Response(status_code=204, headers=NO_STORE)
