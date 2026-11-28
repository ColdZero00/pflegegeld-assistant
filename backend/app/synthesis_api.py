"""Authenticated assistant speech; local privacy filtering precedes synthesis."""
import asyncio
from contextlib import suppress
from threading import BoundedSemaphore

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from . import assessment, debug_log, speech_cache
from .assessment_api import NO_STORE, Token, error_headers
from .config import settings
from .privacy_guard import PrivacyBlocked, mask_local, sanitize_for_external
from .synthesis import SpeechRequest, SpeechResponse, SynthesisUnavailable, synthesize_filtered, tts_configured

router = APIRouter(prefix="/api/assessment", tags=["speech"])
_synthesis_slots = BoundedSemaphore(2)


def _filter(text: str) -> str:
    # Looked up at call time so tests can patch sanitize_for_external.
    return sanitize_for_external(text) if settings.is_external("tts") else mask_local(text)


def _scope(text: str, lang: str, session_id: str) -> str:
    """Fixed server prompts are shared between sessions; anything else stays with its session."""
    from .conversation import is_fixed_prompt
    return "global" if is_fixed_prompt(text, lang) else f"session:{session_id}"


async def _synthesize(text: str, lang: str):
    # Looked up at call time so tests can patch synthesize_filtered.
    return await synthesize_filtered(text, lang)


def prefetch_reply(text: str, lang: str, session_id: str):
    """Start synthesizing a reply the moment the server knows it (safe from any thread)."""
    if tts_configured():
        speech_cache.prefetch(text, lang, _scope(text, lang, session_id), _synthesize, _filter, SpeechResponse)


def prewarm(texts: list[tuple[str, str]]):
    """Synthesize fixed prompts in the background while the user is talking."""
    if tts_configured():
        speech_cache.prewarm(texts, _synthesize, _filter, SpeechResponse)


def _current(session_id: str, token: str, revision: int):
    snapshot = assessment.store.get(session_id, token)
    if snapshot.revision != revision:
        raise assessment.AssessmentError(409, "The interview changed. Please use the current assistant message.")
    return snapshot


@router.post("/{session_id}/speech", response_model=SpeechResponse)
async def speech(session_id: str, req: SpeechRequest, request: Request, token: Token, response: Response):
    response.headers.update(NO_STORE)
    slot, generation = False, None
    try:
        snapshot = _current(session_id, token, req.revision)
        if await request.is_disconnected():
            raise assessment.AssessmentError(499, "The speech request was cancelled.")
        # Prepared earlier (fixed question) or already being prepared since the reply was known.
        scope = _scope(req.text, snapshot.lang, session_id)
        prepared = speech_cache.find(req.text, snapshot.lang, scope, SpeechResponse)
        if prepared is not None:
            with debug_log.step("speech_prepared"):
                while isinstance(prepared, asyncio.Future) and not prepared.done():
                    await asyncio.wait({prepared}, timeout=0.25)
                    if await request.is_disconnected():
                        # Shared work keeps running; it may serve a retry.
                        raise assessment.AssessmentError(499, "The speech request was cancelled.")
                    _current(session_id, token, req.revision)
                result = prepared.result() if isinstance(prepared, asyncio.Future) else prepared
            _current(session_id, token, req.revision)
            debug_log.mark("response_ready")
            return result
        slot = _synthesis_slots.acquire(blocking=False)
        if not slot:
            raise SynthesisUnavailable("Speech playback is busy. Please read the displayed text.", 429)
        # Assistant replies can repeat a person's words. Filter every utterance,
        # including greetings and error messages, before constructing a socket.
        with debug_log.step("tts_privacy_input"):
            safe = await run_in_threadpool(_filter, req.text)
        _current(session_id, token, req.revision)
        if await request.is_disconnected():
            raise assessment.AssessmentError(499, "The speech request was cancelled.")
        with debug_log.step("elevenlabs" if settings.tts == "elevenlabs" else f"tts_{settings.tts}"):
            generation = asyncio.create_task(synthesize_filtered(safe, snapshot.lang))
            while True:
                done, _ = await asyncio.wait({generation}, timeout=0.25)
                if await request.is_disconnected():
                    raise assessment.AssessmentError(499, "The speech request was cancelled.")
                _current(session_id, token, req.revision)
                if done:
                    result = generation.result()
                    break
        # Provider-normalized characters are also untrusted. Refuse
        # playback if the local filter detects any new identifier,
        # since replacing captions alone would leave it in the audio.
        # The provider's text is normally exactly what was sent (already filtered): no second pass then.
        with debug_log.step("tts_privacy_output"):
            verified = result.text if result.text == safe else await run_in_threadpool(_filter, result.text)
        if verified != result.text:
            raise PrivacyBlocked("privacy_filter_failed")
        speech_cache.store(req.text, snapshot.lang, scope, result)
        _current(session_id, token, req.revision)
        if await request.is_disconnected():
            raise assessment.AssessmentError(499, "The speech request was cancelled.")
        debug_log.mark("response_ready")
        return result
    except PrivacyBlocked as error:
        raise HTTPException(error.status_code, error.detail, headers={
            **NO_STORE, "X-Privacy-Status": "blocked" if error.status_code == 422 else "unavailable"}) from None
    except SynthesisUnavailable as error:
        raise HTTPException(error.status_code, error.detail, headers={
            **NO_STORE, "X-Speech-Status": error.code}) from None
    except assessment.AssessmentError as error:
        raise HTTPException(error.status_code, error.detail, headers=error_headers(error)) from None
    finally:
        if generation is not None:
            if not generation.done():
                generation.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await generation
        if slot:
            _synthesis_slots.release()
