"""Centralized application configuration powered by Pydantic Settings.

All sensitive credentials, database connection URLs, and JWT secrets are loaded
exclusively from environment variables or a local ``.env`` file so no secrets
are ever hardcoded in source control.
"""

from functools import lru_cache
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime configuration validated during application startup."""

    # Ignore unknown environment variables so shared shell environments do not break startup
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application metadata and environment classification
    app_name: str = Field(default="StockSense", description="Human-readable platform name")
    app_env: str = Field(default="development", description="Runtime environment identifier")
    debug: bool = Field(default=False, description="Enable verbose development diagnostics")

    # Secret key must be overridden via environment variables in any deployed environment
    secret_key: str = Field(
        default="dev-only-insecure-secret-key-change-before-deployment-123456",
        min_length=16,
        description="Symmetric signing secret for JWT tokens",
    )

    # PostgreSQL is the primary database target; tests may override this with SQLite
    database_url: str = Field(
        default="postgresql+psycopg2://stocksense_user:change_me@localhost:5432/stocksense_db",
        description="SQLAlchemy database connection string",
    )
    db_pool_size: int = Field(default=10, ge=1, le=50)
    db_max_overflow: int = Field(default=20, ge=0, le=100)
    db_echo: bool = Field(default=False)

    # Authentication token parameters balancing session usability and security
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=60, ge=5, le=1440)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)

    # Cookie flags for SSR pages that authenticate via HttpOnly access cookies
    cookie_secure: bool = Field(default=False)
    cookie_samesite: str = Field(default="lax")

    # Forecasting thresholds that protect users from unreliable small-sample predictions
    forecast_default_horizon_days: int = Field(default=30, ge=7, le=180)
    forecast_min_history_points: int = Field(default=14, ge=7, le=365)
    forecast_safety_stock_factor: float = Field(default=1.15, ge=1.0, le=3.0)

    # Comma-separated CORS origin whitelist parsed into a list at validation time
    cors_origins: str = Field(default="http://localhost:8000,http://127.0.0.1:8000")

    @field_validator("cookie_samesite")
    @classmethod
    def validate_samesite(cls, value: str) -> str:
        """Restrict SameSite attribute to RFC-compliant cookie policies."""
        normalized = value.strip().lower()
        if normalized not in {"lax", "strict", "none"}:
            raise ValueError("COOKIE_SAMESITE must be one of: lax, strict, none")
        return normalized

    @property
    def cors_origins_list(self) -> List[str]:
        """Return parsed, non-empty CORS origin URLs for Starlette middleware."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_postgresql(self) -> bool:
        """Check whether the active database URL targets PostgreSQL."""
        return self.database_url.startswith("postgresql")

    @property
    def is_sqlite(self) -> bool:
        """Check whether the active database URL targets SQLite (used in tests)."""
        return self.database_url.startswith("sqlite")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a process-wide cached Settings instance to avoid reparsing ``.env``."""
    return Settings()
