"""
Phase 5 – Controlled Local-to-Production Catalog Synchronization Engine.

Syncs approved catalog & group-tour reference data in dependency order:
  1. package_categories (natural key: slug)
  2. languages (natural key: code)
  3. tour_tags (natural key: slug)
  4. badge_labels (natural key: key)
  5. departure_cities (natural key: code)
  6. destinations (topological parent-first; natural key: slug)
  7. regions (natural key: slug; maps destination_id)
  8. tour_leaders (natural key: email or lower(name))
  9. tour_leader_languages (composite: leader_id, language_id)
 10. packages (natural key: slug; maps destination_id, category_id, region_id)
 11. departures (natural key: (package_slug, start_date, departure_city); maps package_id, tour_leader_id, city_id)
 12. departure_tags (composite: departure_id, tag_id)

Never migrates users, bookings, payments, leads, seat_holds, audit_logs, or operational data.
Never overwrites existing production records blindly; preserves target IDs and builds
explicit source_id -> target_id FK maps.
"""
from __future__ import annotations

from collections import deque
from typing import Any
from urllib.parse import urlparse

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

SYNC_EXCLUDED_TABLES = (
    "users",
    "bookings",
    "payments",
    "leads",
    "lead_activities",
    "seat_holds",
    "audit_logs",
    "ai_receptionist_integrations",
    "ai_receptionist_sessions",
    "ai_receptionist_webhook_events",
    "package_events",
    "admin_notification_reads",
    "media_assets",
    "password_reset_otps",
    "refund_requests",
    "waitlists",
    "notify_requests",
    "group_requests",
    "message_logs",
)

CLOUDINARY_PREFIX = "https://res.cloudinary.com/"


def is_valid_cloudinary_url(url: str | None, *, allow_empty: bool = True) -> bool:
    u = (url or "").strip()
    if not u:
        return allow_empty
    if "/uploads/" in u or u.startswith("uploads/") or "unsplash.com" in u or "figma.com" in u:
        return False
    parsed = urlparse(u)
    return parsed.scheme == "https" and u.startswith(CLOUDINARY_PREFIX)


def _extract_pkg_nested_urls(pkg: Package) -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    for item in getattr(pkg, "gallery", None) or []:
        if isinstance(item, str):
            urls.append(("gallery", item))
        elif isinstance(item, dict) and item.get("url"):
            urls.append(("gallery", item["url"]))
    for day in getattr(pkg, "itinerary", None) or []:
        if isinstance(day, dict) and day.get("image"):
            urls.append(("itinerary", day["image"]))
    for place in getattr(pkg, "places", None) or []:
        if isinstance(place, dict):
            if place.get("image"):
                urls.append(("places", place["image"]))
            for g in place.get("gallery") or []:
                if isinstance(g, str):
                    urls.append(("places.gallery", g))
                elif isinstance(g, dict) and g.get("url"):
                    urls.append(("places.gallery", g["url"]))
    return urls


def validate_catalog_images(source_db: Session) -> dict[str, Any]:
    """Audit all source catalog image URLs for Cloudinary HTTPS compliance."""
    summary: dict[str, Any] = {
        "total_checked": 0,
        "valid_cloudinary": 0,
        "empty": 0,
        "invalid": [],
    }

    def _check(entity: str, key: str, url: str | None, *, allow_empty: bool = True) -> None:
        summary["total_checked"] += 1
        u = (url or "").strip()
        if not u:
            summary["empty"] += 1
            if not allow_empty:
                summary["invalid"].append({"entity": entity, "key": key, "url": u, "reason": "empty_required"})
            return
        if is_valid_cloudinary_url(u, allow_empty=allow_empty):
            summary["valid_cloudinary"] += 1
        else:
            summary["invalid"].append({"entity": entity, "key": key, "url": u, "reason": "non_cloudinary_or_local"})

    for d in source_db.execute(select(Destination)).scalars().all():
        _check("destination", d.slug, d.image_url, allow_empty=True)
    for r in source_db.execute(select(Region)).scalars().all():
        _check("region", r.slug, r.cover_image, allow_empty=True)
    for tl in source_db.execute(select(TourLeader)).scalars().all():
        _check("tour_leader", tl.email or tl.name, tl.photo, allow_empty=True)
    for p in source_db.execute(select(Package)).scalars().all():
        _check("package.cover_image", p.slug, p.cover_image, allow_empty=False)
        for field, u in _extract_pkg_nested_urls(p):
            _check(f"package.{field}", p.slug, u, allow_empty=True)

    return summary


def _topological_destinations(dests: list[Destination]) -> list[Destination]:
    """Order destinations parent-first so parent_id always resolves before children."""
    by_id = {d.id: d for d in dests}
    children: dict[int | None, list[Destination]] = {}
    for d in dests:
        pid = d.parent_id if d.parent_id in by_id else None
        children.setdefault(pid, []).append(d)

    ordered: list[Destination] = []
    queue: deque[Destination] = deque(sorted(children.get(None, []), key=lambda x: (x.sort_order or 0, x.id)))
    seen: set[int] = set()
    while queue:
        node = queue.popleft()
        if node.id in seen:
            continue
        seen.add(node.id)
        ordered.append(node)
        for ch in sorted(children.get(node.id, []), key=lambda x: (x.sort_order or 0, x.id)):
            queue.append(ch)
    for d in dests:
        if d.id not in seen:
            ordered.append(d)
    return ordered


def _empty_table_report() -> dict[str, Any]:
    return {"inserted": [], "skipped": [], "updated": [], "conflicts": []}


def sync_catalog(
    source_db: Session,
    target_db: Session,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """
    Synchronize approved catalog & reference data from source_db to target_db.
    In dry_run=True, computes all INSERT/SKIP/UPDATE/CONFLICT counts and FK mappings
    and rolls back target_db without persisting any writes.
    """
    image_audit = validate_catalog_images(source_db)
    report: dict[str, Any] = {
        "dry_run": dry_run,
        "tables": {},
        "fk_mappings": {},
        "image_validation": image_audit,
        "excluded_tables": list(SYNC_EXCLUDED_TABLES),
    }

    id_maps: dict[str, dict[int, int]] = {
        "package_categories": {},
        "languages": {},
        "tour_tags": {},
        "badge_labels": {},
        "departure_cities": {},
        "destinations": {},
        "regions": {},
        "tour_leaders": {},
        "packages": {},
        "departures": {},
    }

    # Simulated target ID allocator for dry_run when target rows don't exist yet
    sim_id_seq = -1

    def next_sim_id() -> int:
        nonlocal sim_id_seq
        val = sim_id_seq
        sim_id_seq -= 1
        return val

    try:
        # 1. Simple natural-key reference tables
        def _sync_simple(tname: str, model, nk: str, cols: list[str], sec_key: str | None = None) -> None:
            rep = _empty_table_report()
            src_rows = source_db.execute(select(model).order_by(model.id)).scalars().all()
            for src in src_rows:
                nk_val = getattr(src, nk)
                tgt = target_db.execute(select(model).where(getattr(model, nk) == nk_val)).scalar_one_or_none()
                if tgt is not None:
                    id_maps[tname][src.id] = tgt.id
                    rep["skipped"].append({nk: nk_val, "source_id": src.id, "target_id": tgt.id})
                    continue
                if sec_key:
                    sec_val = getattr(src, sec_key)
                    conflict_tgt = target_db.execute(
                        select(model).where(getattr(model, sec_key) == sec_val)
                    ).scalar_one_or_none()
                    if conflict_tgt is not None:
                        rep["conflicts"].append(
                            {
                                nk: nk_val,
                                sec_key: sec_val,
                                "existing_target_id": conflict_tgt.id,
                                "reason": f"secondary_key_{sec_key}_collision",
                            }
                        )
                        continue
                if not dry_run:
                    payload = {c: getattr(src, c) for c in cols}
                    obj = model(**payload)
                    target_db.add(obj)
                    target_db.flush()
                    tgt_id = obj.id
                else:
                    tgt_id = next_sim_id()
                id_maps[tname][src.id] = tgt_id
                rep["inserted"].append({nk: nk_val, "source_id": src.id, "target_id": tgt_id})
            report["tables"][tname] = rep

        _sync_simple(
            "package_categories",
            PackageCategory,
            "slug",
            ["name", "slug", "description", "status", "display_order"],
            sec_key="name",
        )
        _sync_simple(
            "languages",
            Language,
            "code",
            ["code", "name", "native_name", "active", "sort_order"],
            sec_key="name",
        )
        _sync_simple(
            "tour_tags",
            TourTag,
            "slug",
            ["slug", "labels", "colour", "icon", "show_in_filter", "show_as_badge", "sort_order", "active"],
        )
        _sync_simple(
            "badge_labels",
            BadgeLabel,
            "key",
            ["key", "labels", "colour", "enabled"],
        )
        _sync_simple(
            "departure_cities",
            DepartureCity,
            "code",
            ["name", "state", "code", "active", "sort_order"],
            sec_key="name",
        )

        # 2. Destinations (topological parent-first; preserve valid target Cloudinary URLs)
        dest_rep = _empty_table_report()
        src_dests = _topological_destinations(source_db.execute(select(Destination)).scalars().all())
        for src in src_dests:
            tgt = target_db.execute(select(Destination).where(Destination.slug == src.slug)).scalar_one_or_none()
            mapped_parent = id_maps["destinations"].get(src.parent_id) if src.parent_id else None
            if src.parent_id and mapped_parent is None:
                dest_rep["conflicts"].append(
                    {"slug": src.slug, "source_parent_id": src.parent_id, "reason": "missing_parent_destination"}
                )
                continue

            if tgt is not None:
                id_maps["destinations"][src.id] = tgt.id
                # Only repair target image_url if target is missing/invalid AND source has valid Cloudinary URL
                if not is_valid_cloudinary_url(tgt.image_url, allow_empty=False) and is_valid_cloudinary_url(
                    src.image_url, allow_empty=False
                ):
                    if not dry_run:
                        tgt.image_url = src.image_url
                        target_db.flush()
                    dest_rep["updated"].append(
                        {"slug": src.slug, "target_id": tgt.id, "reason": "repaired_non_cloudinary_image_url"}
                    )
                else:
                    dest_rep["skipped"].append({"slug": src.slug, "source_id": src.id, "target_id": tgt.id})
                continue

            safe_img = src.image_url if is_valid_cloudinary_url(src.image_url, allow_empty=True) else ""
            if src.image_url and not is_valid_cloudinary_url(src.image_url, allow_empty=True):
                dest_rep["conflicts"].append(
                    {"slug": src.slug, "url": src.image_url, "reason": "invalid_non_cloudinary_image_url"}
                )
                continue

            if not dry_run:
                obj = Destination(
                    parent_id=mapped_parent,
                    type=src.type,
                    name=src.name,
                    slug=src.slug,
                    image_url=safe_img,
                    description=src.description,
                    sort_order=src.sort_order,
                    is_active=src.is_active,
                    status=src.status,
                    is_coming_soon=src.is_coming_soon,
                )
                target_db.add(obj)
                target_db.flush()
                tgt_id = obj.id
            else:
                tgt_id = next_sim_id()
            id_maps["destinations"][src.id] = tgt_id
            dest_rep["inserted"].append({"slug": src.slug, "source_id": src.id, "target_id": tgt_id})
        report["tables"]["destinations"] = dest_rep

        # 3. Regions (maps destination_id)
        reg_rep = _empty_table_report()
        for src in source_db.execute(select(Region).order_by(Region.id)).scalars().all():
            tgt = target_db.execute(select(Region).where(Region.slug == src.slug)).scalar_one_or_none()
            if tgt is not None:
                id_maps["regions"][src.id] = tgt.id
                reg_rep["skipped"].append({"slug": src.slug, "source_id": src.id, "target_id": tgt.id})
                continue
            mapped_dest = id_maps["destinations"].get(src.destination_id) if src.destination_id else None
            if src.destination_id and mapped_dest is None:
                reg_rep["conflicts"].append(
                    {"slug": src.slug, "source_destination_id": src.destination_id, "reason": "missing_destination_fk"}
                )
                continue
            if src.cover_image and not is_valid_cloudinary_url(src.cover_image, allow_empty=True):
                reg_rep["conflicts"].append(
                    {"slug": src.slug, "url": src.cover_image, "reason": "invalid_non_cloudinary_image_url"}
                )
                continue
            if not dry_run:
                obj = Region(
                    destination_id=mapped_dest,
                    name=src.name,
                    slug=src.slug,
                    description=src.description,
                    cover_image=src.cover_image or "",
                    status=src.status,
                    display_order=src.display_order,
                )
                target_db.add(obj)
                target_db.flush()
                tgt_id = obj.id
            else:
                tgt_id = next_sim_id()
            id_maps["regions"][src.id] = tgt_id
            reg_rep["inserted"].append({"slug": src.slug, "source_id": src.id, "target_id": tgt_id})
        report["tables"]["regions"] = reg_rep

        # 4. Tour Leaders (natural key: email if present else normalized name)
        tl_rep = _empty_table_report()
        for src in source_db.execute(select(TourLeader).order_by(TourLeader.id)).scalars().all():
            if src.email:
                tgt = target_db.execute(select(TourLeader).where(TourLeader.email == src.email)).scalar_one_or_none()
            else:
                tgt = target_db.execute(select(TourLeader).where(TourLeader.name == src.name)).scalar_one_or_none()
            nk_label = src.email or src.name
            if tgt is not None:
                id_maps["tour_leaders"][src.id] = tgt.id
                tl_rep["skipped"].append({"key": nk_label, "source_id": src.id, "target_id": tgt.id})
                continue
            if src.photo and not is_valid_cloudinary_url(src.photo, allow_empty=True):
                tl_rep["conflicts"].append(
                    {"key": nk_label, "url": src.photo, "reason": "invalid_non_cloudinary_image_url"}
                )
                continue
            if not dry_run:
                obj = TourLeader(
                    name=src.name,
                    photo=src.photo,
                    languages=src.languages,
                    bio=src.bio,
                    phone=src.phone,
                    email=src.email,
                    experience_years=src.experience_years,
                    rating=src.rating,
                    active=src.active,
                )
                target_db.add(obj)
                target_db.flush()
                tgt_id = obj.id
            else:
                tgt_id = next_sim_id()
            id_maps["tour_leaders"][src.id] = tgt_id
            tl_rep["inserted"].append({"key": nk_label, "source_id": src.id, "target_id": tgt_id})
        report["tables"]["tour_leaders"] = tl_rep

        # 5. Tour Leader Languages (composite FK)
        tll_rep = _empty_table_report()
        for row in source_db.execute(select(tour_leader_languages)).all():
            tgt_leader = id_maps["tour_leaders"].get(row.leader_id)
            tgt_lang = id_maps["languages"].get(row.language_id)
            if tgt_leader is None or tgt_lang is None:
                tll_rep["conflicts"].append(
                    {"source_leader_id": row.leader_id, "source_language_id": row.language_id, "reason": "missing_fk"}
                )
                continue
            exists = (
                None
                if tgt_leader < 0 or tgt_lang < 0
                else target_db.execute(
                    select(tour_leader_languages).where(
                        tour_leader_languages.c.leader_id == tgt_leader,
                        tour_leader_languages.c.language_id == tgt_lang,
                    )
                ).first()
            )
            if exists is not None:
                tll_rep["skipped"].append({"leader_id": tgt_leader, "language_id": tgt_lang})
                continue
            if not dry_run:
                target_db.execute(
                    tour_leader_languages.insert().values(leader_id=tgt_leader, language_id=tgt_lang)
                )
            tll_rep["inserted"].append({"leader_id": tgt_leader, "language_id": tgt_lang})
        report["tables"]["tour_leader_languages"] = tll_rep

        # 6. Packages (natural key: slug; maps destination_id, category_id, region_id)
        pkg_rep = _empty_table_report()
        for src in source_db.execute(select(Package).order_by(Package.id)).scalars().all():
            tgt = target_db.execute(select(Package).where(Package.slug == src.slug)).scalar_one_or_none()
            if tgt is not None:
                id_maps["packages"][src.id] = tgt.id
                pkg_rep["skipped"].append({"slug": src.slug, "source_id": src.id, "target_id": tgt.id})
                continue

            mapped_dest = id_maps["destinations"].get(src.destination_id) if src.destination_id else None
            mapped_cat = id_maps["package_categories"].get(src.category_id) if src.category_id else None
            mapped_reg = id_maps["regions"].get(src.region_id) if src.region_id else None

            if (src.destination_id and mapped_dest is None) or (src.category_id and mapped_cat is None) or (
                src.region_id and mapped_reg is None
            ):
                pkg_rep["conflicts"].append(
                    {
                        "slug": src.slug,
                        "source_destination_id": src.destination_id,
                        "source_category_id": src.category_id,
                        "source_region_id": src.region_id,
                        "reason": "missing_parent_fk",
                    }
                )
                continue

            bad_imgs = [
                (f, u)
                for f, u in [("cover_image", src.cover_image), *_extract_pkg_nested_urls(src)]
                if u and not is_valid_cloudinary_url(u, allow_empty=True)
            ]
            if bad_imgs:
                pkg_rep["conflicts"].append(
                    {"slug": src.slug, "invalid_images": bad_imgs, "reason": "invalid_non_cloudinary_image_url"}
                )
                continue

            if not dry_run:
                pkg_payload = {
                    c.name: getattr(src, c.name)
                    for c in Package.__table__.columns
                    if c.name not in ("id", "created_at", "updated_at")
                }
                pkg_payload["category_id"] = mapped_cat
                pkg_payload["region_id"] = mapped_reg
                pkg_payload["destination_id"] = mapped_dest
                obj = Package(**pkg_payload)
                target_db.add(obj)
                target_db.flush()
                tgt_id = obj.id
            else:
                tgt_id = next_sim_id()
            id_maps["packages"][src.id] = tgt_id
            pkg_rep["inserted"].append({"slug": src.slug, "source_id": src.id, "target_id": tgt_id})
        report["tables"]["packages"] = pkg_rep

        # 7. Departures (natural key: (package_slug, start_date, departure_city))
        dep_rep = _empty_table_report()
        for src in source_db.execute(select(Departure).order_by(Departure.id)).scalars().all():
            mapped_pkg = id_maps["packages"].get(src.package_id)
            if mapped_pkg is None:
                dep_rep["conflicts"].append(
                    {"source_id": src.id, "source_package_id": src.package_id, "reason": "missing_package_fk"}
                )
                continue

            mapped_leader = id_maps["tour_leaders"].get(src.tour_leader_id) if src.tour_leader_id else None
            if src.tour_leader_id and mapped_leader is None:
                dep_rep["conflicts"].append(
                    {"source_id": src.id, "source_tour_leader_id": src.tour_leader_id, "reason": "missing_leader_fk"}
                )
                continue

            mapped_city = id_maps["departure_cities"].get(src.city_id) if src.city_id else None
            if src.city_id and mapped_city is None:
                dep_rep["conflicts"].append(
                    {"source_id": src.id, "source_city_id": src.city_id, "reason": "missing_city_fk"}
                )
                continue

            tgt = (
                None
                if mapped_pkg < 0
                else target_db.execute(
                    select(Departure).where(
                        Departure.package_id == mapped_pkg,
                        Departure.start_date == src.start_date,
                        Departure.departure_city == src.departure_city,
                    )
                ).scalar_one_or_none()
            )
            nk_desc = f"pkg={mapped_pkg}:{src.start_date}:{src.departure_city}"
            if tgt is not None:
                id_maps["departures"][src.id] = tgt.id
                dep_rep["skipped"].append({"key": nk_desc, "source_id": src.id, "target_id": tgt.id})
                continue

            if not dry_run:
                obj = Departure(
                    package_id=mapped_pkg,
                    city_id=mapped_city,
                    start_date=src.start_date,
                    end_date=src.end_date,
                    departure_city=src.departure_city,
                    capacity=src.capacity,
                    booked=src.booked,
                    blocked_seats=src.blocked_seats,
                    blocked_reason=src.blocked_reason,
                    min_group_size=src.min_group_size,
                    price_override=src.price_override,
                    price=src.price,
                    early_bird_price=src.early_bird_price,
                    early_bird_until=src.early_bird_until,
                    price_by_room=src.price_by_room,
                    tags=src.tags,
                    tour_leader_id=mapped_leader,
                    transport_mode=src.transport_mode,
                    flight_included=src.flight_included,
                    pickup_point=src.pickup_point,
                    pickup_time=src.pickup_time,
                    internal_notes=src.internal_notes,
                    notes=src.notes,
                    featured=src.featured,
                    hidden=src.hidden,
                    sales_closed=src.sales_closed,
                    is_active=src.is_active,
                    status=src.status,
                )
                target_db.add(obj)
                target_db.flush()
                tgt_id = obj.id
            else:
                tgt_id = next_sim_id()
            id_maps["departures"][src.id] = tgt_id
            dep_rep["inserted"].append({"key": nk_desc, "source_id": src.id, "target_id": tgt_id})
        report["tables"]["departures"] = dep_rep

        # 8. Departure Tags (composite FK)
        dt_rep = _empty_table_report()
        for row in source_db.execute(select(departure_tags)).all():
            tgt_dep = id_maps["departures"].get(row.departure_id)
            tgt_tag = id_maps["tour_tags"].get(row.tag_id)
            if tgt_dep is None or tgt_tag is None:
                dt_rep["conflicts"].append(
                    {"source_departure_id": row.departure_id, "source_tag_id": row.tag_id, "reason": "missing_fk"}
                )
                continue
            exists = (
                None
                if tgt_dep < 0 or tgt_tag < 0
                else target_db.execute(
                    select(departure_tags).where(
                        departure_tags.c.departure_id == tgt_dep,
                        departure_tags.c.tag_id == tgt_tag,
                    )
                ).first()
            )
            if exists is not None:
                dt_rep["skipped"].append({"departure_id": tgt_dep, "tag_id": tgt_tag})
                continue
            if not dry_run:
                target_db.execute(departure_tags.insert().values(departure_id=tgt_dep, tag_id=tgt_tag))
            dt_rep["inserted"].append({"departure_id": tgt_dep, "tag_id": tgt_tag})
        report["tables"]["departure_tags"] = dt_rep

        report["fk_mappings"] = {k: len(v) for k, v in id_maps.items()}

        if dry_run:
            target_db.rollback()
        else:
            target_db.commit()
    except Exception:
        target_db.rollback()
        raise

    return report
