"""Assistant voice without ElevenLabs: OpenAI TTS (API) or Piper (fully local).

Both return a WAV plus *approximate* character timing, so the frontend's letter-by-
letter captions keep working: characters are spread over the audio duration, with
longer weights for punctuation pauses. Audio is held in RAM only.
"""
import base64
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import Lock
import wave

import httpx

from .config import settings
from . import debug_log

_piper_lock = Lock()


def approximate_alignment(text: str, seconds: float) -> tuple[list[str], list[float], list[float]]:
    weights = [3.0 if c in ".!?" else 2.0 if c in ",;:" else 1.0 for c in text]
    total = sum(weights) or 1.0
    scale = max(seconds - 0.15, 0.1) / total
    starts, ends, clock = [], [], 0.05
    for weight in weights:
        starts.append(round(clock, 4))
        clock += weight * scale
        ends.append(round(clock, 4))
    return list(text), starts, ends


def _wav_seconds(data: bytes) -> float:
    with wave.open(BytesIO(data), "rb") as audio:
        return audio.getnframes() / float(audio.getframerate() or 1)


def openai_configured() -> bool:
    return bool(settings.openai_api_key.strip())


def openai_speech(text: str, lang: str) -> bytes:
    with httpx.Client(timeout=45, follow_redirects=False) as client:
        response = client.post("https://api.openai.com/v1/audio/speech", headers={
            "Authorization": f"Bearer {settings.openai_api_key}", "Content-Type": "application/json"},
            json={"model": settings.openai_tts_model, "voice": settings.openai_tts_voice, "input": text,
                  "response_format": "wav",
                  "instructions": "Speak calmly and warmly, in " + ("Austrian German." if lang == "de" else "English.")},
            extensions=debug_log.http_extensions())
        response.raise_for_status()
        return response.content


def _piper_path(lang: str) -> Path | None:
    value = (settings.piper_voice_de if lang == "de" else settings.piper_voice_en).strip()
    if not value:
        return None
    path = Path(value).expanduser()
    if path.suffix != ".onnx" or not path.is_file() or not Path(str(path) + ".json").is_file():
        return None
    return path


def piper_configured() -> bool:
    try:
        import importlib.util
        return importlib.util.find_spec("piper") is not None and (_piper_path("de") or _piper_path("en")) is not None
    except Exception:
        return False


@lru_cache(maxsize=2)
def _piper_voice(path: str):
    from piper import PiperVoice
    return PiperVoice.load(path)


def piper_speech(text: str, lang: str) -> bytes:
    path = _piper_path(lang) or _piper_path("en" if lang == "de" else "de")
    if path is None:
        raise RuntimeError("Piper voice not configured")
    with _piper_lock:
        voice = _piper_voice(str(path))
        buffer = BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            if hasattr(voice, "synthesize_wav"):      # piper-tts >= 1.3
                voice.synthesize_wav(text, wav_file)
            else:                                     # older piper-tts
                voice.synthesize(text, wav_file)
        return buffer.getvalue()


def synthesize(provider: str, text: str, lang: str) -> tuple[str, list[str], list[float], list[float]]:
    data = openai_speech(text, lang) if provider == "openai" else piper_speech(text, lang)
    characters, starts, ends = approximate_alignment(text, _wav_seconds(data))
    return base64.b64encode(data).decode("ascii"), characters, starts, ends
