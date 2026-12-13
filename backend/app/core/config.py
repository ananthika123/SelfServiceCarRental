"""Application settings loaded safely from the project-root .env file."""

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

ROOT_DIR = Path(__file__).resolve().parents[3]
ROOT_ENV_PATH = ROOT_DIR / ".env"
BACKEND_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=ROOT_ENV_PATH)
if BACKEND_ENV_PATH.exists():
    load_dotenv(dotenv_path=BACKEND_ENV_PATH, override=True)


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings(BaseModel):
    """Typed backend runtime settings."""

    app_name: str = Field(
        default_factory=lambda: os.getenv(
            "APP_NAME",
            "Self-Service Car Pickup & Return Inspection API",
        )
    )
    app_env: str = Field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    app_version: str = "0.2.0"
    api_v1_prefix: str = "/api/v1"
    log_level: str = Field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))

    backend_host: str = Field(
        default_factory=lambda: os.getenv("BACKEND_HOST", "127.0.0.1")
    )
    backend_port: int = Field(
        default_factory=lambda: int(os.getenv("BACKEND_PORT", "8000"))
    )
    cors_origins: list[str] = Field(
        default_factory=lambda: _split_csv(
            os.getenv(
                "CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173,http://192.168.1.5:5173",
            )
        )
    )

    # Supabase (secrets read from environment, never logged or serialized)
    supabase_url: str = Field(default_factory=lambda: os.getenv("SUPABASE_URL", ""))
    supabase_key: str = Field(default_factory=lambda: os.getenv("SUPABASE_KEY", ""))
    supabase_storage_bucket: str = Field(
        default_factory=lambda: os.getenv(
            "SUPABASE_STORAGE_BUCKET", "inspection-photos"
        )
    )

    # Optional external integrations (graceful dev fallback when unset)
    redis_url: str = Field(default_factory=lambda: os.getenv("REDIS_URL", ""))
    upstash_redis_rest_url: str = Field(
        default_factory=lambda: os.getenv("UPSTASH_REDIS_REST_URL", "")
    )
    upstash_redis_rest_token: str = Field(
        default_factory=lambda: os.getenv("UPSTASH_REDIS_REST_TOKEN", "")
    )
    mongodb_uri: str = Field(default_factory=lambda: os.getenv("MONGODB_URI", ""))
    mongodb_db: str = Field(
        default_factory=lambda: os.getenv("MONGODB_DB", "self_service_car_rental")
    )
    rabbitmq_url: str = Field(default_factory=lambda: os.getenv("RABBITMQ_URL", ""))

    @property
    def is_supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_key)

    @property
    def is_redis_url_configured(self) -> bool:
        return bool(self.redis_url)

    @property
    def is_upstash_configured(self) -> bool:
        return bool(self.upstash_redis_rest_url and self.upstash_redis_rest_token)

    @property
    def is_mongodb_configured(self) -> bool:
        return bool(self.mongodb_uri)

    @property
    def is_rabbitmq_configured(self) -> bool:
        return bool(self.rabbitmq_url)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
