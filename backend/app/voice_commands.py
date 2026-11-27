"""Exactly three voice patterns (yes / remove / correction). Open-ended voice editing is NOT supported."""
import re

from .schemas import VoiceCommand

_REMOVE = re.compile(r"\b(streichen|streich|löschen|entfernen|stimmt nicht|remove|delete|that'?s wrong|not true)\b", re.I)
_CONFIRM = re.compile(r"^\W*(ja|jawohl|stimmt|genau|richtig|passt|yes|yep|correct|right|ok|okay)\b", re.I)


def classify(text: str) -> VoiceCommand:
    t = text.strip()
    if _REMOVE.search(t):                      # check remove first: "Das stimmt nicht" contains "stimmt"
        return VoiceCommand(action="remove")
    if _CONFIRM.search(t) and not re.search(r"\b(nein|no|nicht|aber|but)\b", t, re.I):
        return VoiceCommand(action="confirm")
    return VoiceCommand(action="correction", correction_text=t)
