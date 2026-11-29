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
    # Privacy filter before external AI services:
    #   "opf"      local OpenAI Privacy Filter model (2.7 GB, needs ~6 GB RAM)
    #   "nearai"   the same model at NEAR AI Cloud, inside an attested enclave (NEARAI_API_KEY)
    #   "patterns" no model: fixed patterns only (emails, phone, insurance and account numbers)
    privacy_filter: Literal["opf", "nearai", "patterns"] = "opf"
    nearai_api_key: str = ""
    nearai_privacy_timeout_seconds: float = 10.0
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

    # --- AI provider profiles (see docs/13-ai-profiles.md) ---------------------------
    # api    : chat OpenAI, speech-to-text OpenAI, voice ElevenLabs   (needs keys only)
    # hybrid : chat OpenAI, speech-to-text local Whisper, voice ElevenLabs
    # local  : chat local Ollama (Qwen), speech-to-text local Whisper, voice local Piper
    # Each *_PROVIDER below overrides the profile for that one component.
    ai_profile: Literal["api", "hybrid", "local"] = "hybrid"
    chat_provider: Literal["", "openai", "anthropic", "local"] = ""
    stt_provider: Literal["", "openai", "local"] = ""
    tts_provider: Literal["", "elevenlabs", "openai", "piper", "browser"] = ""
    anthropic_chat_model: str = "claude-sonnet-5-5"
    local_llm_base_url: str = "http://127.0.0.1:11434/v1"
    local_llm_model: str = "qwen3:8b"
    local_llm_timeout_seconds: int = Field(default=120, ge=5, le=600)
    openai_stt_model: str = "gpt-4o-mini-transcribe"
    openai_tts_model: str = "gpt-4o-mini-tts"
    openai_tts_voice: str = "alloy"
    piper_voice_de: str = ""
    piper_voice_en: str = ""

    # Content-free timing/failure log (see app/debug_log.py); relative paths are from the repo root.
    # Faster replies (app/speech_cache.py): synthesize as soon as a reply is known,
    # prepare fixed questions in the background, keep fixed prompts in .cache/speech.
    # Conversation style (docs/19-conversation-style.md). warm_replies keeps the model's
    # short empathetic sentence before every question; false = fixed questions only (fastest).
    warm_replies: bool = True
    # Model and voice switch in the debug panel (?debug=1); see app/model_switch.py.
    model_switch: bool = True
    # Fast answer analysis before the big model (app/fast_path.py, docs/20-fast-engine.md).
    fast_engine: bool = True
    fast_llm_model: str = "qwen3:1.7b"
    fast_llm_timeout_seconds: float = Field(default=8, ge=1, le=60)
    ollama_keep_alive: str = "30m"
    # Discussion content is never logged. Legacy SESSION_LOG settings are ignored.

    # The session FSM fixes the limit at one clarification for the whole activity.
    # Higher = more varied, natural wording. Applied to OpenAI and local models.
    chat_temperature: float = Field(default=0.7, ge=0, le=1.5)
    speech_prepare: bool = True
    speech_prewarm: bool = True
    speech_cache_disk: bool = True
    speech_cache_dir: str = ".cache/speech"
    # Load speech recognition and the privacy filter at startup, not on the first answer.
    warmup_models: bool = True
    debug_timing: bool = True
    debug_timing_console: bool = True
    debug_log_path: str = "logs/timing.jsonl"
    rules_dir: Path = REPO_ROOT / "rules"
    demo_dir: Path = REPO_ROOT / "demo"
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"

    @property
    def chat(self) -> str:
        return self.chat_provider or {"api": "openai", "hybrid": "openai", "local": "local"}[self.ai_profile]

    @property
    def stt(self) -> str:
        return self.stt_provider or {"api": "openai", "hybrid": "local", "local": "local"}[self.ai_profile]

    @property
    def tts(self) -> str:
        return self.tts_provider or {"api": "elevenlabs", "hybrid": "elevenlabs", "local": "piper"}[self.ai_profile]

    def is_external(self, component: str) -> bool:
        """True when user-derived text/audio for this component leaves the machine."""
        provider = {"chat": self.chat, "stt": self.stt, "tts": self.tts}[component]
        return provider not in ("local", "piper", "browser")

    @property
    def use_mock(self) -> bool:
        return self.mock_llm or not self.anthropic_api_key


settings = Settings()
