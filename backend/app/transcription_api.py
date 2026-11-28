"""Recordings reach the trusted backend; only filtered transcripts leave it."""
from functools import partial
from threading import BoundedSemaphore
from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import assessment, debug_log
from .assessment_api import NO_STORE, Token, error_headers
from .config import settings
from .conversation import TurnRequest, TurnResponse, conversation
from .privacy_guard import PrivacyBlocked
from .transcription import ALLOWED_MEDIA_TYPES, audio_turns, fingerprint_audio, transcribe_audio

router = APIRouter(prefix="/api/assessment", tags=["speech"])
# Bound RAM held by simultaneous uploads, independently of ASR's single-worker lock.
_uploads = BoundedSemaphore(4)


@router.post("/{session_id}/audio-turn", response_model=TurnResponse)
async def audio_turn(session_id: str, request: Request, token: Token, response: Response):
    response.headers.update(NO_STORE)
    data = None
    transcript = None
    upload_slot = False
    try:
        # Authenticate and check canonical phase before reading the recording.
        snapshot = assessment.store.get(session_id, token)
        raw_revision = request.headers.get("X-Session-Revision", "")
        command_id = request.headers.get("X-Command-Id", "").strip()
        if not raw_revision.isascii() or not raw_revision.isdigit() or len(raw_revision) > 10 or not 1 <= len(command_id) <= 100:
            raise assessment.AssessmentError(422, "A valid session revision and command identifier are required")
        revision = int(raw_revision)
        existing = audio_turns.has(session_id, command_id, revision)
        if not existing:
            if snapshot.phase not in {"awaiting_ready", "interview"}:
                raise assessment.AssessmentError(409, "The interview is paused. Use the section review controls.")
            if snapshot.revision != revision:
                raise assessment.AssessmentError(409, "Stale session revision; refresh before recording another answer")
        media_type = request.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if media_type not in ALLOWED_MEDIA_TYPES:
            raise assessment.AssessmentError(415, "This audio format is not supported. Please type your answer.", "unsupported_audio")
        limit = getattr(settings, "speech_max_bytes", 8 * 1024 * 1024)
        content_length = request.headers.get("Content-Length")
        if content_length:
            if not content_length.isascii() or not content_length.isdigit():
                raise assessment.AssessmentError(422, "Invalid audio request")
            if len(content_length) > 10 or int(content_length) > limit:
                raise assessment.AssessmentError(413, "Please record a shorter answer or type it instead.", "too_long")
        upload_slot = _uploads.acquire(blocking=False)
        if not upload_slot:
            raise assessment.AssessmentError(429, "Speech recognition is busy. Please try again in a moment.", "speech_busy")
        data = bytearray()
        # Includes the time the recording spends travelling from the phone to the server.
        with debug_log.step("upload"):
            async for chunk in request.stream():
                if len(data) + len(chunk) > limit:
                    raise assessment.AssessmentError(413, "Please record a shorter answer or type it instead.", "too_long")
                data.extend(chunk)
        debug_log.note(audio_bytes=len(data))
        if not data:
            raise assessment.AssessmentError(422, "The recording is empty. Please record your answer again.", "no_speech")
        fingerprint = fingerprint_audio(data, revision, media_type)
        cached = audio_turns.cached(session_id, command_id, fingerprint, assessment.store.get(session_id, token))
        if cached is not None:
            debug_log.mark("response_ready")
            return cached
        current = assessment.store.get(session_id, token)
        if current.phase not in {"awaiting_ready", "interview"} or current.revision != revision:
            raise assessment.AssessmentError(409, "The interview changed while the recording was uploaded. Please answer the current question.")
        if await request.is_disconnected():
            raise assessment.AssessmentError(499, "The recording request was cancelled.")
        with debug_log.step("asr"):
            transcript = await (run_in_threadpool(transcribe_audio, data, snapshot.lang, media_type) if settings.stt == "openai"
                                else run_in_threadpool(transcribe_audio, data, snapshot.lang))
        if await request.is_disconnected():
            raise assessment.AssessmentError(499, "The recording request was cancelled.")
        current = assessment.store.get(session_id, token)
        if current.phase not in {"awaiting_ready", "interview"} or current.revision != revision:
            raise assessment.AssessmentError(409, "The interview changed while recording was processed. Please answer the current question.")
        # The shared adapter applies OPF to the new text AND prior facts before
        # constructing any external client. Never return the raw transcription.
        with debug_log.step("conversation"):
            result = await run_in_threadpool(partial(conversation.turn, spoken=True), session_id, token,
                TurnRequest(revision=revision, command_id=command_id, text=transcript))
        audio_turns.remember(session_id, command_id, revision, fingerprint, result)
        debug_log.mark("response_ready")
        return result
    except PrivacyBlocked as error:
        raise HTTPException(error.status_code, error.detail, headers={
            **NO_STORE, "X-Privacy-Status": "blocked" if error.status_code == 422 else "unavailable"}) from None
    except ClientDisconnect:
        raise HTTPException(499, "The recording request was cancelled.", headers=NO_STORE) from None
    except assessment.AssessmentError as error:
        raise HTTPException(error.status_code, error.detail, headers=error_headers(error)) from None
    finally:
        transcript = None
        if data is not None:
            data.clear()
        if upload_slot:
            _uploads.release()
