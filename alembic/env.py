from logging.config import fileConfig
import os
import sys

from alembic import context
from sqlalchemy import engine_from_config, pool, text

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.config.settings import get_settings
from app import models  # noqa: F401 - register all SQLAlchemy models
from app.models.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

ADVISORY_LOCK_NAME = "roamy_vibes_alembic_lock"
ADVISORY_LOCK_TIMEOUT_SECONDS = 60


def _resolve_mysql_url() -> str:
    url = (os.getenv("ALEMBIC_DATABASE_URL") or get_settings().database_url or "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL is empty. MySQL 8.4 + PyMySQL URL is required.")
    if url.startswith("sqlite"):
        raise RuntimeError("SQLite is not permitted for Alembic migrations. Use mysql+pymysql://.")
    if not url.startswith("mysql"):
        raise RuntimeError(f"Unsupported database dialect '{url.split(':', 1)[0]}'. Use mysql+pymysql://.")
    return url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = _resolve_mysql_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode with a MySQL advisory lock."""
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _resolve_mysql_url()

    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect().execution_options(isolation_level="AUTOCOMMIT") as lock_conn:
        acquired = lock_conn.execute(
            text("SELECT GET_LOCK(:name, :timeout)"),
            {"name": ADVISORY_LOCK_NAME, "timeout": ADVISORY_LOCK_TIMEOUT_SECONDS},
        ).scalar()
        if acquired != 1:
            raise RuntimeError(
                f"Could not acquire MySQL advisory lock '{ADVISORY_LOCK_NAME}' "
                f"within {ADVISORY_LOCK_TIMEOUT_SECONDS}s."
            )

        try:
            with connectable.connect() as connection:
                context.configure(
                    connection=connection,
                    target_metadata=target_metadata,
                    compare_type=True,
                )
                with context.begin_transaction():
                    context.run_migrations()
                connection.commit()
        finally:
            try:
                lock_conn.execute(
                    text("SELECT RELEASE_LOCK(:name)"),
                    {"name": ADVISORY_LOCK_NAME},
                )
            except Exception:
                pass


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
