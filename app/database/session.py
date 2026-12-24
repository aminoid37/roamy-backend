from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config.settings import get_settings

settings = get_settings()
_is_sqlite = settings.database_url.startswith("sqlite")
_args = {"check_same_thread": False} if _is_sqlite else {}
_engine_kwargs = {"connect_args": _args, "pool_pre_ping": True}
if not _is_sqlite:
    _engine_kwargs["pool_recycle"] = 3600
    _engine_kwargs["pool_size"] = 10
    _engine_kwargs["max_overflow"] = 20

engine = create_engine(settings.database_url, **_engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create every table automatically when the server starts."""
    from app import models  # noqa: F401  (registers all models)
    from app.models.base import Base

    Base.metadata.create_all(bind=engine)

    # Ensure incremental column additions on existing tables
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    if "ai_receptionist_webhook_events" in insp.get_table_names():
        uqs = {u["name"] for u in insp.get_unique_constraints("ai_receptionist_webhook_events")}
        if "uq_ai_webhooks_provider_event_id" not in uqs:
            with SessionLocal() as db:
                db.execute(
                    text(
                        "ALTER TABLE ai_receptionist_webhook_events "
                        "ADD CONSTRAINT uq_ai_webhooks_provider_event_id UNIQUE (provider_name, external_event_id)"
                    )
                )
                db.commit()
    if "waitlists" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("waitlists")}
        with SessionLocal() as db:
            if "notified_at" not in cols:
                db.execute(text("ALTER TABLE waitlists ADD COLUMN notified_at DATETIME NULL"))
            if "priority_expires_at" not in cols:
                db.execute(text("ALTER TABLE waitlists ADD COLUMN priority_expires_at DATETIME NULL"))
            db.commit()
