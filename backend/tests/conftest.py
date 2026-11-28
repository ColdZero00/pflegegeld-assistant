"""Shared test settings: no background work that would reach real models or providers."""
import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def _no_background_preparation(monkeypatch):
    # Startup warm-up and prompt pre-synthesis run real models/providers; tests opt in explicitly.
    monkeypatch.setattr(settings, "warmup_models", False)
    monkeypatch.setattr(settings, "speech_prewarm", False)
    monkeypatch.setattr(settings, "speech_cache_disk", False)
