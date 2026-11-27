from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"
    # Mock mode works without any API key (canned keyword extraction + template explanation).
    mock_llm: bool = False
    rules_dir: Path = REPO_ROOT / "rules"
    demo_dir: Path = REPO_ROOT / "demo"
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"

    @property
    def use_mock(self) -> bool:
        return self.mock_llm or not self.anthropic_api_key


settings = Settings()
