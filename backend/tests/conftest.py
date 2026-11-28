"""Shared test settings: no background work that would reach real models or providers."""
import pytest

from app.config import settings
import app.conversation as conversation


@pytest.fixture(autouse=True)
def _no_background_preparation(monkeypatch, tmp_path):
    # Answer logs (opt-in) of test runs go to a temporary folder, never into the repository.
    monkeypatch.setattr(settings, "session_log", False)
    monkeypatch.setattr(settings, "session_log_dir", str(tmp_path / "sessions"))
    # The fast path is tested in test_fast_path.py; other tests exercise the big-model path.
    monkeypatch.setattr(settings, "fast_engine", False)

    # Startup warm-up and prompt pre-synthesis run real models/providers; tests opt in explicitly.
    monkeypatch.setattr(settings, "warmup_models", False)
    monkeypatch.setattr(settings, "speech_prepare", False)
    monkeypatch.setattr(settings, "speech_prewarm", False)
    monkeypatch.setattr(settings, "speech_cache_disk", False)
    monkeypatch.setattr(conversation, "_prepare_next_turn", lambda *_: None)
    with conversation._known_lock:
        conversation._known_filtered.clear()
