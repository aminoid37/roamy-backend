"""
Strictly idempotent catalog seeder from version-controlled `catalog_fixture.json`.

Design guarantees:
- Zero TRUNCATE, zero DELETE, zero DROP, zero force resets.
- Resolves all foreign keys dynamically by natural key (slug / code / email).
- Preserves existing Railway records (e.g. the 77 existing destinations).
- Repairs missing or non-Cloudinary destination `image_url` (e.g. `slug='india'`)
  when the fixture provides a valid Cloudinary HTTPS URL.
- Validates all image URLs with `is_valid_cloudinary_url` before inserting.
"""
from __future__ import annotations

from datetime import date
import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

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
from app.sync.catalog_sync import is_valid_cloudinary_url

logger = logging.getLogger("roamy_vibes.catalog_seed")

DEFAULT_FIXTURE_PATH = Path(__file__).resolve().parent / "catalog_fixture.json"


def _parse_date(val: Any) -> date | None:
    if val is None or val == "":
        return None
    if isinstance(val, date):
        return val
    return date.fromisoformat(str(val))


def _extract_pkg_urls(pkg_data: dict[str, Any]) -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if pkg_data.get("cover_image"):
        urls.append(("cover_image", pkg_data["cover_image"]))
    for item in pkg_data.get("gallery") or []:
        if isinstance(item, str):
            urls.append(("gallery", item))
        elif isinstance(item, dict) and item.get("url"):
            urls.append(("gallery", item["url"]))
    for day in pkg_data.get("itinerary") or []:
        if isinstance(day, dict) and day.get("image"):
            urls.append(("itinerary", day["image"]))
    for place in pkg_data.get("places") or []:
        if isinstance(place, dict):
            if place.get("image"):
                urls.append(("places", place["image"]))
            for g in place.get("gallery") or []:
                if isinstance(g, str):
                    urls.append(("places.gallery", g))
                elif isinstance(g, dict) and g.get("url"):
                    urls.append(("places.gallery", g["url"]))
    return urls


def seed_catalog_from_fixture(
    db: Session,
    fixture_path: str | Path | None = None,
) -> dict[str, Any]:
    """
    Idempotently seed missing catalog records from `catalog_fixture.json`.
    Returns a summary dict of inserted/updated/skipped/conflicts per table.
    """
    path = Path(fixture_path) if fixture_path else DEFAULT_FIXTURE_PATH
    if not path.exists():
        raise FileNotFoundError(f"Catalog fixture not found: {path}")

    data = json.loads(path.read_text(encoding="utf-8"))

    summary: dict[str, Any] = {
        "fixture_path": str(path),
        "tables": {},
        "totals": {"inserted": 0, "updated": 0, "skipped": 0, "conflicts": 0},
    }

    def _rec(tname: str) -> dict[str, int]:
        return summary["tables"].setdefault(
            tname, {"inserted": 0, "updated": 0, "skipped": 0, "conflicts": 0}
        )

    def _bump(tname: str, action: str) -> None:
        _rec(tname)[action] += 1
        summary["totals"][action] += 1

    # Natural-key -> target DB primary key maps
    lang_ids: dict[str, int] = {}
    tag_ids: dict[str, int] = {}
    city_ids: dict[str, int] = {}
    cat_ids: dict[str, int] = {}
    dest_ids: dict[str, int] = {}
    reg_ids: dict[str, int] = {}
    leader_ids: dict[str, int] = {}
    pkg_ids: dict[str, int] = {}
    dep_ids: dict[tuple[str, date, str], int] = {}

    try:
        # 1. Languages (natural key: code)
        for item in data.get("languages", []):
            tgt = db.execute(select(Language).where(Language.code == item["code"])).scalar_one_or_none()
            if tgt is not None:
                lang_ids[item["code"]] = tgt.id
                _bump("languages", "skipped")
                continue
            conflict = db.execute(select(Language).where(Language.name == item["name"])).scalar_one_or_none()
            if conflict is not None:
                _bump("languages", "conflicts")
                continue
            obj = Language(**item)
            db.add(obj)
            db.flush()
            lang_ids[item["code"]] = obj.id
            _bump("languages", "inserted")

        # 2. Tour Tags (natural key: slug)
        for item in data.get("tour_tags", []):
            tgt = db.execute(select(TourTag).where(TourTag.slug == item["slug"])).scalar_one_or_none()
            if tgt is not None:
                tag_ids[item["slug"]] = tgt.id
                _bump("tour_tags", "skipped")
                continue
            obj = TourTag(**item)
            db.add(obj)
            db.flush()
            tag_ids[item["slug"]] = obj.id
            _bump("tour_tags", "inserted")

        # 3. Badge Labels (natural key: key)
        for item in data.get("badge_labels", []):
            tgt = db.execute(select(BadgeLabel).where(BadgeLabel.key == item["key"])).scalar_one_or_none()
            if tgt is not None:
                _bump("badge_labels", "skipped")
                continue
            db.add(BadgeLabel(**item))
            db.flush()
            _bump("badge_labels", "inserted")

        # 4. Departure Cities (natural key: code)
        for item in data.get("departure_cities", []):
            tgt = db.execute(select(DepartureCity).where(DepartureCity.code == item["code"])).scalar_one_or_none()
            if tgt is not None:
                city_ids[item["code"]] = tgt.id
                _bump("departure_cities", "skipped")
                continue
            conflict = db.execute(select(DepartureCity).where(DepartureCity.name == item["name"])).scalar_one_or_none()
            if conflict is not None:
                _bump("departure_cities", "conflicts")
                continue
            obj = DepartureCity(**item)
            db.add(obj)
            db.flush()
            city_ids[item["code"]] = obj.id
            _bump("departure_cities", "inserted")

        # 5. Package Categories (natural key: slug)
        for item in data.get("package_categories", []):
            tgt = db.execute(select(PackageCategory).where(PackageCategory.slug == item["slug"])).scalar_one_or_none()
            if tgt is not None:
                cat_ids[item["slug"]] = tgt.id
                _bump("package_categories", "skipped")
                continue
            conflict = db.execute(
                select(PackageCategory).where(PackageCategory.name == item["name"])
            ).scalar_one_or_none()
            if conflict is not None:
                _bump("package_categories", "conflicts")
                continue
            obj = PackageCategory(**item)
            db.add(obj)
            db.flush()
            cat_ids[item["slug"]] = obj.id
            _bump("package_categories", "inserted")

        # 6. Destinations (topological parent-first; natural key: slug)
        for item in data.get("destinations", []):
            slug = item["slug"]
            parent_slug = item.get("parent_slug")
            parent_id = dest_ids.get(parent_slug) if parent_slug else None
            if parent_slug and parent_id is None:
                parent_row = db.execute(
                    select(Destination).where(Destination.slug == parent_slug)
                ).scalar_one_or_none()
                if parent_row is not None:
                    parent_id = parent_row.id
                    dest_ids[parent_slug] = parent_id
                else:
                    _bump("destinations", "conflicts")
                    continue

            tgt = db.execute(select(Destination).where(Destination.slug == slug)).scalar_one_or_none()
            if tgt is not None:
                dest_ids[slug] = tgt.id
                if not is_valid_cloudinary_url(tgt.image_url, allow_empty=False) and is_valid_cloudinary_url(
                    item.get("image_url"), allow_empty=False
                ):
                    tgt.image_url = item["image_url"]
                    db.flush()
                    _bump("destinations", "updated")
                else:
                    _bump("destinations", "skipped")
                continue

            img_url = item.get("image_url") or ""
            if img_url and not is_valid_cloudinary_url(img_url, allow_empty=True):
                _bump("destinations", "conflicts")
                continue

            obj = Destination(
                parent_id=parent_id,
                type=item["type"],
                name=item["name"],
                slug=slug,
                image_url=img_url,
                description=item.get("description", ""),
                sort_order=item.get("sort_order", 0),
                is_active=item.get("is_active", True),
                status=item.get("status", "ACTIVE"),
                is_coming_soon=item.get("is_coming_soon", False),
            )
            db.add(obj)
            db.flush()
            dest_ids[slug] = obj.id
            _bump("destinations", "inserted")

        # 7. Regions (natural key: slug; resolves destination_slug)
        for item in data.get("regions", []):
            slug = item["slug"]
            tgt = db.execute(select(Region).where(Region.slug == slug)).scalar_one_or_none()
            if tgt is not None:
                reg_ids[slug] = tgt.id
                _bump("regions", "skipped")
                continue

            dest_slug = item.get("destination_slug")
            dest_id = dest_ids.get(dest_slug) if dest_slug else None
            if dest_slug and dest_id is None:
                _bump("regions", "conflicts")
                continue

            cover_img = item.get("cover_image") or ""
            if cover_img and not is_valid_cloudinary_url(cover_img, allow_empty=True):
                _bump("regions", "conflicts")
                continue

            obj = Region(
                destination_id=dest_id,
                name=item["name"],
                slug=slug,
                description=item.get("description", ""),
                cover_image=cover_img,
                status=item.get("status", "ACTIVE"),
                display_order=item.get("display_order", 0),
            )
            db.add(obj)
            db.flush()
            reg_ids[slug] = obj.id
            _bump("regions", "inserted")

        # 8. Tour Leaders (natural key: email if set else name)
        for item in data.get("tour_leaders", []):
            nk = item.get("natural_key") or item.get("email") or item["name"]
            if item.get("email"):
                tgt = db.execute(select(TourLeader).where(TourLeader.email == item["email"])).scalar_one_or_none()
            else:
                tgt = db.execute(select(TourLeader).where(TourLeader.name == item["name"])).scalar_one_or_none()
            if tgt is not None:
                leader_ids[nk] = tgt.id
                _bump("tour_leaders", "skipped")
                continue

            photo = item.get("photo") or ""
            if photo and not is_valid_cloudinary_url(photo, allow_empty=True):
                _bump("tour_leaders", "conflicts")
                continue

            obj = TourLeader(
                name=item["name"],
                photo=photo,
                languages=item.get("languages"),
                bio=item.get("bio", ""),
                phone=item.get("phone", ""),
                email=item.get("email", ""),
                experience_years=item.get("experience_years", 0),
                rating=item.get("rating", 5.0),
                active=item.get("active", True),
            )
            db.add(obj)
            db.flush()
            leader_ids[nk] = obj.id
            _bump("tour_leaders", "inserted")

        # 9. Tour Leader Languages (composite natural key)
        for item in data.get("tour_leader_languages", []):
            lid = leader_ids.get(item["leader_key"])
            lang_id = lang_ids.get(item["language_code"])
            if lid is None or lang_id is None:
                _bump("tour_leader_languages", "conflicts")
                continue
            exists = db.execute(
                select(tour_leader_languages).where(
                    tour_leader_languages.c.leader_id == lid,
                    tour_leader_languages.c.language_id == lang_id,
                )
            ).first()
            if exists is not None:
                _bump("tour_leader_languages", "skipped")
                continue
            db.execute(tour_leader_languages.insert().values(leader_id=lid, language_id=lang_id))
            _bump("tour_leader_languages", "inserted")

        # 10. Packages (natural key: slug)
        valid_pkg_cols = {c.name for c in Package.__table__.columns} - {
            "id",
            "category_id",
            "region_id",
            "destination_id",
            "created_at",
            "updated_at",
        }
        for item in data.get("packages", []):
            slug = item["slug"]
            tgt = db.execute(select(Package).where(Package.slug == slug)).scalar_one_or_none()
            if tgt is not None:
                pkg_ids[slug] = tgt.id
                _bump("packages", "skipped")
                continue

            cat_slug = item.get("category_slug")
            reg_slug = item.get("region_slug")
            dest_slug = item.get("destination_slug")

            cat_id = cat_ids.get(cat_slug) if cat_slug else None
            reg_id = reg_ids.get(reg_slug) if reg_slug else None
            dest_id = dest_ids.get(dest_slug) if dest_slug else None

            if (cat_slug and cat_id is None) or (reg_slug and reg_id is None) or (dest_slug and dest_id is None):
                _bump("packages", "conflicts")
                continue

            bad_imgs = [
                (f, u)
                for f, u in _extract_pkg_urls(item)
                if u and not is_valid_cloudinary_url(u, allow_empty=True)
            ]
            if bad_imgs or not is_valid_cloudinary_url(item.get("cover_image"), allow_empty=False):
                _bump("packages", "conflicts")
                continue

            payload = {k: item[k] for k in valid_pkg_cols if k in item}
            payload["category_id"] = cat_id
            payload["region_id"] = reg_id
            payload["destination_id"] = dest_id

            obj = Package(**payload)
            db.add(obj)
            db.flush()
            pkg_ids[slug] = obj.id
            _bump("packages", "inserted")

        # 11. Departures (natural key: (package_slug, start_date, departure_city))
        for item in data.get("departures", []):
            pkg_slug = item["package_slug"]
            pkg_id = pkg_ids.get(pkg_slug)
            if pkg_id is None:
                _bump("departures", "conflicts")
                continue

            city_code = item.get("city_code")
            city_id = city_ids.get(city_code) if city_code else None
            if city_code and city_id is None:
                _bump("departures", "conflicts")
                continue

            leader_key = item.get("tour_leader_key")
            leader_id = leader_ids.get(leader_key) if leader_key else None
            if leader_key and leader_id is None:
                _bump("departures", "conflicts")
                continue

            start_dt = _parse_date(item["start_date"])
            end_dt = _parse_date(item["end_date"])
            dep_city = item.get("departure_city", "")

            tgt = db.execute(
                select(Departure).where(
                    Departure.package_id == pkg_id,
                    Departure.start_date == start_dt,
                    Departure.departure_city == dep_city,
                )
            ).scalar_one_or_none()
            nk_tuple = (pkg_slug, start_dt, dep_city)
            if tgt is not None:
                dep_ids[nk_tuple] = tgt.id
                _bump("departures", "skipped")
                continue

            obj = Departure(
                package_id=pkg_id,
                city_id=city_id,
                tour_leader_id=leader_id,
                start_date=start_dt,
                end_date=end_dt,
                departure_city=dep_city,
                capacity=item.get("capacity", 20),
                booked=item.get("booked", 0),
                blocked_seats=item.get("blocked_seats", 0),
                blocked_reason=item.get("blocked_reason", ""),
                min_group_size=item.get("min_group_size", 10),
                price_override=item.get("price_override"),
                price=item.get("price", 0),
                early_bird_price=item.get("early_bird_price"),
                early_bird_until=_parse_date(item.get("early_bird_until")),
                price_by_room=item.get("price_by_room"),
                tags=item.get("tags"),
                transport_mode=item.get("transport_mode", "flight"),
                flight_included=item.get("flight_included", False),
                pickup_point=item.get("pickup_point", ""),
                pickup_time=item.get("pickup_time", ""),
                internal_notes=item.get("internal_notes", ""),
                notes=item.get("notes", ""),
                featured=item.get("featured", False),
                hidden=item.get("hidden", False),
                sales_closed=item.get("sales_closed", False),
                is_active=item.get("is_active", True),
                status=item.get("status", "OPEN"),
            )
            db.add(obj)
            db.flush()
            dep_ids[nk_tuple] = obj.id
            _bump("departures", "inserted")

        # 12. Departure Tags (composite natural key)
        for item in data.get("departure_tags", []):
            start_dt = _parse_date(item["start_date"])
            dep_id = dep_ids.get((item["package_slug"], start_dt, item.get("departure_city", "")))
            tag_id = tag_ids.get(item["tag_slug"])
            if dep_id is None or tag_id is None:
                _bump("departure_tags", "conflicts")
                continue
            exists = db.execute(
                select(departure_tags).where(
                    departure_tags.c.departure_id == dep_id,
                    departure_tags.c.tag_id == tag_id,
                )
            ).first()
            if exists is not None:
                _bump("departure_tags", "skipped")
                continue
            db.execute(departure_tags.insert().values(departure_id=dep_id, tag_id=tag_id))
            _bump("departure_tags", "inserted")

        db.commit()
    except Exception:
        db.rollback()
        raise

    totals = summary["totals"]
    logger.info(
        "[catalog-seed] Complete: inserted=%d updated=%d skipped=%d conflicts=%d",
        totals["inserted"],
        totals["updated"],
        totals["skipped"],
        totals["conflicts"],
    )
    return summary
