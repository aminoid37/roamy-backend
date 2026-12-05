"""Sanitized public preview endpoint for the Roamy Vibes `/` landing page."""
from datetime import date
import time
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_db
from app.models import Departure, Package
from app.models.enums import PackageStatus
from app.repositories.category_repository import CategoryRepository
from app.repositories.destination_repository import DestinationRepository
from app.repositories.package_repository import PackageRepository
from app.schemas.landing import (
    LandingPublicMetrics,
    LandingPublicResponse,
    PublicCategoryPreview,
    PublicDestinationPreview,
    PublicGroupTourPreview,
    PublicPackagePreview,
)
from app.services.departure_service import (
    compute_available_seats,
    compute_departure_status,
    get_active_holds_count,
    release_expired_holds,
)
from app.services.public_departures_service import PublicDeparturesService

router = APIRouter(prefix="/landing", tags=["Public Landing"])

_CACHE_TTL = 60.0
_public_cache: tuple[float, LandingPublicResponse] | None = None

_STATUS_LABELS = {
    "GUARANTEED": "Confirmed",
    "GUARANTEED_FEW_SEATS": "Few Seats Left",
    "FEW_SEATS": "Few Seats Left",
    "OPEN": "Open",
    "SOLD_OUT": "Waitlist",
    "WAITLIST": "Waitlist",
    "CLOSED": "Closed",
}


def _build_highlights_by_destination(
    dest_repo: DestinationRepository,
    destinations: list,
    published_packages: list[Package],
) -> dict[int, list[str]]:
    """Aggregate up to 4 unique public travel highlights per destination from published packages."""
    pkgs_by_dest: dict[int, list[Package]] = {}
    for pkg in published_packages:
        if pkg.destination_id:
            pkgs_by_dest.setdefault(pkg.destination_id, []).append(pkg)

    result: dict[int, list[str]] = {}
    for d in destinations:
        desc_ids = dest_repo.get_descendant_ids(d.id)
        bucket: list[str] = []
        for did in desc_ids:
            for pkg in pkgs_by_dest.get(did, []):
                for raw_hl in pkg.highlights or []:
                    hl = str(raw_hl).strip()
                    if hl and hl not in bucket and len(bucket) < 4:
                        bucket.append(hl)
                if len(bucket) < 4:
                    summary = (pkg.summary or "").strip()
                    item = f"{pkg.title} ({pkg.duration_days}D/{pkg.duration_nights}N){f' — {summary}' if summary else ''}"
                    if item not in bucket:
                        bucket.append(item)
        result[d.id] = bucket
    return result


def _resolve_showcase_image_url(
    dest,
    dest_repo: DestinationRepository,
    pkgs_by_dest: dict[int, list[Package]],
) -> str:
    """Prefer verified local uploaded media from the destination or its published packages."""
    raw = (dest.image_url or "").strip()
    if raw.startswith("/uploads/"):
        return raw

    for did in dest_repo.get_descendant_ids(dest.id):
        for pkg in pkgs_by_dest.get(did, []):
            cov = (pkg.cover_image or "").strip()
            if cov.startswith("/uploads/"):
                return cov

    for did in dest_repo.get_descendant_ids(dest.id):
        for pkg in pkgs_by_dest.get(did, []):
            cov = (pkg.cover_image or "").strip()
            if cov:
                return cov

    return raw


def _resolve_country_or_state(dest, dest_by_id: dict) -> str:
    """Resolve human-readable state or country hierarchy without leaking internal records."""
    parent = dest_by_id.get(dest.parent_id) if dest.parent_id else None
    grandparent = dest_by_id.get(parent.parent_id) if parent and parent.parent_id else None
    if parent and grandparent and grandparent.slug in ("india", "asia", "europe-region", "middle-east"):
        return f"{parent.name}, {grandparent.name if grandparent.slug == 'india' else dest.type.title()}".replace(", City", "")
    if parent and parent.slug not in ("international",):
        return parent.name
    return "India" if dest.kind == "domestic" else "International"


@router.get("/public", response_model=LandingPublicResponse)
def get_public_landing_preview(db: Session = Depends(get_db)):
    """
    Returns strictly public preview records for `/` landing page:
    - Published destination names, state/country context, images, summaries, highlights, and counts
    - Published package names, images, summaries, themes, and highlights (NO itinerary / private pricing)
    - Upcoming group tour previews (NO pricing / booking counts / PII)
    """
    global _public_cache
    now = time.monotonic()
    if _public_cache and (now - _public_cache[0]) < _CACHE_TTL:
        return _public_cache[1]

    dest_repo = DestinationRepository(db)
    all_stats = dest_repo.get_stats_for_all()
    dep_service = PublicDeparturesService(db)
    dep_counts = dep_service.get_upcoming_departures_counts_by_destination()

    raw_dests = [
        d
        for d in dest_repo.get_all_active()
        if getattr(d, "status", "ACTIVE") != "INACTIVE"
    ]
    dest_by_id = {d.id: d for d in raw_dests}

    pkg_repo = PackageRepository(db)
    all_published = pkg_repo.published()
    pkgs_by_dest: dict[int, list[Package]] = {}
    for pkg in all_published:
        if pkg.destination_id:
            pkgs_by_dest.setdefault(pkg.destination_id, []).append(pkg)

    # Filter out abstract root/zone containers for discovery cards while preserving leaf countries/cities/states
    showcase_candidates = [
        d
        for d in raw_dests
        if d.type in ("city", "country", "state") and d.slug not in ("india", "international")
    ]
    dest_highlights = _build_highlights_by_destination(dest_repo, showcase_candidates, all_published)
    resolved_images = {
        d.id: _resolve_showcase_image_url(d, dest_repo, pkgs_by_dest)
        for d in showcase_candidates
    }
    # Prioritize leaf destinations (city/country) with published packages & local uploaded images first
    showcase_candidates.sort(
        key=lambda d: (
            1 if d.type in ("city", "country") else 0,
            1 if all_stats.get(d.id, (0, None))[0] > 0 else 0,
            1 if resolved_images.get(d.id, "").startswith("/uploads/") else 0,
            1 if bool(resolved_images.get(d.id)) else 0,
            all_stats.get(d.id, (0, None))[0],
            -d.sort_order,
        ),
        reverse=True,
    )

    destinations = [
        PublicDestinationPreview(
            id=d.id,
            name=d.name,
            slug=d.slug,
            type=d.type,
            kind=d.kind,
            country_or_state=_resolve_country_or_state(d, dest_by_id),
            image_url=resolved_images.get(d.id, ""),
            description=(d.description or "")[:240],
            highlights=dest_highlights.get(d.id, []),
            is_coming_soon=bool(getattr(d, "is_coming_soon", False)),
            package_count=all_stats.get(d.id, (0, None))[0],
            upcoming_departures_count=dep_counts.get(d.id, 0),
        )
        for d in showcase_candidates
    ]

    cat_repo = CategoryRepository(db)
    cat_counts = cat_repo.get_package_counts()
    categories = [
        PublicCategoryPreview(
            id=c.id,
            name=c.name,
            slug=c.slug,
            description=(c.description or "")[:180],
            package_count=cat_counts.get(c.id, 0),
        )
        for c in cat_repo.list(status="ACTIVE")
    ]

    trending_first = sorted(
        all_published,
        key=lambda p: (bool(p.is_trending), bool(p.cover_image), p.rating or 0.0, p.id),
        reverse=True,
    )
    featured_packages = [
        PublicPackagePreview(
            id=p.id,
            title=p.title,
            slug=p.slug,
            category=p.category or "international",
            summary=(p.summary or "")[:240],
            cover_image=p.cover_image or "",
            duration_days=p.duration_days,
            duration_nights=p.duration_nights,
            themes=list(p.themes or [])[:4],
            highlights=[str(h) for h in (p.highlights or [])[:4]],
            destination_name=p.destination.name if p.destination else None,
            destination_slug=p.destination.slug if p.destination else None,
            is_trending=bool(p.is_trending),
        )
        for p in trending_first[:12]
    ]

    release_expired_holds(db)
    today = date.today()
    dep_stmt = (
        select(Departure)
        .join(Package, Departure.package_id == Package.id)
        .options(
            joinedload(Departure.package).joinedload(Package.destination),
            joinedload(Departure.tour_leader),
        )
        .where(
            Package.status == PackageStatus.PUBLISHED,
            Departure.is_active.is_(True),
            Departure.hidden.is_(False),
            Departure.status != "CANCELLED",
            Departure.start_date >= today,
        )
        .order_by(Departure.featured.desc(), Departure.start_date.asc())
    )
    raw_departures = list(db.scalars(dep_stmt).unique().all())

    upcoming_group_tours = []
    for dep in raw_departures[:8]:
        active_holds = get_active_holds_count(db, dep.id)
        avail = compute_available_seats(dep, active_holds)
        raw_status = compute_departure_status(dep, avail)
        pkg = dep.package
        upcoming_group_tours.append(
            PublicGroupTourPreview(
                departure_id=dep.id,
                package_title=pkg.title if pkg else "Group Tour",
                package_slug=pkg.slug if pkg else "",
                destination_name=pkg.destination.name if pkg and pkg.destination else None,
                departure_city=dep.departure_city or "Chennai",
                start_date=dep.start_date,
                end_date=dep.end_date,
                duration_days=pkg.duration_days if pkg else 5,
                status_label=_STATUS_LABELS.get(raw_status, "Open"),
                tour_leader_name=dep.tour_leader.name if dep.tour_leader else None,
                cover_image=pkg.cover_image if pkg else "",
                tags=list(dep.tags or [])[:3],
            )
        )

    payload = LandingPublicResponse(
        metrics=LandingPublicMetrics(
            published_destinations_count=len(destinations),
            published_packages_count=len(all_published),
            upcoming_group_tours_count=len(raw_departures),
        ),
        destinations=destinations,
        categories=categories,
        featured_packages=featured_packages,
        upcoming_group_tours=upcoming_group_tours,
    )
    _public_cache = (now, payload)
    return payload
