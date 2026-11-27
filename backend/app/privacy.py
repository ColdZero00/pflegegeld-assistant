"""Privacy filter: runs BEFORE any text goes to an LLM. Regex-based, so it is a safety net, not a guarantee."""
import re

_PATTERNS = [
    (re.compile(r"\b\d{4}[ /-]?\d{6}\b"), "[VERS-NR]"),                      # Austrian insurance number: 4 + 6 digits
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    (re.compile(r"(?<!\w)(?:\+|00)\d[\d /().-]{7,}\d"), "[TELEFON]"),         # international phone numbers
    (re.compile(r"(?<!\w)0\d{2,4}[ /-]?\d{4,}[\d /-]*"), "[TELEFON]"),         # national phone numbers
]


def redact(text: str, names: list[str] | None = None) -> str:
    out = text
    for pattern, repl in _PATTERNS:
        out = pattern.sub(repl, out)
    for name in names or []:
        if name.strip():
            out = re.sub(re.escape(name.strip()), "[NAME]", out, flags=re.IGNORECASE)
    return out
