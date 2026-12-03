from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    redis_url: str
    data_dir: Path = Path("/data")

    jwt_secret: SecretStr = Field(min_length=32)
    jwt_expire_minutes: int = 60

    # Only read by `python -m app.seed`
    admin_email: str | None = None
    admin_password: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
