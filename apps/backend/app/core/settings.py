from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ellory_env: str = "dev"
    log_level: str = "INFO"
    log_dir: Path = Path("/tmp/ellory-logs")

    async_database_url: str = Field(
        default="postgresql+psycopg://postgres:password@localhost:5432/ellory_v2"
    )
    sync_database_url: str = Field(
        default="postgresql+psycopg://postgres:password@localhost:5432/ellory_v2"
    )

    llm_model: str = "openai/gpt-4o-mini"
    # Builder does multi-turn tool conversations; reasoning models (e.g. xAI's
    # grok-4-*-reasoning-*) require /v1/responses instead of /v1/chat/completions
    # for tool results, which LiteLLM's default path doesn't use. Override the
    # Builder's model here with a non-reasoning variant when needed.
    builder_llm_model: str | None = None
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    context7_api_key: str | None = None

    workspace_root: Path = Path("./.ellory-workspaces")
    cors_origins: str = "http://localhost:3000"

    # GitHub integration (optional — all GitHub steps are no-ops if unset)
    github_token: str | None = None   # PAT with repo + project scopes
    github_owner: str | None = None   # GitHub username or org to create repos under

    # Graph settings
    max_decisions: int = 3
    enable_architect_interrupt: bool = False
    generate_timeout_s: float = 600.0  # 10 minutes; non-streaming endpoint only

    @model_validator(mode="after")
    def _resolve_paths(self) -> "Settings":
        self.workspace_root = self.workspace_root.resolve()
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
