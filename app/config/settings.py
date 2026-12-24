"""Application settings. Every value can be overridden from backend/.env"""
import os
from functools import lru_cache
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_DEFAULT_DB_PATH = os.path.join(_BACKEND_DIR, "roamy_vibes.db").replace("\\", "/")
_WEAK_SECRET_KEYS = {
    "",
    "change-this-secret-in-production",
    "changeme",
    "secret",
    "fallback-dev-key",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.path.join(_BACKEND_DIR, ".env"),
        extra="ignore"
    )

    app_name: str = "Roamy Vibes API"
    environment: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"

    # Database: configured via DATABASE_URL environment variable or fallback
    database_url: str = "mysql+pymysql://roamy_app:Admin%40123@127.0.0.1:3306/roamy_vibes"

    secret_key: str = ""
    previous_secret_keys: str = ""
    access_token_expire_minutes: int = 60 * 24
    cors_origins: str = "http://localhost:5173"

    # Optional first Super Admin, created at startup if it does not exist.
    superadmin_email: str = ""
    superadmin_password: str = ""

    # AI layer
    llm_provider: str = "mock"      # mock | gemini | openai | ollama
    llm_api_key: str = ""
    llm_model: str = ""
    vector_store: str = "memory"    # memory | chroma | pgvector | pinecone

    # Pricing (confirm tax rules with an accountant before launch)
    gst_percent: float = 5.0
    tcs_percent_international: float = 5.0
    advance_percent: int = 30

    # Group Tours & Departures (GA1 defaults)
    hold_hours: int = 24
    default_hold_hours: int = 24
    sales_cutoff_days: int = 3
    max_seats_per_hold: int = 9
    few_seats_threshold: int = 5
    seats_bar_amber_percent: int = 40
    seats_bar_red_percent: int = 20
    hide_past_days: int = 0

    # SMTP & Password Reset OTP
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_from_name: str = "Roamy Vibes"
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_timeout_seconds: int = 15

    otp_expire_minutes: int = 5
    otp_max_attempts: int = 5
    otp_resend_cooldown_seconds: int = 60
    reset_token_expire_minutes: int = 15
    otp_rate_limit_window_seconds: int = 900
    otp_rate_limit_max_requests: int = 5
    otp_verify_rate_limit_max_attempts: int = 10

    # Cloudinary Image Storage
    cloudinary_cloud_name: str = ""
    cloudinary_api_key: str = ""
    cloudinary_api_secret: str = ""

    # Automatic idempotent catalog seeding on startup (safe for Railway deploys)
    auto_seed_catalog: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def previous_secret_key_list(self) -> list[str]:
        return [k.strip() for k in self.previous_secret_keys.split(",") if k.strip()]

    @property
    def is_production(self) -> bool:
        return (self.environment or "").strip().lower() in {"production", "prod", "staging"}

    @property
    def has_strong_secret_key(self) -> bool:
        key = (self.secret_key or "").strip()
        return key not in _WEAK_SECRET_KEYS and len(key) >= 32

    @property
    def has_cloudinary_config(self) -> bool:
        return bool(
            (self.cloudinary_cloud_name or "").strip()
            and (self.cloudinary_api_key or "").strip()
            and (self.cloudinary_api_secret or "").strip()
        )

    @model_validator(mode="after")
    def validate_security_configuration(self):
        # Railway MySQL injects mysql:// or MYSQL_URL; normalize to mysql+pymysql://
        raw_url = (self.database_url or "").strip()
        if not raw_url:
            raw_url = (os.environ.get("MYSQL_URL") or "").strip()
        if raw_url.startswith("mysql://"):
            self.database_url = "mysql+pymysql://" + raw_url[len("mysql://"):]
        elif raw_url:
            self.database_url = raw_url

        if self.is_production and not self.has_strong_secret_key:
            raise ValueError(
                "SECRET_KEY must be set to a strong, persistent value (>= 32 characters) in production."
            )
        if self.is_production and (self.superadmin_password or "").strip() == "ChangeMe@12345":
            raise ValueError(
                "SUPERADMIN_PASSWORD must not use the default 'ChangeMe@12345' password in production."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
