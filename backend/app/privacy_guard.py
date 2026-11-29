"""Fail-closed local OpenAI Privacy Filter boundary for provider-bound text.

Only explicitly provisioned local assets are used. The tokenizer is constructed
from hash-checked local bytes before OPF loads, avoiding tiktoken's automatic
download path. No user text, detections or failed inference output is logged.
"""
import base64
from hashlib import sha1, sha256
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import tempfile
from threading import RLock

from . import debug_log
from .config import settings
from .privacy import redact

LABELS = frozenset({"account_number", "private_address", "private_email", "private_person",
                    "private_phone", "private_url", "private_date", "secret"})
TOKENIZER_URL = "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"
TOKENIZER_HASH = "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
# Pattern/token IDs from openai/tiktoken's o200k_base constructor (MIT).
TOKENIZER_PATTERN = "|".join([
    r"[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?i:'s|'t|'re|'ve|'m|'ll|'d)?",
    r"[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?i:'s|'t|'re|'ve|'m|'ll|'d)?",
    r"\p{N}{1,3}", r" ?[^\s\p{L}\p{N}]+[\r\n/]*", r"\s*[\r\n]+", r"\s+(?!\S)", r"\s+",
])
_MESSAGES = {
    "privacy_filter_unavailable": (503, "Local privacy filtering is not configured. Please use the structured form."),
    "privacy_filter_failed": (503, "Local privacy filtering could not verify this text. No text was sent. Please use the structured form."),
    "privacy_rephrase": (422, "Please describe the care activity without personal identifiers."),
    "privacy_text_too_long": (422, "Please submit a shorter description of the care activity."),
}


class PrivacyBlocked(Exception):
    def __init__(self, status_code: int | str = 503, detail: str | None = None):
        # Internal callers use fixed error codes; adapters/tests may supply the
        # conventional HTTP status and a static, safe description.
        if isinstance(status_code, str):
            self.code = status_code if status_code in _MESSAGES else "privacy_filter_unavailable"
            self.status_code, self.detail = _MESSAGES[self.code]
        else:
            self.status_code = status_code if status_code in (422, 503) else 503
            self.code = "privacy_rephrase" if self.status_code == 422 else "privacy_filter_unavailable"
            self.detail = detail or _MESSAGES[self.code][1]
        super().__init__(self.detail)


_lock = RLock()
_cached_key: tuple[str, str] | None = None
_cached_detector = None


def _assets() -> tuple[Path, Path]:
    configured = settings.privacy_filter_checkpoint.strip()
    if not configured or "://" in configured or configured.startswith(("\\\\", "//")):
        raise PrivacyBlocked()
    checkpoint = Path(configured).expanduser().resolve(strict=True)
    # A network share is not a local checkpoint, and may trigger network access.
    if str(checkpoint).startswith(("\\\\", "//")) or not checkpoint.is_dir():
        raise PrivacyBlocked()
    if not (checkpoint / "config.json").is_file() or not any(checkpoint.glob("*.safetensors")):
        raise PrivacyBlocked()
    vocabulary = checkpoint / "o200k_base.tiktoken"
    if not vocabulary.is_file():
        cache_dir = os.environ.get("TIKTOKEN_CACHE_DIR", os.environ.get(
            "DATA_GYM_CACHE_DIR", str(Path(tempfile.gettempdir()) / "data-gym-cache")))
        if not cache_dir or str(cache_dir).startswith(("\\\\", "//")) or "://" in cache_dir:
            raise PrivacyBlocked()
        vocabulary = Path(cache_dir).expanduser().resolve() / sha1(TOKENIZER_URL.encode()).hexdigest()
    if not vocabulary.is_file():
        raise PrivacyBlocked()
    return checkpoint, vocabulary


def filter_configured() -> bool:
    """Cheap capability check, without importing the model or loading weights."""
    if settings.privacy_filter == "nearai":
        from .privacy_near import configured
        return configured()
    if settings.privacy_filter == "patterns":
        return True
    try:
        _assets()
        return find_spec("opf") is not None and find_spec("tiktoken") is not None
    except Exception:
        return False


def _preload_tokenizer(checkpoint: Path, vocabulary: Path):
    config = json.loads((checkpoint / "config.json").read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.get("encoding") != "o200k_base":
        raise PrivacyBlocked()
    data = vocabulary.read_bytes()
    if sha256(data).hexdigest() != TOKENIZER_HASH:
        raise PrivacyBlocked()
    ranks = {}
    for line in data.splitlines():
        if line:
            token, rank = line.split()
            ranks[base64.b64decode(token, validate=True)] = int(rank)
    import tiktoken
    from tiktoken import registry

    encoding = tiktoken.Encoding(name="o200k_base", pat_str=TOKENIZER_PATTERN,
                                 mergeable_ranks=ranks,
                                 special_tokens={"<|endoftext|>": 199999, "<|endofprompt|>": 200018})
    # OPF calls get_encoding by name. Registering the fully local object means
    # neither OPF nor tiktoken executes a remote vocabulary constructor.
    with registry._lock:
        registry.ENCODINGS["o200k_base"] = encoding


def _detector():
    global _cached_key, _cached_detector
    checkpoint, vocabulary = _assets()
    key = (str(checkpoint), settings.privacy_filter_device)
    if _cached_detector is None or key != _cached_key:
        with debug_log.step("privacy_model_load"):
            _preload_tokenizer(checkpoint, vocabulary)
            from opf import OPF
            _cached_detector = OPF(model=str(checkpoint), device=settings.privacy_filter_device,
                                   output_text_only=False)
        _cached_key = key
    return _cached_detector


def _get(value, key):
    return value.get(key) if isinstance(value, dict) else getattr(value, key, None)


def _rebuild(text: str, result) -> str:
    summary = _get(result, "summary")
    if (type(_get(result, "schema_version")) is not int or _get(result, "schema_version") != 1
            or _get(result, "text") != text or _get(result, "warning") is not None
            or not isinstance(summary, dict) or summary.get("decoded_mismatch") is not False):
        raise PrivacyBlocked("privacy_filter_failed")
    spans = _get(result, "detected_spans")
    if not isinstance(spans, (tuple, list)) or len(spans) > len(text):
        raise PrivacyBlocked("privacy_filter_failed")
    if "span_count" in summary and (type(summary["span_count"]) is not int or summary["span_count"] != len(spans)):
        raise PrivacyBlocked("privacy_filter_failed")
    pieces, cursor = [], 0
    for span in spans:
        start, end, label = _get(span, "start"), _get(span, "end"), _get(span, "label")
        if (type(start) is not int or type(end) is not int or not cursor <= start < end <= len(text)
                or not isinstance(label, str) or label not in LABELS or _get(span, "text") != text[start:end]):
            raise PrivacyBlocked("privacy_filter_failed")
        pieces += [text[cursor:start], f"[{label.upper()}]"]
        cursor = end
    pieces.append(text[cursor:])
    # Never trust generated redacted_text/placeholder fields to add new content.
    return redact("".join(pieces))


def sanitize_for_external(text: str) -> str:
    """Run local OPF before a provider boundary; refuse every uncertain result."""
    if not isinstance(text, str) or not text.strip():
        raise PrivacyBlocked("privacy_rephrase")
    if len(text) > 40000:
        raise PrivacyBlocked("privacy_text_too_long")
    try:
        # Serialize model construction and inference, not just the model cache.
        # privacy_filter includes privacy_filter_wait (time queued behind other requests).
        with debug_log.step("privacy_filter"):
            if settings.privacy_filter == "nearai":
                from . import privacy_near
                if not privacy_near.configured():
                    raise PrivacyBlocked()
                with debug_log.step("privacy_nearai"):
                    safe = privacy_near.redact_text(text)
            elif settings.privacy_filter == "patterns":
                safe = redact(text)
            else:
                with debug_log.step("privacy_filter_wait"):
                    _lock.acquire()
                try:
                    detector = _detector()
                    with debug_log.step("privacy_inference"):
                        result = detector.redact(text)
                    with debug_log.step("privacy_rebuild"):
                        safe = _rebuild(text, result)
                finally:
                    _lock.release()
    except PrivacyBlocked:
        raise
    except Exception:
        # Provider/framework exceptions may embed input, paths or credentials.
        raise PrivacyBlocked("privacy_filter_failed") from None
    remainder = re.sub(r"\[(?:PRIVATE_[A-Z_]+|ACCOUNT_NUMBER|SECRET|EMAIL|TELEFON|VERS-NR|NAME)\]", "", safe)
    had_redactions = safe != text or remainder != safe
    if not safe.strip() or (had_redactions and not any(character.isalnum() for character in remainder)):
        raise PrivacyBlocked("privacy_rephrase")
    return safe


def sanitize_payload(payload):
    """Filter string values in bounded JSON-compatible data, preserving keys."""
    def visit(value, depth=0):
        if depth > 12:
            raise PrivacyBlocked("privacy_text_too_long")
        if isinstance(value, str):
            return sanitize_for_external(value) if value.strip() else value
        if isinstance(value, dict):
            if len(value) > 128 or any(not isinstance(key, str) for key in value):
                raise PrivacyBlocked("privacy_text_too_long")
            return {key: visit(item, depth + 1) for key, item in value.items()}
        if isinstance(value, (tuple, list)):
            if len(value) > 128:
                raise PrivacyBlocked("privacy_text_too_long")
            return [visit(item, depth + 1) for item in value]
        if value is None or type(value) in (bool, int, float):
            return value
        raise PrivacyBlocked("privacy_filter_failed")
    return visit(payload)



def mask_local(text: str) -> str:
    """Text that stays on this machine: deterministic pattern masking only (no OPF needed)."""
    if not isinstance(text, str) or not text.strip():
        raise PrivacyBlocked("privacy_rephrase")
    if len(text) > 40000:
        raise PrivacyBlocked("privacy_text_too_long")
    with debug_log.step("local_mask"):
        return redact(text)


def ready_for(component: str) -> bool:
    """Privacy prerequisite for a component: the local OPF only when its provider is external."""
    return filter_configured() if settings.is_external(component) else True
