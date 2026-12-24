"""
CLI for Phase 5 Controlled Local-to-Production Catalog Synchronization.

Dry-run is mandatory by default. Writing to a target DB requires --execute
(and --confirm-backup when targeting production).

Usage:
    # Dry run (local -> local parity preview, or local -> PROD_DATABASE_URL):
    python scripts/sync_catalog_to_production.py

    # Explicit write after verified mysqldump backup:
    python scripts/sync_catalog_to_production.py --execute --confirm-backup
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
from app.sync.catalog_sync import sync_catalog


def _mask_url(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or "unknown-host"
    port = f":{parsed.port}" if parsed.port else ""
    db = parsed.path.lstrip("/") or "unknown-db"
    return f"{parsed.scheme}://***:***@{host}{port}/{db}"


def _require_mysql(url: str, label: str) -> str:
    clean = (url or "").strip()
    if not clean:
        raise RuntimeError(f"{label} is not set.")
    if clean.startswith("sqlite"):
        raise RuntimeError(f"{label} must be MySQL 8.4 (mysql+pymysql://), SQLite is forbidden.")
    if not clean.startswith("mysql"):
        raise RuntimeError(f"{label} must be a MySQL URL.")
    return clean


def main() -> int:
    parser = argparse.ArgumentParser(description="Controlled Local -> Production Catalog Sync.")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Persist changes to target DB (default is mandatory --dry-run).",
    )
    parser.add_argument(
        "--confirm-backup",
        action="store_true",
        help="Required with --execute to confirm a verified mysqldump backup exists.",
    )
    parser.add_argument(
        "--target-url",
        default="",
        help="Optional target MySQL URL (defaults to PROD_DATABASE_URL).",
    )
    parser.add_argument(
        "--report-json",
        default="",
        help="Optional path to write full JSON sync report.",
    )
    args = parser.parse_args()

    dry_run = not args.execute
    if args.execute and not args.confirm_backup:
        print("[sync] ABORTED: --execute requires --confirm-backup.")
        return 1

    src_url = _require_mysql(get_settings().database_url, "DATABASE_URL (source)")
    raw_target = args.target_url or os.getenv("PROD_DATABASE_URL") or ""
    if not raw_target:
        print("[sync] BLOCKER: PROD_DATABASE_URL is not set. Pass PROD_DATABASE_URL or --target-url.")
        return 2
    tgt_url = _require_mysql(raw_target, "PROD_DATABASE_URL (target)")

    print(f"[sync] Source DB: {_mask_url(src_url)}")
    print(f"[sync] Target DB: {_mask_url(tgt_url)}")
    print(f"[sync] Mode: {'DRY-RUN (no writes)' if dry_run else 'EXECUTE (writes enabled)'}")

    src_engine = create_engine(src_url, pool_pre_ping=True)
    tgt_engine = create_engine(tgt_url, pool_pre_ping=True)

    with src_engine.connect() as sc, tgt_engine.connect() as tc:
        sc.execute(text("SELECT 1"))
        tc.execute(text("SELECT 1"))

    SrcSession = sessionmaker(bind=src_engine, autoflush=False, autocommit=False)
    TgtSession = sessionmaker(bind=tgt_engine, autoflush=False, autocommit=False)

    with SrcSession() as sdb, TgtSession() as tdb:
        report = sync_catalog(sdb, tdb, dry_run=dry_run)

    for tname, res in report["tables"].items():
        print(
            f"[sync] {tname}: INSERT={len(res['inserted'])} "
            f"SKIP={len(res['skipped'])} UPDATE={len(res['updated'])} CONFLICT={len(res['conflicts'])}"
        )
    print(
        f"[sync] Images checked={report['image_validation']['total_checked']} "
        f"cloudinary={report['image_validation']['valid_cloudinary']} "
        f"empty={report['image_validation']['empty']} "
        f"invalid={len(report['image_validation']['invalid'])}"
    )

    if args.report_json:
        with open(args.report_json, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, default=str)
        print(f"[sync] Wrote JSON report: {args.report_json}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
