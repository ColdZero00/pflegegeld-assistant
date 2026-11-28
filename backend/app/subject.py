"""Who the interview is about: the user themselves, or someone they care for.

Answers are classified locally and never sent to a provider. Safe opening phrases
can be shown in the active chat; only the relationship key is kept in assessment facts,
never a name. The key decides
how every question is phrased: "How do you manage ...?" or "How does your
mother manage ...?" / "Wie kommt Ihre Mutter ... zurecht?".
"""
from dataclasses import dataclass
import re

from .assessment_models import Subject


@dataclass(frozen=True)
class Relation:
    en: str           # "your mother"
    de_nom: str       # "Ihre Mutter"
    de_dat: str       # "Ihrer Mutter"
    de_acc: str       # "Ihre Mutter"
    family: bool
    keywords: tuple[str, ...]


RELATIONS: dict[str, Relation] = {
    "mother": Relation("your mother", "Ihre Mutter", "Ihrer Mutter", "Ihre Mutter", True,
                       ("mother", "mum", "mom", "mommy", "mummy", "mama", "mutter", "mami", "mutti")),
    "father": Relation("your father", "Ihr Vater", "Ihrem Vater", "Ihren Vater", True,
                       ("father", "dad", "daddy", "papa", "vater", "vati")),
    "parent": Relation("your parent", "Ihr Elternteil", "Ihrem Elternteil", "Ihr Elternteil", True, ("parent", "elternteil")),
    "husband": Relation("your husband", "Ihr Mann", "Ihrem Mann", "Ihren Mann", True,
                        ("husband", "mein mann", "meinem mann", "meinen mann", "ehemann", "gatte", "gatten")),
    "wife": Relation("your wife", "Ihre Frau", "Ihrer Frau", "Ihre Frau", True,
                     ("wife", "meine frau", "meiner frau", "ehefrau", "gattin")),
    "partner_m": Relation("your partner", "Ihr Partner", "Ihrem Partner", "Ihren Partner", True,
                          ("partner", "boyfriend", "lebensgefährte", "lebensgefährten", "lebensgefaehrte")),
    "partner_f": Relation("your partner", "Ihre Partnerin", "Ihrer Partnerin", "Ihre Partnerin", True,
                          ("girlfriend", "partnerin", "lebensgefährtin", "lebensgefaehrtin")),
    "son": Relation("your son", "Ihr Sohn", "Ihrem Sohn", "Ihren Sohn", True, ("son", "sohn")),
    "daughter": Relation("your daughter", "Ihre Tochter", "Ihrer Tochter", "Ihre Tochter", True, ("daughter", "tochter")),
    "grandmother": Relation("your grandmother", "Ihre Großmutter", "Ihrer Großmutter", "Ihre Großmutter", True,
                            ("grandmother", "grandma", "granny", "nana", "großmutter", "grossmutter", "oma")),
    "grandfather": Relation("your grandfather", "Ihr Großvater", "Ihrem Großvater", "Ihren Großvater", True,
                            ("grandfather", "grandpa", "granddad", "grandad", "großvater", "grossvater", "opa")),
    "sister": Relation("your sister", "Ihre Schwester", "Ihrer Schwester", "Ihre Schwester", True, ("sister", "schwester")),
    "brother": Relation("your brother", "Ihr Bruder", "Ihrem Bruder", "Ihren Bruder", True, ("brother", "bruder")),
    "aunt": Relation("your aunt", "Ihre Tante", "Ihrer Tante", "Ihre Tante", True, ("aunt", "auntie", "tante")),
    "uncle": Relation("your uncle", "Ihr Onkel", "Ihrem Onkel", "Ihren Onkel", True, ("uncle", "onkel")),
    "mother_in_law": Relation("your mother-in-law", "Ihre Schwiegermutter", "Ihrer Schwiegermutter", "Ihre Schwiegermutter", True,
                              ("mother in law", "schwiegermutter")),
    "father_in_law": Relation("your father-in-law", "Ihr Schwiegervater", "Ihrem Schwiegervater", "Ihren Schwiegervater", True,
                              ("father in law", "schwiegervater")),
    "friend_m": Relation("your friend", "Ihr Freund", "Ihrem Freund", "Ihren Freund", False, ("friend", "freund")),
    "friend_f": Relation("your friend", "Ihre Freundin", "Ihrer Freundin", "Ihre Freundin", False, ("freundin",)),
    "neighbour_m": Relation("your neighbour", "Ihr Nachbar", "Ihrem Nachbarn", "Ihren Nachbarn", False,
                            ("neighbour", "neighbor", "nachbar", "nachbarn")),
    "neighbour_f": Relation("your neighbour", "Ihre Nachbarin", "Ihrer Nachbarin", "Ihre Nachbarin", False, ("nachbarin",)),
    # Fallback when the user cares for someone without naming a relationship.
    "person": Relation("the person you care for", "die betreute Person", "der betreuten Person", "die betreute Person", False,
                       ("client", "patient", "klient", "klientin", "patientin")),
}

_KEYWORDS = sorted(((keyword, key) for key, relation in RELATIONS.items() for keyword in relation.keywords),
                   key=lambda item: -len(item[0]))
_NOT_SELF = ("not about me", "not for me", "not me", "not myself", "nicht über mich", "nicht für mich",
             "nicht um mich", "nicht ich", "nicht mich")
_SELF = ("me", "myself", "mine", "my own", "mich", "mir", "mich selbst", "ich selbst", "meiner selbst", "selber")
# "I"/"ich" alone count only as the whole answer ("Ich.", "It's me"): inside a
# sentence they say nothing about whom ("I'm sorry", "Ich danke Ihnen"), and
# German "im" is a preposition. Speech recognition invents such sentences for silence.
_WEAK_SELF = ("i", "i'm", "ich", "i am", "ich bin es", "ich bin's", "ich bins", "that's me", "that is me")
_FILLERS = ("um", "uh", "erm", "hm", "hmm", "well", "yes", "yeah", "ja", "äh", "ähm", "also", "please", "bitte", "of course")
_OTHER = ("someone else", "somebody else", "someone", "somebody", "another person", "other person", "a relative",
          "relative", "family member", "jemand", "jemanden", "jemandem", "jemand anderen", "jemand anderes",
          "andere person", "anderen person", "angehörige", "angehörigen", "angehöriger", "betreute person")
_NO = ("no", "not now", "not yet", "later", "wait", "nein", "noch nicht", "jetzt nicht", "später", "warte", "moment")


def normalize(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", text.casefold().replace("’", "'").replace("-", " ")).split())


def _has(padded: str, phrases) -> bool:
    return any(f" {phrase} " in padded for phrase in phrases)


def relations_in(text: str) -> list[str]:
    """Relationship keys mentioned, in order of appearance, longest phrases first."""
    padded = f" {normalize(text)} "
    found: list[tuple[int, str]] = []
    for keyword, key in _KEYWORDS:
        needle = f" {keyword} "
        while needle in padded:
            index = padded.index(needle)
            found.append((index, key))
            padded = padded[:index] + " " + "_" * (len(keyword)) + " " + padded[index + len(needle):]
    ordered = []
    for _, key in sorted(found):
        if key not in ordered:
            ordered.append(key)
    return ordered


@dataclass(frozen=True)
class SubjectAnswer:
    kind: str                 # self | other | mixed | no | unclear
    relation: str | None = None


def classify(text: str) -> SubjectAnswer:
    """Interpret an answer to "is this about you or someone you care for?"."""
    padded = f" {normalize(text)} "
    denied_self = _has(padded, _NOT_SELF)
    for phrase in _NOT_SELF:
        padded = padded.replace(f" {phrase} ", " ")
    relations = relations_in(padded)
    strong_self = _has(padded, _SELF)
    other = denied_self or _has(padded, _OTHER) or bool(relations)
    relation = relations[0] if len(relations) == 1 else None
    if other and strong_self:
        return SubjectAnswer("mixed", relation)
    if other:
        return SubjectAnswer("other", relation)
    words = padded.split()
    while words and words[0] in _FILLERS:
        words.pop(0)
    while words and words[-1] in _FILLERS:
        words.pop()
    if strong_self or " ".join(words) in _WEAK_SELF:
        return SubjectAnswer("self")
    if _has(padded, _NO):
        return SubjectAnswer("no")
    return SubjectAnswer("unclear")


# Exact vocabulary only, not a general redactor: an unrecognized word might be a name.
# Unknown/private descriptions become a canonical subject summary instead of a raw echo.
_DISPLAY_PHRASES = frozenset(normalize(phrase) for phrase in (
    *_SELF, *_OTHER, *_NO, *_WEAK_SELF,
    "about me", "for me", "it is about me", "it's about me", "it is me", "it's me",
    "this is about me", "i myself", "i'm asking for myself", "i am asking for myself",
    "über mich", "für mich", "um mich", "es geht um mich", "es geht um mich selbst", "ich bin es",
    "yes", "yes definitely", "of course", "me of course", "ja", "gern", "gerne", "not yet", "wait a moment please",
    "how does this work", "what is this about",
)) | frozenset(normalize(prefix + keyword) for relation in RELATIONS.values() for keyword in relation.keywords
              for prefix in ("", "my ", "about ", "about my ", "for my ", "i'm asking for my ",
                             "meine ", "meinen ", "über meine ", "über meinen ", "es geht um ",
                             "es geht um meine ", "es geht um meinen "))
_DISPLAY_FILLERS = frozenset("um uh erm hm hmm well actually please äh ähm also ja yeah yes bitte genau".split())


def answer_for_display(text: str, lang: str) -> str:
    """Ephemeral opening feedback, without sending text out or exposing personal details."""
    words = normalize(text).split()
    ordinary_speech = len(text) <= 200 and bool(re.fullmatch(r"[A-Za-zÀ-ž\s.,!?;…'’\"()-]+", text))
    if ordinary_speech and " ".join(words) in _DISPLAY_PHRASES:
        return text.strip()
    while words and words[0] in _DISPLAY_FILLERS:
        words.pop(0)
    while words and words[-1] in _DISPLAY_FILLERS:
        words.pop()
    if ordinary_speech and " ".join(words) in _DISPLAY_PHRASES:
        return text.strip()
    answer = classify(text)
    if answer.kind == "self":
        return "Über mich." if lang == "de" else "About me."
    if answer.kind == "other":
        relation = RELATIONS.get(answer.relation or "")
        if relation:
            phrase = relation.de_acc.replace("Ihre", "meine", 1)
            return f"Über {phrase}." if lang == "de" else "About " + relation.en.replace("your ", "my ", 1) + "."
        return "Über jemanden, den ich betreue." if lang == "de" else "About someone I care for."
    return ""


def relation_of(subject: Subject | None) -> Relation:
    return RELATIONS.get((subject.relation if subject else None) or "person", RELATIONS["person"])


def is_self(subject: Subject | None) -> bool:
    return subject is None or subject.kind == "self"


def describe(subject: Subject | None, lang: str, case: str = "nom") -> str:
    """"you"/"Sie" for the user, otherwise the relationship phrase in the requested German case."""
    if is_self(subject):
        return "Sie" if lang == "de" else "you"
    relation = relation_of(subject)
    return relation.en if lang == "en" else {"nom": relation.de_nom, "dat": relation.de_dat, "acc": relation.de_acc}[case]


def source_for(subject: Subject | None) -> str:
    if is_self(subject):
        return "self"
    return "relative" if relation_of(subject).family else "caregiver"


def same_person(current: Subject | None, answer: SubjectAnswer) -> bool:
    if answer.kind == "self":
        return is_self(current)
    if answer.kind == "other":
        return not is_self(current) and (answer.relation is None or current.relation in (None, "person", answer.relation))
    return False
