"""Test DB connection without exposing credentials.
Runs SELECT 1 and prints dialect and result.
"""
import sys
from sqlalchemy import create_engine, text
from app.config.settings import get_settings

settings = get_settings()
# Build engine; this will use the DATABASE_URL from .env
engine = create_engine(settings.database_url)
# Get dialect name (e.g., 'mysql')
dialect = engine.dialect.name
try:
    with engine.connect() as conn:
        result = conn.execute(text('SELECT 1')).scalar()
    print(f'DIALECT: {dialect}')
    print(f'RESULT: {result}')
except Exception as e:
    print('ERROR:', e)
    sys.exit(1)
