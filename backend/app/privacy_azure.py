"""Privacy filter through Azure AI Language PII detection (PRIVACY_FILTER=azure).

The alternative to the local OpenAI Privacy Filter model when the server is too small
to hold it (2.7 GB). Same contract as the local filter: identifiers become placeholders
such as [PRIVATE_PERSON], every error fails closed, and no text is logged here.
The raw text is sent to Azure (choose an EU region); only masked text reaches the AI model.
"""
import re

import httpx

from .config import settings
from .privacy import redact

API_VERSION = "2023-04-01"
_MAX_CHARS = 5000           # Azure limit is 5,120 characters per document
_MIN_CONFIDENCE = 0.4       # lean towards masking: a missed name is worse than a masked word

# Azure category -> our placeholder label. Dates and ages stay: "every morning" or "86 years"
# are care facts, not identifiers.
_CATEGORIES = {"Person": "private_person", "Address": "private_address", "Email": "private_email",
               "PhoneNumber": "private_phone", "URL": "private_url", "IPAddress": "private_url"}
_ACCOUNT_LIKE = re.compile(r"Account|Card|Identity|Passport|Social|Security|Tax|License|Licence|Insurance|IBAN|SWIFT|Number",
                           re.IGNORECASE)


def configured() -> bool:
    return bool(settings.azure_language_endpoint.strip() and settings.azure_language_key.strip())


def _label(category: str) -> str | None:
    if category in _CATEGORIES:
        return _CATEGORIES[category]
    return "account_number" if _ACCOUNT_LIKE.search(category) else None


def _chunks(text: str) -> list[str]:
    parts, rest = [], text
    while len(rest) > _MAX_CHARS:
        cut = rest.rfind(" ", 0, _MAX_CHARS)
        cut = cut if cut > _MAX_CHARS // 2 else _MAX_CHARS
        parts.append(rest[:cut])
        rest = rest[cut:]
    return parts + [rest]


def _mask(text: str, entities: list[dict]) -> str:
    spans = []
    for entity in entities:
        label = _label(str(entity.get("category", "")))
        start, length = entity.get("offset"), entity.get("length")
        if label is None or float(entity.get("confidenceScore", 1)) < _MIN_CONFIDENCE:
            continue
        if not isinstance(start, int) or not isinstance(length, int) or start < 0 or length <= 0 \
                or start + length > len(text) or text[start:start + length] != entity.get("text"):
            raise ValueError("entity does not match the text")
        spans.append((start, start + length, label))
    out, cursor = [], 0
    for start, end, label in sorted(spans):
        if start < cursor:          # overlapping detections: the first one already covers it
            continue
        out += [text[cursor:start], f"[{label.upper()}]"]
        cursor = end
    return "".join(out) + text[cursor:]


def redact_text(text: str) -> str:
    """Mask identifiers in text via Azure, then the deterministic patterns (insurance numbers, IBANs)."""
    endpoint = settings.azure_language_endpoint.rstrip("/")
    documents = [{"id": str(index), "language": settings.azure_language_lang, "text": chunk}
                 for index, chunk in enumerate(_chunks(text))]
    with httpx.Client(timeout=settings.azure_language_timeout_seconds) as client:
        response = client.post(
            f"{endpoint}/language/:analyze-text", params={"api-version": API_VERSION},
            headers={"Ocp-Apim-Subscription-Key": settings.azure_language_key},
            json={"kind": "PiiEntityRecognition",
                  "parameters": {"modelVersion": "latest", "stringIndexType": "UnicodeCodePoint", "loggingOptOut": True},
                  "analysisInput": {"documents": documents}})
    response.raise_for_status()
    results = response.json()["results"]
    if results.get("errors"):
        raise ValueError("Azure reported a document error")
    by_id = {document["id"]: document for document in results["documents"]}
    if set(by_id) != {document["id"] for document in documents}:
        raise ValueError("Azure skipped a document")
    masked = "".join(_mask(document["text"], by_id[document["id"]].get("entities", [])) for document in documents)
    return redact(masked)
