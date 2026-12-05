# Migrations (optional)

During development the tables are created automatically when the server starts
(`init_db()` in `app/database/session.py`), so no migration or seed files are needed.

Before going to production, add Alembic so schema changes are versioned:

    pip install alembic
    alembic init migrations
    alembic revision --autogenerate -m "initial"
    alembic upgrade head
