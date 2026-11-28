"""ElevenLabs v4 Turbo speech, held in RAM with verified character timing.

The caller must pass locally filtered text. Only this module owns the provider
credential; audio and alignment are neither cached nor written to disk.
"""
import asyncio
import base64
from importlib.util import find_spec
from io import BytesIO
import json
import logging
import math
import re
import unicodedata
from urllib.parse import urlencode
import wave

from pydantic import ConfigDict, Field, PrivateAttr

from .assessment_models import Language, Model
from . import debug_log
from .config import settings

MODEL_ID = "eleven_v4_turbo"
SAMPLE_RATE = 24000
MAX_TEXT = 2400
MAX_SECONDS = 90
MAX_AUDIO_BYTES = SAMPLE_RATE * 2 * MAX_SECONDS
MAX_CHARACTERS = 12000
MAX_MESSAGES = 256
TIMEOUT_SECONDS = 45
ALIGNMENT_TOLERANCE_SECONDS = 0.25
# Even an explicitly enabled websockets DEBUG logger must never print frames or
# headers containing care descriptions or the API credential.
_quiet_logger = logging.Logger("pflegegeld.synthesis.transport")
_quiet_logger.disabled = True


class SpeechRequest(Model):
    revision: int = Field(ge=0, strict=True)
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class CharacterAlignment(Model):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    characters: list[str]
    character_start_times_seconds: list[float]
    character_end_times_seconds: list[float]


class SpeechResponse(Model):
    _timing_work_id: str | None = PrivateAttr(default=None)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    audio_base64: str
    media_type: str = "audio/wav"
    text: str
    alignment: CharacterAlignment


class SynthesisUnavailable(Exception):
    def __init__(self, detail="Speech playback is temporarily unavailable. Please read the displayed text.", status_code=503,
                 code="unavailable"):
        self.status_code = status_code
        self.detail = detail
        self.code = code if code in {"voice_plan", "billing", "access", "unavailable"} else "unavailable"
        super().__init__(detail)


def _provider_failure(message: dict) -> SynthesisUnavailable:
    """Map known error categories to fixed text; never echo a provider body."""
    code = message.get("error")
    if not isinstance(code, str):
        return SynthesisUnavailable()
    if code in {"payment_required", "insufficient_credits", "subscription_required"}:
        explanation = message.get("message")
        if isinstance(explanation, str):
            explanation = explanation.lower()
            if "free users" in explanation and "library voices" in explanation:
                return SynthesisUnavailable(
                    "The selected ElevenLabs library voice requires a paid plan for API use. "
                    "Choose a voice available to your plan or check the server account's subscription.", code="voice_plan")
        return SynthesisUnavailable(
            "ElevenLabs requires payment or account credit for this voice. "
            "Check the server account's subscription and credits.", code="billing")
    if code in {"invalid_api_key", "missing_api_key", "missing_permissions", "insufficient_permissions",
                "voice_access_denied", "model_access_denied", "unauthorized", "forbidden"}:
        return SynthesisUnavailable(
            "ElevenLabs speech credentials or voice access are unavailable. "
            "Check the server API key's Text to Speech permission and selected voice.", code="access")
    return SynthesisUnavailable()


def tts_configured() -> bool:
    """Check explicit setup without connecting to the provider or loading OPF."""
    if settings.tts == "browser":
        return False
    if settings.tts in ("openai", "piper"):
        from . import voice_providers
        return voice_providers.openai_configured() if settings.tts == "openai" else voice_providers.piper_configured()
    return bool(settings.elevenlabs_api_key.strip()
                and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", settings.elevenlabs_voice_id)
                and settings.elevenlabs_model == MODEL_ID
                and find_spec("websockets") is not None)


def _alignment(value, offset: float, previous_start: float):
    if not isinstance(value, dict):
        raise SynthesisUnavailable("Speech timing is unavailable. Please read the displayed text.")
    characters = value.get("chars")
    starts = value.get("char_start_times_ms")
    durations = value.get("char_durations_ms")
    if (not isinstance(characters, list) or not isinstance(starts, list) or not isinstance(durations, list)
            or not len(characters) == len(starts) == len(durations)
            or len(characters) > MAX_CHARACTERS):
        raise SynthesisUnavailable("Speech timing is unavailable. Please read the displayed text.")
    ends, absolute_starts = [], []
    for character, start, duration in zip(characters, starts, durations):
        if (not isinstance(character, str) or len(character) != 1
                or type(start) not in (float, int) or type(duration) not in (float, int)
                or not math.isfinite(start) or not math.isfinite(duration)
                or start < 0 or duration < 0
                or offset + (start + duration) / 1000 > MAX_SECONDS + ALIGNMENT_TOLERANCE_SECONDS):
            raise SynthesisUnavailable("Speech timing is unavailable. Please read the displayed text.")
        absolute_start = offset + start / 1000
        if absolute_start < previous_start:
            raise SynthesisUnavailable("Speech timing is unavailable. Please read the displayed text.")
        previous_start = absolute_start
        absolute_starts.append(absolute_start)
        ends.append(offset + (start + duration) / 1000)
    return characters, absolute_starts, ends


def _spoken_key(text: str) -> str:
    # Formatting differences are harmless; missing or substituted spoken words
    # are not. Preserve digits rather than guessing their pronunciation.
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return "".join(character for character in normalized if character.isalnum())


async def synthesize_filtered(text: str, lang: Language) -> SpeechResponse:
    """Dispatch to the configured voice provider (TTS_PROVIDER / AI_PROFILE)."""
    if settings.tts in ("openai", "piper"):
        return await _synthesize_alternative(text, lang)
    return await _synthesize_elevenlabs(text, lang)


async def _synthesize_alternative(text: str, lang: Language) -> SpeechResponse:
    from starlette.concurrency import run_in_threadpool
    from . import voice_providers
    if not tts_configured():
        raise SynthesisUnavailable("Speech playback is not configured. Please read the displayed text.")
    if not text.strip() or len(text) > MAX_TEXT or lang not in ("de", "en"):
        raise SynthesisUnavailable("This speech message is too long or empty. Please read the displayed text.")
    try:
        audio, characters, starts, ends = await asyncio.wait_for(
            run_in_threadpool(voice_providers.synthesize, settings.tts, text, lang), TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        raise SynthesisUnavailable("Speech playback timed out. Please read the displayed text.") from None
    except Exception as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        if status in (401, 403):
            raise SynthesisUnavailable("Speech credentials are unavailable. Please read the displayed text.", code="access") from None
        if status == 429:
            raise SynthesisUnavailable("The speech service's usage limit has been reached. Please read the displayed text.") from None
        raise SynthesisUnavailable() from None
    return SpeechResponse(audio_base64=audio, text=text, alignment=CharacterAlignment(
        characters=characters, character_start_times_seconds=starts, character_end_times_seconds=ends))


async def _synthesize_elevenlabs(text: str, lang: Language) -> SpeechResponse:
    """Synthesize one already filtered utterance, never falling back to a model.

    PCM avoids codec buffering at turn boundaries. Dialogue alignment segments
    have their own relative clocks and can arrive after several audio packets;
    their duration is not the duration of the accompanying transport packet.
    """
    if not tts_configured():
        raise SynthesisUnavailable("ElevenLabs speech playback is not configured. Please read the displayed text.")
    if not text.strip() or len(text) > MAX_TEXT or lang not in ("de", "en"):
        raise SynthesisUnavailable("This speech message is too long or empty. Please read the displayed text.")
    pcm = bytearray()
    characters, starts, ends = [], [], []
    alignment_offset = 0.0
    final = False
    try:
        from websockets.asyncio.client import connect
        query = urlencode({"model_id": MODEL_ID, "output_format": "pcm_24000", "language_code": lang,
                           "sync_alignment": "true", "apply_text_normalization": "off"})
        started = debug_log.clock()
        first_audio = None
        async with asyncio.timeout(TIMEOUT_SECONDS):
            async with connect("wss://api.elevenlabs.io/v1/text-to-dialogue/stream-input?" + query,
                               additional_headers={"xi-api-key": settings.elevenlabs_api_key},
                               open_timeout=10, close_timeout=2, max_size=MAX_AUDIO_BYTES * 2,
                               max_queue=4, compression=None, logger=_quiet_logger) as socket:
                debug_log.note(elevenlabs_connect_ms=round((debug_log.clock() - started) * 1000, 1))
                await socket.send(json.dumps({"voices": [settings.elevenlabs_voice_id]}))
                await socket.send(json.dumps({"inputs": [{"text": text, "voice_id": settings.elevenlabs_voice_id}]}))
                await socket.send(json.dumps({"close_socket": True}))
                sent_at = debug_log.clock()
                debug_log.mark("elevenlabs_request_sent")
                chunks, last_audio = 0, None
                for _ in range(MAX_MESSAGES):
                    raw = await socket.recv()
                    if not isinstance(raw, str):
                        raise SynthesisUnavailable()
                    message = json.loads(raw)
                    if not isinstance(message, dict):
                        raise SynthesisUnavailable()
                    if any(key in message for key in ("error", "error_message", "detail")):
                        raise _provider_failure(message)
                    encoded = message.get("audio")
                    if encoded is not None:
                        if not isinstance(encoded, str) or len(encoded) > MAX_AUDIO_BYTES * 2:
                            raise SynthesisUnavailable()
                        chunk = base64.b64decode(encoded, validate=True)
                        if len(chunk) % 2 or len(pcm) + len(chunk) > MAX_AUDIO_BYTES:
                            raise SynthesisUnavailable()
                        pcm.extend(chunk)
                        chunks += 1
                        last_audio = debug_log.clock()
                        if first_audio is None:
                            first_audio = debug_log.clock()
                            debug_log.note(elevenlabs_first_audio_ms=round((first_audio - started) * 1000, 1))
                            debug_log.note(elevenlabs_after_send_ms=round((first_audio - sent_at) * 1000, 1))
                            debug_log.mark("elevenlabs_first_audio")
                    # Audio packet boundaries are independent of the model's
                    # timed segments. An audio-only packet can contain speech
                    # whose alignment arrives later, even without more audio.
                    if message.get("alignment") is not None:
                        segment_chars, segment_starts, segment_ends = _alignment(
                            message["alignment"], alignment_offset, starts[-1] if starts else 0)
                        if len(characters) + len(segment_chars) > MAX_CHARACTERS:
                            raise SynthesisUnavailable()
                        characters.extend(segment_chars)
                        starts.extend(segment_starts)
                        ends.extend(segment_ends)
                        if segment_ends:
                            alignment_offset = max(segment_ends)
                    if message.get("is_final") is True:
                        final = True
                        break
        if not final or not pcm or not characters or not "".join(characters).strip():
            raise SynthesisUnavailable("Speech timing is unavailable. Please read the displayed text.")
        audio_seconds = len(pcm) / (SAMPLE_RATE * 2)
        debug_log.note(elevenlabs_total_ms=round((debug_log.clock() - started) * 1000, 1),
                       elevenlabs_last_audio_ms=round(((last_audio or started) - started) * 1000, 1),
                       elevenlabs_chunks=chunks, speech_audio_seconds=round(audio_seconds, 2), speech_characters=len(text))
        debug_log.mark("elevenlabs_complete")
        if max(ends) > audio_seconds + ALIGNMENT_TOLERANCE_SECONDS:
            raise SynthesisUnavailable("Speech timing is unavailable. Please read the displayed text.")
        spoken_text = "".join(characters)
        if _spoken_key(spoken_text) != _spoken_key(text):
            # Optional timing metadata can cover only part of a response. Do
            # not play that audio with a silently incomplete transcript, or
            # assign guessed timing to number normalization such as 10 -> ten.
            raise SynthesisUnavailable("Speech timing is unavailable. Please read the displayed text.")
        # Preserve the provider's actual punctuation/spacing and its timestamps.
        with debug_log.step("tts_encode"):
            with BytesIO() as buffer:
                with wave.open(buffer, "wb") as audio:
                    audio.setnchannels(1)
                    audio.setsampwidth(2)
                    audio.setframerate(SAMPLE_RATE)
                    audio.writeframes(pcm)
                encoded_audio = base64.b64encode(buffer.getvalue()).decode("ascii")
        return SpeechResponse(audio_base64=encoded_audio, text=spoken_text,
                              alignment=CharacterAlignment(characters=characters,
                                  character_start_times_seconds=starts, character_end_times_seconds=ends))
    except SynthesisUnavailable:
        raise
    except TimeoutError:
        raise SynthesisUnavailable("Speech playback timed out. Please read the displayed text.") from None
    except Exception as error:
        # Transport exceptions and JSON error bodies can contain private text,
        # URLs, headers, or credentials. Never return or log their representation.
        status = getattr(getattr(error, "response", None), "status_code", None)
        if status in (401, 403):
            raise SynthesisUnavailable("ElevenLabs speech credentials or access are unavailable. Please read the displayed text.",
                                      code="access") from None
        if status == 402:
            raise _provider_failure({"error": "payment_required"}) from None
        if status == 429:
            raise SynthesisUnavailable("The speech service's usage limit has been reached. Please read the displayed text.") from None
        raise SynthesisUnavailable() from None
    finally:
        pcm.clear()
