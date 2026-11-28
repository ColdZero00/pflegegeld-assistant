"""Frequent answers (rules/answer_bank.yaml): instant decisions and examples for the small model.

`match` decides an answer at once when it is very close to a known one (same activity, same
thing asked, same language, same person). `examples` returns the most similar known answers so
the small model sees how such answers are noted. Similarity uses the standard library only.
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
import json
import re

import yaml

from .assessment_models import Facts, SessionSnapshot
from . import debug_log
from .config import REPO_ROOT
from .subject import is_self

BANK_FILE = REPO_ROOT / "rules" / "answer_bank.yaml"
# Words that do not change what an answer means.
_FILLER = {"ja", "also", "naja", "na", "eigentlich", "halt", "eben", "schon", "äh", "ähm", "hm", "hmm", "mhm", "okay",
           "ok", "gut", "yeah", "yes", "well", "so", "um", "uh", "er", "like", "actually", "basically", "oh"}
# An answer and an example must agree on negation, or the meaning flips.
_NEGATION = {"nicht", "kein", "keine", "keinen", "keiner", "nie", "niemals", "nichts", "not", "no", "never", "nothing",
             "can't", "cannot", "don't", "doesn't", "won't", "isn't", "didn't", "nein", "ohne"}
_TOKEN = re.compile(r"[a-zäöüß']+")


@dataclass(frozen=True)
class Example:
    question_id: str
    focus: str
    lang: str
    person: str          # "self" or "other"
    text: str
    normalized: str
    tokens: frozenset
    negations: frozenset
    facts: dict


# He/she and contractions do not change the meaning: compare them as one form.
_SAME = {"he": "she", "him": "her", "his": "her", "himself": "herself", "cannot": "can't", "can not": "can't",
         "do not": "don't", "does not": "doesn't", "is not": "isn't", "won't": "won't",
         "er": "sie", "ihm": "ihr", "ihn": "sie", "sein": "ihr", "seine": "ihre", "seinen": "ihren", "seiner": "ihrer",
         "seinem": "ihrem", "alleine": "allein", "selber": "selbst"}


def normalize(text: str) -> tuple[str, frozenset, frozenset]:
    """Normalized text, its words, and its negation words (which must agree exactly)."""
    lowered = text.lower().replace("’", "'")
    for phrase in ("can not", "do not", "does not", "is not"):
        lowered = lowered.replace(phrase, _SAME[phrase])
    words = [_SAME.get(word, word) for word in _TOKEN.findall(lowered) if word not in _FILLER]
    negations = frozenset(word for word in words if word in _NEGATION or word.endswith("n't"))
    return " ".join(words), frozenset(words), negations


@lru_cache(maxsize=1)
def load(path: Path = BANK_FILE) -> tuple[Example, ...]:
    with debug_log.step("answer_bank_load"):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        examples = []
        for entry in data.get("entries", []):
            Facts.model_validate(entry["facts"])  # a broken entry fails loudly at startup and in tests
            for key, (lang, person) in {"de_self": ("de", "self"), "de_other": ("de", "other"),
                                        "en_self": ("en", "self"), "en_other": ("en", "other")}.items():
                for text in entry.get(key) or []:
                    normalized, tokens, negations = normalize(text)
                    examples.append(Example(entry["q"], entry["focus"], lang, person, text, normalized, tokens, negations,
                                            dict(entry["facts"])))
        return tuple(examples)


def similarity(answer: str, example: Example) -> float:
    normalized, tokens, negations = normalize(answer)
    if not normalized or negations != example.negations:
        return 0.0
    ratio = SequenceMatcher(None, normalized, example.normalized).ratio()
    overlap = len(tokens & example.tokens) / max(1, len(tokens | example.tokens))
    return max(ratio, (ratio + overlap) / 2)


def _candidates(snapshot: SessionSnapshot, focus: str | None = None):
    focus = focus or (snapshot.missing_fields[0] if snapshot.missing_fields else "ability")
    person = "self" if is_self(snapshot.subject) else "other"
    for example in load():
        if example.lang == snapshot.lang and example.person == person and example.focus == focus \
                and example.question_id in (snapshot.question_id, "*"):
            yield example


def match(snapshot: SessionSnapshot, answer: str, threshold: float = 0.86) -> tuple[Example, float] | None:
    """The closest known answer, if it is close enough to decide without a model."""
    if snapshot.phase != "interview" or not snapshot.question_id or snapshot.subject_check:
        return None
    best = max(((example, similarity(answer, example)) for example in _candidates(snapshot)),
               key=lambda pair: pair[1], default=None)
    if best is None or best[1] < threshold:
        return None
    # A much longer answer usually adds something the example does not cover.
    if len(normalize(answer)[0]) > 1.6 * len(best[0].normalized) + 12:
        return None
    return best


def examples(snapshot: SessionSnapshot, answer: str, count: int = 3) -> list[Example]:
    """Most similar known answers for the same activity (any focus), for the small model's prompt."""
    person = "self" if is_self(snapshot.subject) else "other"
    pool = [example for example in load() if example.lang == snapshot.lang and example.person == person
            and example.question_id in (snapshot.question_id, "*")]
    scored = sorted(pool, key=lambda example: similarity(answer, example) or
                    SequenceMatcher(None, normalize(answer)[0], example.normalized).ratio() * 0.5, reverse=True)
    seen, picked = set(), []
    for example in scored:
        key = (example.focus, json.dumps(example.facts, sort_keys=True))
        if key not in seen:
            seen.add(key)
            picked.append(example)
        if len(picked) == count:
            break
    return picked
