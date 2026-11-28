"""Speech recognition; uploaded audio is decoded and used in RAM.

STT_PROVIDER=local (default in the hybrid/local profiles): faster-whisper on this
machine, no request-time downloads, audio files or transcript logging.
STT_PROVIDER=openai (api profile): the recording is sent to the OpenAI transcription
API. Audio cannot pass the text privacy filter, so this is documented as the one
unfiltered boundary of the all-API profile (docs/13-ai-profiles.md).
"""
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from importlib.util import find_spec
from io import BytesIO
import re
from pathlib import Path
from threading import Lock, RLock
import threading
import time

from . import debug_log
from .assessment import AssessmentError
from .config import settings
from .conversation import TurnResponse

SAMPLE_RATE = 16000
ALLOWED_MEDIA_TYPES = frozenset({"audio/webm", "audio/mp4", "audio/ogg", "audio/wav", "audio/x-wav", "audio/mpeg"})
_inference = Lock()
_model = None
_model_key = None


def _checkpoint() -> Path:
    value = getattr(settings, "speech_model_path", "").strip()
    if not value or "://" in value or value.startswith(("\\\\", "//")):
        raise AssessmentError(503, "Local speech recognition is not configured. Please type your answer.", "speech_unavailable")
    try:
        directory = Path(value).expanduser().resolve(strict=True)
        if str(directory).startswith(("\\\\", "//")) or not directory.is_dir():
            raise ValueError()
        # Requiring the tokenizer prevents WhisperModel's remote tokenizer fallback.
        if not all((directory / name).is_file() for name in ("model.bin", "config.json", "tokenizer.json")):
            raise ValueError()
        return directory
    except (OSError, ValueError):
        raise AssessmentError(503, "Local speech recognition is not configured. Please type your answer.", "speech_unavailable") from None


def speech_configured() -> bool:
    if settings.stt == "openai":
        return bool(settings.openai_api_key.strip())
    try:
        _checkpoint()
        return find_spec("faster_whisper") is not None and find_spec("av") is not None
    except Exception:
        return False


def _decode(data: bytes):
    """Decode once through bounded, in-memory PyAV resampling.

    Unlike handing a filename or URL to a decoder, BytesIO and the restricted
    protocol list cannot fetch an embedded external audio source.
    """
    import av
    import numpy as np

    limit = getattr(settings, "speech_max_seconds", 90)
    duration = 0.0
    frames = 0
    sample_count = 0
    pieces = []
    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)

    def append_resampled(output):
        nonlocal sample_count
        for resampled in output:
            array = resampled.to_ndarray().reshape(-1)
            sample_count += array.size
            if sample_count > int(limit * SAMPLE_RATE) + SAMPLE_RATE // 10:
                raise AssessmentError(413, f"Please keep recordings under {limit} seconds.", "too_long")
            pieces.append(array)

    with av.open(BytesIO(data), mode="r", options={"protocol_whitelist": "pipe", "enable_drefs": "0", "use_absolute_path": "0"}) as container:
        if not set(container.format.name.split(",")) & {"mov", "mp4", "matroska", "webm", "ogg", "wav", "mp3"}:
            raise AssessmentError(415, "This audio container is not supported. Please record your answer again.", "unsupported_audio")
        if not container.streams.audio:
            raise AssessmentError(422, "No audio was found. Please record your answer again.", "no_speech")
        for frame in container.decode(audio=0):
            frames += 1
            if not frame.sample_rate or frame.samples <= 0:
                raise AssessmentError(422, "This recording could not be decoded. Please record it again.", "not_understood")
            duration += frame.samples / frame.sample_rate
            if duration > limit or frames > 20000:
                raise AssessmentError(413, f"Please keep recordings under {limit} seconds.", "too_long")
            append_resampled(resampler.resample(frame))
        append_resampled(resampler.resample(None))
    if not frames or duration < 0.1:
        raise AssessmentError(422, "No speech was found. Please record your answer again.", "no_speech")
    if not pieces or not sample_count:
        raise AssessmentError(422, "No speech was found. Please record your answer again.", "no_speech")
    return np.concatenate(pieces).astype(np.float32) / 32768.0


_load_lock = Lock()


def warm_up():
    """Load the model ahead of the first answer (startup thread); errors surface on real use."""
    try:
        _get_model()
    except Exception:
        pass


def _get_model():
    global _model, _model_key
    directory = _checkpoint()
    device = getattr(settings, "speech_device", "cpu")
    key = (str(directory), device)
    with debug_log.step("asr_model_wait"):
        _load_lock.acquire()
    try:
        return _load(directory, device, key)
    finally:
        _load_lock.release()


def _load(directory, device, key):
    global _model, _model_key
    if _model is None or key != _model_key:
        with debug_log.step("asr_model_load"):
            from faster_whisper import WhisperModel
            _model = WhisperModel(str(directory), device=device,
                                  compute_type="int8" if device == "cpu" else "float16",
                                  local_files_only=True, cpu_threads=4, num_workers=1)
        _model_key = key
    return _model


_EXTENSIONS = {"audio/webm": "webm", "audio/mp4": "mp4", "audio/ogg": "ogg", "audio/wav": "wav",
               "audio/x-wav": "wav", "audio/mpeg": "mp3"}


# Whisper-family models (local and OpenAI) invent text for silence or noise,
# typically subtitle credits and video outros. Such a transcript is no answer.
MIN_SPEECH_SECONDS = 0.3
_GHOST = re.compile(r"untertitel|amara\.org|copyright|\bzdf\b|\bwdr\b|\bswr\b|www\.|"
                    r"thanks? (you )?for watching|please subscribe|subscribe to|see you next time|"
                    r"danke f(ü|ue)r'?s zuschauen|danke f(ü|ue)rs zuschauen|bis zum n(ä|ae)chsten mal", re.I)


def _ghost(text: str) -> bool:
    return len(text.split()) <= 14 and bool(_GHOST.search(text))


def _speech_seconds(waveform) -> float | None:
    """Seconds of voice in the recording (Silero VAD from faster-whisper, else frame energy); None if unknown."""
    try:
        import numpy as np
        audio = np.asarray(waveform, dtype=np.float32)
        if not audio.size:
            return 0.0
        try:
            from faster_whisper.vad import VadOptions, get_speech_timestamps
        except ImportError:
            frame = SAMPLE_RATE * 30 // 1000
            usable = audio[: max(frame, len(audio) // frame * frame)]
            if usable.size < frame:
                usable = np.pad(usable, (0, frame - usable.size))
            rms = np.sqrt((usable.reshape(-1, frame) ** 2).mean(axis=1))
            return float((rms > 0.01).sum() * frame / SAMPLE_RATE)
        stamps = get_speech_timestamps(audio, VadOptions(min_speech_duration_ms=150))
        return sum(item["end"] - item["start"] for item in stamps) / SAMPLE_RATE
    except Exception:
        return None


def _require_speech(waveform):
    seconds = _speech_seconds(waveform)
    if seconds is not None:
        debug_log.note(speech_seconds=round(seconds, 2))
        if seconds < MIN_SPEECH_SECONDS:
            raise AssessmentError(422, "No speech was found. Please record your answer again.", "no_speech")


def _transcribe_openai(data: bytes, lang: str, media_type: str) -> str:
    import httpx
    if not settings.openai_api_key.strip():
        raise AssessmentError(503, "Speech recognition is not configured. Please type your answer.", "speech_unavailable")
    try:
        with httpx.Client(timeout=60, follow_redirects=False) as client:
            response = client.post("https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                data={"model": settings.openai_stt_model, "language": lang, "response_format": "json"},
                # bytes, not the upload's bytearray: httpx treats anything else as a file and calls .read().
                files={"file": (f"answer.{_EXTENSIONS.get(media_type, 'webm')}", bytes(data), media_type)},
                extensions=debug_log.http_extensions())
            response.raise_for_status()
            text = str(response.json().get("text", "")).strip()
    except httpx.HTTPError:
        raise AssessmentError(503, "The speech service is unavailable. Please type your answer.", "speech_unavailable") from None
    if not text:
        raise AssessmentError(422, "No speech was found. Please record your answer again.", "no_speech")
    if len(text) > 4000:
        raise AssessmentError(422, "Please record a shorter answer or type it instead.", "too_long")
    return text


def transcribe_audio(data: bytes, lang: str, media_type: str = "audio/webm") -> str:
    if settings.stt == "openai":
        if not data or len(data) > getattr(settings, "speech_max_bytes", 8 * 1024 * 1024):
            raise AssessmentError(413 if data else 422, "Please record a shorter answer or type it instead.", "too_long" if data else "no_speech")
        # A silent recording is rejected before it is sent anywhere. Without the
        # optional local decoder (speech extra), the transcript checks still apply.
        try:
            with debug_log.step("asr_decode"):
                waveform = _decode(data)
        except ImportError:
            waveform = None
        except AssessmentError as error:
            if error.reason == "no_speech":
                raise
            waveform = None  # Let the service judge formats the local decoder rejects.
        if waveform is not None:
            _require_speech(waveform)
        text = _transcribe_openai(data, lang, media_type)
        if _ghost(text):
            raise AssessmentError(422, "No speech was found. Please record your answer again.", "no_speech")
        return text
    return _transcribe_local(data, lang)


def _transcribe_local(data: bytes, lang: str) -> str:
    if not data or len(data) > getattr(settings, "speech_max_bytes", 8 * 1024 * 1024):
        raise AssessmentError(413 if data else 422, "Please record a shorter answer or type it instead.", "too_long" if data else "no_speech")
    if not _inference.acquire(blocking=False):
        raise AssessmentError(429, "Speech recognition is busy. Please try again in a moment.", "speech_busy")
    waveform = None
    inference = None
    try:
        _checkpoint()  # Fail before imports/decoding when local assets are absent.
        with debug_log.step("asr_decode"):
            waveform = _decode(data)
        debug_log.note(audio_seconds=round(len(waveform) / SAMPLE_RATE, 2))
        _require_speech(waveform)  # silence never reaches the model, which would invent text
        model = _get_model()
        # faster-whisper decodes lazily: most of the work happens while iterating.
        inference = debug_log.Timer("asr_inference")
        segments, _ = model.transcribe(waveform, language=lang, beam_size=3,
            vad_filter=True, condition_on_previous_text=False, log_progress=False)
        parts = []
        total = 0
        heard = False
        for segment in segments:
            heard = True
            no_speech = getattr(segment, "no_speech_prob", 0)
            # Whisper's own silence rule (likely no speech and low confidence), and
            # highly repetitive text, which is how hallucinations usually look.
            if no_speech > 0.8 or (no_speech > 0.6 and getattr(segment, "avg_logprob", 0) < -1.0) \
                    or getattr(segment, "compression_ratio", 0) > 2.4:
                continue
            part = segment.text.strip()
            total += len(part) + 1
            if total > 4000:
                raise AssessmentError(422, "Please record a shorter answer or type it instead.", "too_long")
            if part:
                parts.append(part)
        inference.stop()
        text = " ".join(parts).strip()
        if _ghost(text):
            text = ""
        if not text:
            # Voice activity was detected but nothing usable was recognised:
            # mumbling or noise, rather than silence or a muted microphone.
            if heard:
                raise AssessmentError(422, "The speech could not be understood. Please repeat your answer clearly.", "not_understood")
            raise AssessmentError(422, "No speech was found. Please record your answer again.", "no_speech")
        return text
    except AssessmentError as error:
        if inference is not None:
            inference.stop(error)
        raise
    except (ImportError, ModuleNotFoundError) as error:
        if inference is not None:
            inference.stop(error)
        raise AssessmentError(503, "Local speech recognition is not installed. Please type your answer.", "speech_unavailable") from None
    except Exception as error:
        if inference is not None:
            inference.stop(error)
        # Decoder/framework errors can contain file paths, audio metadata or text.
        raise AssessmentError(422, "This recording could not be recognised. Please record it again or type your answer.", "not_understood") from None
    finally:
        if inference is not None:
            inference.stop()
        waveform = None
        _inference.release()


@dataclass
class _Result:
    fingerprint: str
    revision: int
    response: dict
    expires_at: float


class AudioTurns:
    """Bounded retry cache containing only hashes and filtered result text."""
    def __init__(self):
        self._lock = RLock()
        self._results: OrderedDict[tuple[str, str], _Result] = OrderedDict()

    def cleanup(self):
        with self._lock:
            now = time.monotonic()
            for key in list(self._results):
                if self._results[key].expires_at <= now:
                    del self._results[key]

    def clear(self):
        with self._lock:
            self._results.clear()

    def delete(self, session_id: str):
        with self._lock:
            for key in list(self._results):
                if key[0] == session_id:
                    del self._results[key]

    def has(self, session_id: str, command_id: str, revision: int) -> bool:
        with self._lock:
            self.cleanup()
            result = self._results.get((session_id, command_id))
            return result is not None and result.revision == revision

    def cached(self, session_id: str, command_id: str, fingerprint: str, snapshot):
        with self._lock:
            self.cleanup()
            result = self._results.get((session_id, command_id))
            if result is None:
                return None
            if result.fingerprint != fingerprint:
                raise AssessmentError(409, "Command identifier has already been used with different data")
            return TurnResponse(session=snapshot, **result.response)

    def remember(self, session_id: str, command_id: str, revision: int, fingerprint: str, response: TurnResponse):
        with self._lock:
            self.cleanup()
            self._results[(session_id, command_id)] = _Result(fingerprint, revision,
                response.model_dump(exclude={"session"}), time.monotonic() + response.session.expires_in_seconds)
            while len(self._results) > max(1, getattr(settings, "assessment_max_sessions", 128)) * 16:
                self._results.popitem(last=False)


audio_turns = AudioTurns()


def fingerprint_audio(data: bytes, revision: int, media_type: str) -> str:
    return sha256(f"{revision}:{media_type}:".encode() + data).hexdigest()
