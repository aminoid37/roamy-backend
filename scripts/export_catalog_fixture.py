"""
Export verified local MySQL catalog data into a version-controlled JSON fixture
(`app/seeds/catalog_fixture.json`) using natural keys (slug/code) instead of
auto-increment IDs.

Never exports users, bookings, payments, leads, seat_holds, or secrets.
Validates all image URLs against Cloudinary HTTPS rules before writing.

Usage (from backend/):
    python scripts/export_catalog_fixture.py
"""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
import json
import os
from pathlib import Path
import sys
from typing import Any

from sqlalchemy import select

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.database.session import SessionLocal
from app.models.category import PackageCategory
from app.models.destination import Destination
from app.models.group_tour import (
    BadgeLabel,
    DepartureCity,
    Language,
    TourLeader,
    TourTag,
    departure_tags,
    tour_leader_languages,
)
from app.models.package import Departure, Package
from app.models.region import Region
from app.sync.catalog_sync import _topological_destinations, validate_catalog_images

FIXTURE_PATH = Path(BACKEND_DIR) / "app" / "seeds" / "catalog_fixture.json"


def _serialize_val(val: Any) -> Any:
    if isinstance(val, Enum):
        return val.value
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    return val


def export_catalog_fixture(output_path: Path = FIXTURE_PATH) -> dict[str, int]:
    with SessionLocal() as db:
        img_audit = validate_catalog_images(db)
        if img_audit["invalid"]:
            raise RuntimeError(f"Invalid non-Cloudinary images detected: {img_audit['invalid']}")

        categories = db.execute(select(PackageCategory).order_by(PackageCategory.id)).scalars().all()
        languages = db.execute(select(Language).order_by(Language.id)).scalars().all()
        tour_tags = db.execute(select(TourTag).order_by(TourTag.id)).scalars().all()
        badge_labels = db.execute(select(BadgeLabel).order_by(BadgeLabel.id)).scalars().all()
        departure_cities = db.execute(select(DepartureCity).order_by(DepartureCity.id)).scalars().all()
        destinations = _topological_destinations(db.execute(select(Destination)).scalars().all())
        regions = db.execute(select(Region).order_by(Region.id)).scalars().all()
        tour_leaders = db.execute(select(TourLeader).order_by(TourLeader.id)).scalars().all()
        packages = db.execute(select(Package).order_by(Package.id)).scalars().all()
        departures = db.execute(select(Departure).order_by(Departure.id)).scalars().all()

        dest_slug_by_id = {d.id: d.slug for d in destinations}
        cat_slug_by_id = {c.id: c.slug for c in categories}
        reg_slug_by_id = {r.id: r.slug for r in regions}
        lang_code_by_id = {l.id: l.code for l in languages}
        tag_slug_by_id = {t.id: t.slug for t in tour_tags}
        city_code_by_id = {c.id: c.code for c in departure_cities}
        leader_key_by_id = {tl.id: (tl.email or tl.name) for tl in tour_leaders}
        pkg_slug_by_id = {p.id: p.slug for p in packages}
        dep_nk_by_id = {
            d.id: {
                "package_slug": pkg_slug_by_id[d.package_id],
                "start_date": d.start_date.isoformat(),
                "departure_city": d.departure_city,
            }
            for d in departures
            if d.package_id in pkg_slug_by_id
        }

        tll_rows = db.execute(select(tour_leader_languages)).all()
        dt_rows = db.execute(select(departure_tags)).all()

        pkg_exclude = {"id", "category_id", "region_id", "destination_id", "created_at", "updated_at"}
        pkg_cols = [c.name for c in Package.__table__.columns if c.name not in pkg_exclude]

        fixture = {
            "schema_version": 1,
            "image_audit": img_audit,
            "languages": [
                {
                    "code": l.code,
                    "name": l.name,
                    "native_name": l.native_name,
                    "active": l.active,
                    "sort_order": l.sort_order,
                }
                for l in languages
            ],
            "tour_tags": [
                {
                    "slug": t.slug,
                    "labels": t.labels,
                    "colour": t.colour,
                    "icon": t.icon,
                    "show_in_filter": t.show_in_filter,
                    "show_as_badge": t.show_as_badge,
                    "sort_order": t.sort_order,
                    "active": t.active,
                }
                for t in tour_tags
            ],
            "badge_labels": [
                {
                    "key": b.key,
                    "labels": b.labels,
                    "colour": b.colour,
                    "enabled": b.enabled,
                }
                for b in badge_labels
            ],
            "departure_cities": [
                {
                    "name": c.name,
                    "state": c.state,
                    "code": c.code,
                    "active": c.active,
                    "sort_order": c.sort_order,
                }
                for c in departure_cities
            ],
            "package_categories": [
                {
                    "name": c.name,
                    "slug": c.slug,
                    "description": c.description,
                    "status": _serialize_val(c.status),
                    "display_order": c.display_order,
                }
                for c in categories
            ],
            "destinations": [
                {
                    "parent_slug": dest_slug_by_id.get(d.parent_id) if d.parent_id else None,
                    "type": d.type,
                    "name": d.name,
                    "slug": d.slug,
                    "image_url": d.image_url,
                    "description": d.description,
                    "sort_order": d.sort_order,
                    "is_active": d.is_active,
                    "status": _serialize_val(d.status),
                    "is_coming_soon": d.is_coming_soon,
                }
                for d in destinations
            ],
            "regions": [
                {
                    "destination_slug": dest_slug_by_id.get(r.destination_id) if r.destination_id else None,
                    "name": r.name,
                    "slug": r.slug,
                    "description": r.description,
                    "cover_image": r.cover_image,
                    "status": _serialize_val(r.status),
                    "display_order": r.display_order,
                }
                for r in regions
            ],
            "tour_leaders": [
                {
                    "natural_key": tl.email or tl.name,
                    "name": tl.name,
                    "photo": tl.photo,
                    "languages": tl.languages,
                    "bio": tl.bio,
                    "phone": tl.phone,
                    "email": tl.email,
                    "experience_years": tl.experience_years,
                    "rating": tl.rating,
                    "active": tl.active,
                }
                for tl in tour_leaders
            ],
            "tour_leader_languages": [
                {
                    "leader_key": leader_key_by_id[row.leader_id],
                    "language_code": lang_code_by_id[row.language_id],
                }
                for row in tll_rows
                if row.leader_id in leader_key_by_id and row.language_id in lang_code_by_id
            ],
            "packages": [
                {
                    **{col: _serialize_val(getattr(p, col)) for col in pkg_cols},
                    "category_slug": cat_slug_by_id.get(p.category_id) if p.category_id else None,
                    "region_slug": reg_slug_by_id.get(p.region_id) if p.region_id else None,
                    "destination_slug": dest_slug_by_id.get(p.destination_id) if p.destination_id else None,
                }
                for p in packages
            ],
            "departures": [
                {
                    "package_slug": pkg_slug_by_id[d.package_id],
                    "city_code": city_code_by_id.get(d.city_id) if d.city_id else None,
                    "tour_leader_key": leader_key_by_id.get(d.tour_leader_id) if d.tour_leader_id else None,
                    "start_date": _serialize_val(d.start_date),
                    "end_date": _serialize_val(d.end_date),
                    "departure_city": d.departure_city,
                    "capacity": d.capacity,
                    "booked": d.booked,
                    "blocked_seats": d.blocked_seats,
                    "blocked_reason": d.blocked_reason,
                    "min_group_size": d.min_group_size,
                    "price_override": d.price_override,
                    "price": d.price,
                    "early_bird_price": d.early_bird_price,
                    "early_bird_until": _serialize_val(d.early_bird_until),
                    "price_by_room": d.price_by_room,
                    "tags": d.tags,
                    "transport_mode": d.transport_mode,
                    "flight_included": d.flight_included,
                    "pickup_point": d.pickup_point,
                    "pickup_time": d.pickup_time,
                    "internal_notes": d.internal_notes,
                    "notes": d.notes,
                    "featured": d.featured,
                    "hidden": d.hidden,
                    "sales_closed": d.sales_closed,
                    "is_active": d.is_active,
                    "status": _serialize_val(d.status),
                }
                for d in departures
                if d.package_id in pkg_slug_by_id
            ],
            "departure_tags": [
                {
                    **dep_nk_by_id[row.departure_id],
                    "tag_slug": tag_slug_by_id[row.tag_id],
                }
                for row in dt_rows
                if row.departure_id in dep_nk_by_id and row.tag_id in tag_slug_by_id
            ],
        }

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        return {
            "languages": len(fixture["languages"]),
            "tour_tags": len(fixture["tour_tags"]),
            "badge_labels": len(fixture["badge_labels"]),
            "departure_cities": len(fixture["departure_cities"]),
            "package_categories": len(fixture["package_categories"]),
            "destinations": len(fixture["destinations"]),
            "regions": len(fixture["regions"]),
            "tour_leaders": len(fixture["tour_leaders"]),
            "tour_leader_languages": len(fixture["tour_leader_languages"]),
            "packages": len(fixture["packages"]),
            "departures": len(fixture["departures"]),
            "departure_tags": len(fixture["departure_tags"]),
        }


if __name__ == "__main__":
    counts = export_catalog_fixture()
    print("Exported catalog fixture to:", FIXTURE_PATH)
    for k, v in counts.items():
        print(f"  {k}: {v}")
