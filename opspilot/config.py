"""Application settings, read from environment variables and `.env`."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
ProviderName = Literal["replay", "ollama", "anthropic"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPSPILOT_", env_file=ROOT / ".env", extra="ignore", populate_by_name=True
    )

    provider: ProviderName = "replay"

    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5-coder:7b"
    ollama_num_ctx: int = Field(default=12288, ge=4096)

    anthropic_model: str = "claude-opus-5-6"
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    anthropic_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("ANTHROPIC_API_KEY", "anthropic_api_key")
    )

    embeddings: Literal["auto", "ollama", "lsa"] = "auto"
    embed_model: str = "nomic-embed-text"

    max_steps: int = Field(default=14, ge=3, le=50)
    tool_timeout_s: float = Field(default=10.0, gt=0)
    model_timeout_s: float = Field(default=240.0, gt=0)
    replay_delay_s: float = Field(default=0.9, ge=0)
    # Seconds of wall-clock time over which the 30 simulated post-fix minutes are revealed.
    recovery_reveal_s: float = Field(default=20.0, ge=0)

    # Public demo: replay only, one private session per visitor, and the limits below.
    public_demo: bool = False
    max_sessions: int = Field(default=20, ge=1)
    max_investigations: int = Field(default=5, ge=1)
    max_investigation_s: float = Field(default=90.0, gt=0)
    session_idle_s: float = Field(default=1800.0, gt=0)
    session_max_age_s: float = Field(default=14400.0, gt=0)

    api_port: int = 8000
    dashboard_port: int = 8501
    data_dir: Path = ROOT / "data"
    results_dir: Path = ROOT / "results"

    @model_validator(mode="after")
    def _lock_down_public_demo(self) -> Self:
        """Whatever the environment says, a public demo has no key and no live model."""
        if self.public_demo:
            self.provider = "replay"
            self.anthropic_api_key = None
            self.embeddings = "lsa"
        return self

    @property
    def has_anthropic_key(self) -> bool:
        key = self.anthropic_api_key
        return key is not None and bool(key.get_secret_value().strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()


def public_settings() -> Settings:
    """Settings of the hosted demo. `.env` is not read."""
    return Settings(_env_file=None, public_demo=True)  # type: ignore[call-arg]
