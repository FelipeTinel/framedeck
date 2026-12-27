"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the Frame Deck API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    database_url: str = "postgresql+psycopg://framedeck:framedeck@localhost:5432/framedeck"

    jwt_secret_key: str = "dev-insecure-secret-change-in-production-32b"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 14
    reset_token_expire_minutes: int = 15

    login_max_failures: int = 10
    login_lockout_minutes: int = 15

    bootstrap_secret: str = ""

    cookie_name: str = "rt"
    cookie_path: str = "/api/v1/auth"
    cookie_secure: bool = True

    allowed_origins: str = "http://localhost:5173"
    public_app_url: str = "http://localhost:5173"

    s3_endpoint_url: str = ""
    s3_region: str = "auto"
    s3_bucket: str = "framedeck"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    presign_put_expire_seconds: int = 900
    presign_get_expire_seconds: int = 3600

    max_file_size_bytes: int = 157286400

    @property
    def allowed_origins_list(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
