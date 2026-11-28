"""Recordings reach the trusted backend; only filtered transcripts leave it."""
import asyncio
from contextlib import suppress
from functools import partial
import json
from threading import BoundedSemaphore
from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import StreamingResponse

from . import assessment, debug_log
from .assessment_api import NO_STORE, Token, error_headers
from .config import settings
from .conversation import TurnRequest, TurnResponse, conversation
from .privacy_guard import PrivacyBlocked
from .transcription import ALLOWED_MEDIA_TYPES, audio_turns, fingerprint_audio, transcribe_audio

router = APIRouter(prefix="/api/assessment", tags=["speech"])
# Bound RAM held by simultaneous uploads, independently of ASR's single-worker lock.
_uploads = BoundedSemaphore(4)


def _event(kind: str, **data) -> bytes:
    return (json.dumps({"type": kind, **data}, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _cached_stream(result):
    async def events():
        yield _event("transcript", text=result.redacted_text)
        yield _event("result", result=result.model_dump())
    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={**NO_STORE, "Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"})


def _stream_turn(session_id, token, revision, command_id, fingerprint, text):
    """Only safe display text is streamed. Audio and source text remain in RAM."""
    async def events(source_text):
        loop = asyncio.get_running_loop()
        updates = asyncio.Queue(maxsize=2)  # one transcript, then one result/error
        stopped = False

        def transcript_ready(display_text):
            if not stopped:
                loop.call_soon_threadsafe(updates.put_nowait, (False, _event("transcript", text=display_text)))

        async def process():
            nonlocal source_text
            try:
                with debug_log.step("conversation"):
                    result = await run_in_threadpool(partial(conversation.turn, spoken=True, on_transcript=transcript_ready),
                        session_id, token, TurnRequest(revision=revision, command_id=command_id, text=source_text))
                audio_turns.remember(session_id, command_id, revision, fingerprint, result)
                await updates.put((True, _event("result", result=result.model_dump())))
            except PrivacyBlocked as error:
                status = error.status_code
                debug_log.note(stream_status=status, stream_failure="privacy")
                await updates.put((True, _event("error", status=status, detail=error.detail,
                    privacy_status="blocked" if status == 422 else "unavailable")))
            except assessment.AssessmentError as error:
                debug_log.note(stream_status=error.status_code, stream_failure=error.reason or "assessment")
                await updates.put((True, _event("error", status=error.status_code, detail=error.detail, reason=error.reason)))
            except Exception:
                debug_log.note(stream_status=500, stream_failure="unexpected")
                await updates.put((True, _event("error", status=500, detail="The answer could not be processed. Please try again.", reason="assistant_failed")))
            finally:
                source_text = None

        worker = asyncio.create_task(process())
        try:
            while True:
                terminal, frame = await updates.get()
                if not terminal:
                    debug_log.mark("transcript_sent")
                yield frame
                if terminal:
                    break
        finally:
            stopped = True
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
            source_text = None

    return StreamingResponse(events(text), media_type="application/x-ndjson",
                             headers={**NO_STORE, "Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"})


@router.post("/{session_id}/audio-turn", response_model=TurnResponse)
async def audio_turn(session_id: str, request: Request, token: Token, response: Response):
    response.headers.update(NO_STORE)
    data = None
    transcript = None
    upload_slot = False
    streaming = "application/x-ndjson" in request.headers.get("Accept", "")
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
            return _cached_stream(cached) if streaming else cached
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
        if streaming:
            return _stream_turn(session_id, token, revision, command_id, fingerprint, transcript)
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
