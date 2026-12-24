"""
CLI for idempotent reference-data seeding (Phase 4).

Usage:
    python scripts/seed_reference_data.py --dry-run
    python scripts/seed_reference_data.py
    python scripts/seed_reference_data.py --tables package_categories,languages
"""
import argparse
import json
import os
import sys
from urllib.parse import urlparse

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)
os.chdir(BACKEND_DIR)

from app.config.settings import get_settings
from app.seeds.reference_seeder import ALL_SEED_TABLES, seed_reference_data


def _mask_url(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or "unknown-host"
    port = f":{parsed.port}" if parsed.port else ""
    db = parsed.path.lstrip("/") or "unknown-db"
    return f"{parsed.scheme}://***:***@{host}{port}/{db}"


def _resolve_mysql_url() -> str:
    url = (os.getenv("SEED_DATABASE_URL") or get_settings().database_url or "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL is not configured.")
    if url.startswith("sqlite"):
        raise RuntimeError("SQLite is not permitted. Use MySQL 8.4 (mysql+pymysql://).")
    if not url.startswith("mysql"):
        raise RuntimeError(f"Unsupported database dialect '{url.split(':', 1)[0]}'. Use mysql+pymysql://.")
    return url


def main() -> int:
    parser = argparse.ArgumentParser(description="Idempotent MySQL reference-data seeder.")
    parser.add_argument("--dry-run", action="store_true", help="Preview INSERT/SKIP/CONFLICT without committing.")
    parser.add_argument(
        "--tables",
        default="",
        help=f"Comma-separated subset of tables ({','.join(ALL_SEED_TABLES)}).",
    )
    args = parser.parse_args()

    tables = [t.strip() for t in args.tables.split(",") if t.strip()] or None
    url = _resolve_mysql_url()
    print(f"[seed] Target database: {_mask_url(url)} (dry_run={args.dry_run})")

    engine = create_engine(url, pool_pre_ping=True)
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))

    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with SessionLocal() as db:
        report = seed_reference_data(db, dry_run=args.dry_run, tables=tables)

    for tname, res in report["tables"].items():
        print(
            f"[seed] {tname}: INSERT={len(res['inserted'])} "
            f"SKIP={len(res['skipped'])} CONFLICT={len(res['conflicts'])}"
        )
        if res["conflicts"]:
            print(f"[seed]   CONFLICTS in {tname}: {json.dumps(res['conflicts'])}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
