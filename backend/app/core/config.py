"""Configuration centralisée (variables d'environnement / fichier .env)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_JWT_SECRET = "dev-only-jwt-secret-change-me-0123456789abcdef"
_DEV_PEPPER = "dev-only-otp-pepper-change-me-0123456789"
_DEV_FERNET_KEY = "nq1_5TIEruRma7gEsJp4KLEHAj-v26FJYZUibFx5Sk8="


class Settings(BaseSettings):
    # env_ignore_empty : une variable vide (ex. JWT_SECRET= copié depuis .env.example) garde la valeur par défaut
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True)

    app_name: str = "ESSIVIVI-Sarl API"
    environment: Literal["development", "test", "production"] = "development"
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(default_factory=list)

    # --- Base de données ---------------------------------------------------
    # Développement : SQLite. Production : URL Supabase (postgresql://...).
    database_url: str = "sqlite+aiosqlite:///./essivivi.db"
    # URL directe (port 5432 ou session pooler) réservée à Alembic. Optionnelle.
    migration_database_url: str | None = None
    # "transaction" = pooler Supabase port 6543 (désactive les prepared statements).
    db_pooler_mode: Literal["direct", "session", "transaction"] = "direct"
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_echo: bool = False

    # --- Sécurité ----------------------------------------------------------
    jwt_secret: str = _DEV_JWT_SECRET
    jwt_issuer: str = "essivivi-api"
    otp_pepper: str = _DEV_PEPPER
    totp_encryption_key: str = _DEV_FERNET_KEY
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    challenge_token_minutes: int = 5
    otp_ttl_minutes: int = 5
    otp_max_attempts: int = 5
    otp_resend_seconds: int = 30
    max_login_attempts: int = 5
    lockout_minutes: int = 15

    # --- Envoi des codes OTP (passerelle SMS HTTP générique) -----------------
    sms_gateway_url: str | None = None
    sms_gateway_token: str | None = None
    sms_sender_name: str = "ESSIVIVI"

    # --- Règles métier -----------------------------------------------------
    max_discount_percent: int = 5
    gps_max_distance_m: int = 300
    delivery_max_age_days: int = 7
    max_report_days: int = 366

    @model_validator(mode="after")
    def _check_production(self) -> "Settings":
        if self.environment == "production":
            weak = {
                "JWT_SECRET": self.jwt_secret == _DEV_JWT_SECRET,
                "OTP_PEPPER": self.otp_pepper == _DEV_PEPPER,
                "TOTP_ENCRYPTION_KEY": self.totp_encryption_key == _DEV_FERNET_KEY,
            }
            bad = [k for k, v in weak.items() if v]
            if bad:
                raise ValueError(f"Secrets par défaut interdits en production : {', '.join(bad)}")
            if len(self.jwt_secret) < 32:
                raise ValueError("JWT_SECRET doit contenir au moins 32 caractères")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
