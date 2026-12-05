"""Application settings. Every value can be overridden from backend/.env"""
import os
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_DEFAULT_DB_PATH = os.path.join(_BACKEND_DIR, "roamy_vibes.db").replace("\\", "/")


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

    secret_key: str = "change-this-secret-in-production"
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

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
