"""
Idempotent MySQL 8.4 + SQLAlchemy reference-data seeder.

Rules:
- Natural-key matching only (preserves existing IDs and production-managed values).
- Never overwrites existing records; logs SKIP on exact natural-key match.
- Detects secondary unique/business-key collisions (e.g., same name with different slug/code)
  and reports CONFLICT without modifying existing rows.
- Supports dry_run=True (executes zero writes or rolls back cleanly).
"""
from __future__ import annotations

from typing import Iterable
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.category import PackageCategory
from app.models.group_tour import BadgeLabel, DepartureCity, Language, TourTag
from app.seeds.reference_data import (
    BADGE_LABELS_SEED,
    DEPARTURE_CITIES_SEED,
    LANGUAGES_SEED,
    PACKAGE_CATEGORIES_SEED,
    TOUR_TAGS_SEED,
)

ALL_SEED_TABLES = (
    "package_categories",
    "languages",
    "tour_tags",
    "badge_labels",
    "departure_cities",
)


def _seed_table(
    db: Session,
    model,
    rows: list[dict],
    natural_key: str,
    secondary_key: str | None = None,
    dry_run: bool = False,
) -> dict:
    report = {"inserted": [], "skipped": [], "conflicts": []}

    for row in rows:
        nk_val = row[natural_key]
        existing_by_nk = db.execute(
            select(model).where(getattr(model, natural_key) == nk_val)
        ).scalar_one_or_none()

        if existing_by_nk is not None:
            report["skipped"].append(
                {natural_key: nk_val, "existing_id": existing_by_nk.id, "reason": "already_exists"}
            )
            continue

        if secondary_key is not None:
            sec_val = row[secondary_key]
            existing_by_sec = db.execute(
                select(model).where(getattr(model, secondary_key) == sec_val)
            ).scalar_one_or_none()
            if existing_by_sec is not None:
                report["conflicts"].append(
                    {
                        natural_key: nk_val,
                        secondary_key: sec_val,
                        "existing_id": existing_by_sec.id,
                        "existing_natural_key": getattr(existing_by_sec, natural_key),
                        "reason": f"secondary_key_{secondary_key}_collision",
                    }
                )
                continue

        if not dry_run:
            db.add(model(**row))
            db.flush()

        report["inserted"].append({natural_key: nk_val})

    return report


def seed_reference_data(
    db: Session,
    dry_run: bool = False,
    tables: Iterable[str] | None = None,
) -> dict:
    """
    Seed missing master/reference records inside a single transaction.
    Rolls back automatically on any exception (and never commits in dry_run mode).
    """
    selected = list(tables) if tables else list(ALL_SEED_TABLES)
    unknown = [t for t in selected if t not in ALL_SEED_TABLES]
    if unknown:
        raise ValueError(f"Unknown seed table(s): {unknown}. Allowed: {ALL_SEED_TABLES}")

    summary = {"dry_run": dry_run, "tables": {}}

    table_specs = {
        "package_categories": (PackageCategory, PACKAGE_CATEGORIES_SEED, "slug", "name"),
        "languages": (Language, LANGUAGES_SEED, "code", "name"),
        "tour_tags": (TourTag, TOUR_TAGS_SEED, "slug", None),
        "badge_labels": (BadgeLabel, BADGE_LABELS_SEED, "key", None),
        "departure_cities": (DepartureCity, DEPARTURE_CITIES_SEED, "code", "name"),
    }

    try:
        for tname in selected:
            model, rows, nk, sec = table_specs[tname]
            summary["tables"][tname] = _seed_table(
                db, model, rows, natural_key=nk, secondary_key=sec, dry_run=dry_run
            )
        if dry_run:
            db.rollback()
        else:
            db.commit()
    except Exception:
        db.rollback()
        raise

    return summary
