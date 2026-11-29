"""Privacy filter through NEAR AI Cloud (PRIVACY_FILTER=nearai).

The same OpenAI Privacy Filter model as the local option, run by NEAR AI inside an attested
hardware enclave (TEE), so the server needs no 2.7 GB model. Same contract as the local
filter: identifiers become placeholders such as [PRIVATE_PERSON], every error or mismatch
fails closed, and no text is logged here.
"""
import re

import httpx

from . import debug_log
from .config import settings
from .privacy import redact

BASE_URL = "https://cloud-api.near.ai/v1"
MODEL = "openai/privacy-filter"
LABELS = frozenset({"account_number", "private_address", "private_email", "private_person",
                    "private_phone", "private_url", "private_date", "secret"})


def configured() -> bool:
    return bool(settings.nearai_api_key.strip())


class NearFailure(ValueError):
    """Carries a short, text-free reason code for the timing log."""


def _fail(code: str):
    debug_log.note(privacy_failure=code)
    raise NearFailure(code)


def _mask(text: str, spans) -> str:
    if spans is None:
        spans = []
    if not isinstance(spans, list):
        _fail(f"spans_type_{type(spans).__name__}")
    pieces, cursor = [], 0
    for span in sorted(spans, key=lambda s: s.get("start", -1) if isinstance(s, dict) else -1):
        start, end, label = span.get("start"), span.get("end"), span.get("category")
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
            _fail("span_offsets")
        if label not in LABELS:
            _fail("label_" + re.sub(r"[^a-z_]", "", str(label).lower())[:30])
        if span.get("text") != text[start:end]:
            _fail("span_text_mismatch")
        while start < end and text[start].isspace():    # spans include the space before a name
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if start < cursor:          # overlapping spans: the earlier one already covers this part
            continue
        pieces += [text[cursor:start], f"[{label.upper()}]"]
        cursor = end
    return "".join(pieces) + text[cursor:]


def redact_text(text: str) -> str:
    """Mask identifiers via NEAR AI's privacy filter, then the deterministic patterns (insurance numbers, IBANs)."""
    with httpx.Client(timeout=settings.nearai_privacy_timeout_seconds) as client:
        response = client.post(f"{BASE_URL}/privacy/classify",
                               headers={"Authorization": f"Bearer {settings.nearai_api_key}"},
                               json={"model": MODEL, "input": text})
    if response.status_code != 200:
        _fail(f"http_{response.status_code}")
    try:
        body = response.json()
    except ValueError:
        _fail("not_json")
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
        keys = sorted(body)[:6] if isinstance(body, dict) else []
        _fail("shape_" + "_".join(re.sub(r"[^a-z]", "", str(k).lower())[:12] for k in keys))
    return redact(_mask(text, data[0].get("spans")))
