"""Application configuration loaded exclusively from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Centralized typed configuration for MemoryGuard Healthcare."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = Field(default="MemoryGuard Healthcare")
    app_env: str = Field(default="development")
    debug: bool = Field(default=False)
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    # Database (MySQL 8+ default)
    database_url: str = Field(
        default="mysql+pymysql://memoryguard_user:CHANGE_ME_DB_PASSWORD@localhost:3306/memoryguard_db"
    )
    mysql_host: str = Field(default="localhost")
    mysql_port: int = Field(default=3306)
    mysql_user: str = Field(default="memoryguard_user")
    mysql_password: str = Field(default="")
    mysql_database: str = Field(default="memoryguard_db")
    db_echo: bool = Field(default=False)

    # Authentication & JWT
    jwt_secret_key: str = Field(default="")
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=30)
    refresh_token_expire_days: int = Field(default=7)

    # MemoryGuard Encryption
    memoryguard_encryption_key: str = Field(default="")

    # LLM Provider Configuration
    llm_provider: str = Field(default="openai_compatible")
    llm_api_key: str = Field(default="")
    llm_model: str = Field(default="gpt-4o-mini")
    llm_base_url: str = Field(default="https://api.openai.com/v1")
    llm_timeout_seconds: float = Field(default=60.0)
    llm_temperature: float = Field(default=0.2)
    llm_dev_mode: bool = Field(default=False)

    # OCR & Document Storage
    tesseract_cmd: str = Field(default="")
    storage_dir: str = Field(default=str(PROJECT_ROOT / "storage"))
    max_upload_size_mb: int = Field(default=10)

    # Privacy & NLP
    privacy_policy_path: str = Field(
        default=str(PROJECT_ROOT / "backend" / "config" / "privacy_policies.json")
    )
    spacy_model: str = Field(default="en_core_web_sm")
    default_memory_ttl_days: int = Field(default=30)
    temporary_memory_ttl_hours: int = Field(default=24)
    rate_limit_requests_per_minute: int = Field(default=60)

    @field_validator("cors_origins")
    @classmethod
    def _strip_cors(cls, value: str) -> str:
        return value.strip()

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def storage_path(self) -> Path:
        path = Path(self.storage_dir)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def policy_file_path(self) -> Path:
        path = Path(self.privacy_policy_path)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path

    def validate_runtime_secrets(self) -> None:
        """Verify mandatory cryptographic secrets are configured before serving requests."""
        if not self.jwt_secret_key or self.jwt_secret_key.startswith("CHANGE_ME"):
            raise RuntimeError(
                "JWT_SECRET_KEY is not configured. Set a strong secret in .env or environment."
            )
        if not self.memoryguard_encryption_key or self.memoryguard_encryption_key.startswith("CHANGE_ME"):
            raise RuntimeError(
                "MEMORYGUARD_ENCRYPTION_KEY is not configured. Generate a Fernet key and set it in .env."
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear settings cache (used after env changes in tests)."""
    get_settings.cache_clear()
