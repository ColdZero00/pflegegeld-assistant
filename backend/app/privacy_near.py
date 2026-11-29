"""Privacy filter through NEAR AI Cloud (PRIVACY_FILTER=nearai).

The same OpenAI Privacy Filter model as the local option, run by NEAR AI inside an attested
hardware enclave (TEE), so the server needs no 2.7 GB model. Same contract as the local
filter: identifiers become placeholders such as [PRIVATE_PERSON], every error or mismatch
fails closed, and no text is logged here.
"""
import httpx

from .config import settings
from .privacy import redact

BASE_URL = "https://cloud-api.near.ai/v1"
MODEL = "openai/privacy-filter"
LABELS = frozenset({"account_number", "private_address", "private_email", "private_person",
                    "private_phone", "private_url", "private_date", "secret"})


def configured() -> bool:
    return bool(settings.nearai_api_key.strip())


def _mask(text: str, spans) -> str:
    if not isinstance(spans, list):
        raise ValueError("no spans")
    pieces, cursor = [], 0
    for span in sorted(spans, key=lambda s: s.get("start", -1) if isinstance(s, dict) else -1):
        start, end, label = span.get("start"), span.get("end"), span.get("category")
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text) \
                or label not in LABELS or span.get("text") != text[start:end]:
            raise ValueError("span does not match the text")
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
    response.raise_for_status()
    data = response.json()["data"]
    if not isinstance(data, list) or len(data) != 1:
        raise ValueError("unexpected answer")
    return redact(_mask(text, data[0].get("spans")))
