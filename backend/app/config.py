from pathlib import Path
from typing import Literal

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
    rules_dir: Path = REPO_ROOT / "rules"
    demo_dir: Path = REPO_ROOT / "demo"
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"

    @property
    def use_mock(self) -> bool:
        return self.mock_llm or not self.anthropic_api_key


settings = Settings()
