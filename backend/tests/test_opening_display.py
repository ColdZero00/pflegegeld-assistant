"""Local opening feedback is visible without echoing identifiers or relying on logs."""
import pytest

from app.subject import answer_for_display


@pytest.mark.parametrize("text,lang", [("Um, myself.", "en"), ("About me, please.", "en"),
                                      ("Ähm, ich selbst.", "de"), ("Über mich.", "de")])
def test_short_safe_spoken_subject_answers_are_shown_verbatim(text, lang):
    assert answer_for_display(text, lang) == text


@pytest.mark.parametrize("text,lang,expected", [
    ("I'm Alice, it is about me", "en", "About me."),
    ("My mother Alice, +43 664 1234567", "en", "About my mother."),
    ("Mein Vater heißt Johann Muster", "de", "Über meinen Vater."),
    ("Alice needs dressing help", "en", ""),
    ("How does this work? My email is invented@example.test", "en", ""),
    ("myself@um", "en", "About me."),
])
def test_names_contacts_and_free_form_details_are_not_returned(text, lang, expected):
    assert answer_for_display(text, lang) == expected
