from pathlib import Path
from typing import Literal

from pydantic import Field

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"
    # Mock mode works without any API key (canned keyword extraction + template explanation).
    mock_llm: bool = False
    # Conversational answers leave this process only after the local OPF guard.
    openai_api_key: str = ""
    interview_model: str = "gpt-4.1-mini"
    privacy_filter_checkpoint: str = ""
    privacy_filter_device: Literal["cpu", "cuda"] = "cpu"
    assessment_ttl_seconds: int = 1800
    assessment_max_sessions: int = 128
    speech_model_path: str = ""
    speech_device: Literal["cpu", "cuda"] = "cpu"
    speech_max_seconds: int = Field(default=90, ge=1, le=180)
    speech_max_bytes: int = Field(default=8 * 1024 * 1024, ge=1024, le=16 * 1024 * 1024)
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_model: str = "eleven_v4_turbo"
    demo_access_token: str = ""
    # Content-free timing/failure log (see app/debug_log.py); relative paths are from the repo root.
    debug_timing: bool = True
    debug_timing_console: bool = True
    debug_log_path: str = "logs/timing.jsonl"
    rules_dir: Path = REPO_ROOT / "rules"
    demo_dir: Path = REPO_ROOT / "demo"
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"

    @property
    def use_mock(self) -> bool:
        return self.mock_llm or not self.anthropic_api_key


settings = Settings()
