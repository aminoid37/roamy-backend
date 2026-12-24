"""Initial Roamy Vibes MySQL 8.4 baseline schema.

Revision ID: 0001_initial_baseline
Revises:
Create Date: 2026-12-23 10:35:00
"""
from typing import Sequence, Union

from alembic import op

from app import models  # noqa: F401 - register all SQLAlchemy models
from app.models.base import Base

revision: str = "0001_initial_baseline"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create missing baseline tables safely without dropping or altering existing data."""
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    """Never drop production baseline tables automatically."""
    raise RuntimeError(
        "Refusing destructive downgrade of 0001_initial_baseline. "
        "Restore from a verified mysqldump backup if rollback is required."
    )
