from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    redis_url: str
    data_dir: Path = Path("/data")
    max_upload_mb: int = Field(default=200, gt=0)  # keep in step with nginx client_max_body_size

    jwt_secret: SecretStr = Field(min_length=32)
    jwt_expire_minutes: int = 60
    auth_required: bool = True  # false: no login, everyone who can reach the app is the admin

    # LLM explanations; without a key those steps are skipped, never failed
    anthropic_api_key: SecretStr | None = None
    llm_model: str = "claude-haiku-5-5"  # the plan's small model for narration
    llm_sql_model: str = "claude-sonnet-5-5"  # the plan's larger model for question -> SQL
    gemini_api_key: SecretStr | None = None  # used only when no Anthropic key is set
    gemini_model: str = "gemini-3.5-flash"
    llm_timeout_seconds: float = Field(default=60, gt=0)

    @field_validator("jwt_secret")
    @classmethod
    def not_the_example(cls, value: SecretStr) -> SecretStr:
        if "CHANGE_ME" in value.get_secret_value():
            raise ValueError("JWT_SECRET is still the example value: openssl rand -hex 32")
        return value

    # Only read by `python -m app.seed`
    admin_email: str | None = None
    admin_password: SecretStr | None = None

    # Public demo server: a shared read-only login shown on the sign-in page, and a nightly
    # reset (`python -m app.demo`) that wipes everything back to the analysed demo company
    demo_mode: bool = False
    demo_email: str | None = None
    demo_password: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
