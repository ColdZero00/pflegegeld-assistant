from app.privacy import redact
from app.voice_commands import classify


def test_voice_three_patterns():
    assert classify("Ja, stimmt.").action == "confirm"
    assert classify("Yes").action == "confirm"
    assert classify("Das stimmt nicht, streichen.").action == "remove"
    c = classify("Nein, nur zweimal pro Nacht.")
    assert c.action == "correction" and "zweimal" in c.correction_text


def test_privacy_filter():
    out = redact("Meine Mutter Anna, Tel. +43 664 1234567, SV 1234 010150, mail anna@example.com", names=["Anna"])
    for secret in ("Anna", "664 1234567", "010150", "anna@example.com"):
        assert secret not in out
