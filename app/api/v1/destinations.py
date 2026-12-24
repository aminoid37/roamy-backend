from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_optional_user, require_permission
from app.database.session import get_db
from app.exceptions.errors import BadRequestError, ConflictError, NotFoundError
from app.models import Destination, Package, Region, User
from app.repositories.destination_repository import DestinationRepository
from app.schemas.destination import (
    DestinationDetail,
    DestinationIn,
    DestinationNode,
    DestinationSearchResult,
)
from app.utils.helpers import slugify
from app.utils.permissions import has_permission

router = APIRouter(prefix="/destinations", tags=["Destinations"])


@router.get("", response_model=list[DestinationNode])
def list_destinations(
    parent: str | None = Query(None, description="Parent destination slug"),
    parent_id: int | None = Query(None, description="Parent destination ID"),
    all: bool = Query(False, description="Return all destinations flat"),
    search: str | None = Query(None, description="Filter by name search"),
    status: str | None = Query(None, description="Filter by status (ACTIVE / INACTIVE)"),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user)
):
    """
    Public and Admin destination listing.
    When all=True or search is provided, returns all/matching destinations flat.
    When no parent/parent_id is specified (and all=False), returns root destinations (India, International, Cruises).
    Public callers only receive active destinations.
    """
    repo = DestinationRepository(db)
    all_stats = repo.get_stats_for_all()
    from app.services.public_departures_service import PublicDeparturesService
    dep_service = PublicDeparturesService(db)
    dep_counts = dep_service.get_upcoming_departures_counts_by_destination()
    is_staff = user and has_permission(user.role, "destination.manage")

    if all or search:
        dests = repo.get_all(parent_id=parent_id)
        if search:
            term = search.strip().lower()
            dests = [d for d in dests if term in d.name.lower() or term in (d.description or "").lower()]
        if status:
            dests = [d for d in dests if getattr(d, "status", "ACTIVE") == status]
        elif not is_staff:
            dests = [d for d in dests if d.is_active and getattr(d, "status", "ACTIVE") != "INACTIVE"]

        return [
            DestinationNode(
                id=d.id,
                parent_id=d.parent_id,
                type=d.type,
                name=d.name,
                slug=d.slug,
                image_url=d.image_url or "",
                description=d.description or "",
                sort_order=d.sort_order,
                is_active=d.is_active,
                status=getattr(d, "status", "ACTIVE") or "ACTIVE",
                is_coming_soon=bool(getattr(d, "is_coming_soon", False)),
                package_count=all_stats.get(d.id, (0, None))[0],
                upcoming_departures_count=dep_counts.get(d.id, 0),
                min_price=all_stats.get(d.id, (0, None))[1],
            )
            for d in dests
        ]

    resolved_parent_id = None
    if parent_id is not None:
        resolved_parent_id = parent_id
    elif parent:
        parent_node = repo.get_by_slug(parent)
        if not parent_node:
            raise NotFoundError(f"Parent destination '{parent}' not found")
        resolved_parent_id = parent_node.id

    children = repo.get_children(resolved_parent_id)
    if status:
        children = [c for c in children if getattr(c, "status", "ACTIVE") == status]
    elif not is_staff:
        children = [c for c in children if c.is_active and getattr(c, "status", "ACTIVE") != "INACTIVE"]

    result = []
    for d in children:
        cnt, min_p = all_stats.get(d.id, (0, None))
        result.append(
            DestinationNode(
                id=d.id,
                parent_id=d.parent_id,
                type=d.type,
                name=d.name,
                slug=d.slug,
                image_url=d.image_url or "",
                description=d.description or "",
                sort_order=d.sort_order,
                is_active=d.is_active,
                status=getattr(d, "status", "ACTIVE") or "ACTIVE",
                is_coming_soon=bool(getattr(d, "is_coming_soon", False)),
                package_count=cnt,
                upcoming_departures_count=dep_counts.get(d.id, 0),
                min_price=min_p,
            )
        )
    return result


@router.get("/admin/all", response_model=list[DestinationNode])
def list_all_destinations_admin(
    parent_id: int | None = Query(None, description="Filter by parent ID"),
    is_active: bool | None = Query(None, description="Filter by active status"),
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("destination.manage", "package.view"))
):
    """Admin-only: fetch destinations with optional active and parent filters."""
    repo = DestinationRepository(db)
    dests = repo.get_all(parent_id=parent_id, is_active=is_active)
    all_stats = repo.get_stats_for_all()

    return [
        DestinationNode(
            id=d.id,
            parent_id=d.parent_id,
            type=d.type,
            name=d.name,
            slug=d.slug,
            image_url=d.image_url or "",
            description=d.description or "",
            sort_order=d.sort_order,
            is_active=d.is_active,
            status=getattr(d, "status", "ACTIVE") or "ACTIVE",
            is_coming_soon=bool(getattr(d, "is_coming_soon", False)),
            package_count=all_stats.get(d.id, (0, None))[0],
            min_price=all_stats.get(d.id, (0, None))[1],
        )
        for d in dests
    ]


@router.get("/search", response_model=list[DestinationSearchResult])
def search_destinations(q: str = Query("", description="Search term"), db: Session = Depends(get_db)):
    repo = DestinationRepository(db)
    term = q.strip().lower()
    if not term:
        return []
    all_dests = repo.get_all_active()
    all_stats = repo.get_stats_for_all()

    results = []
    for d in all_dests:
        full_path = repo.build_path_string(d)
        if term in d.name.lower() or term in full_path.lower():
            cnt, min_p = all_stats.get(d.id, (0, None))
            results.append(
                DestinationSearchResult(
                    id=d.id,
                    name=d.name,
                    slug=d.slug,
                    type=d.type,
                    path=full_path,
                    image_url=d.image_url or "",
                    package_count=cnt,
                    min_price=min_p,
                )
            )
    return results


@router.get("/{identifier}", response_model=DestinationDetail)
def get_destination(identifier: str, db: Session = Depends(get_db)):
    """Retrieve destination details by slug or by numeric id."""
    repo = DestinationRepository(db)
    d = None
    if identifier.isdigit():
        d = repo.get(int(identifier))
    if not d:
        d = repo.get_by_slug(identifier)
    if not d:
        raise NotFoundError("Destination not found")

    all_stats = repo.get_stats_for_all()
    cnt, min_p = all_stats.get(d.id, (0, None))
    breadcrumbs = repo.get_breadcrumbs(d)

    children = repo.get_children(d.id)
    children_nodes = []
    for ch in children:
        c_cnt, c_min = all_stats.get(ch.id, (0, None))
        children_nodes.append(
            DestinationNode(
                id=ch.id,
                parent_id=ch.parent_id,
                type=ch.type,
                name=ch.name,
                slug=ch.slug,
                image_url=ch.image_url or "",
                description=ch.description or "",
                sort_order=ch.sort_order,
                is_active=ch.is_active,
                status=getattr(ch, "status", "ACTIVE") or "ACTIVE",
                is_coming_soon=bool(getattr(ch, "is_coming_soon", False)),
                package_count=c_cnt,
                min_price=c_min,
            )
        )

    return DestinationDetail(
        id=d.id,
        parent_id=d.parent_id,
        type=d.type,
        name=d.name,
        slug=d.slug,
        image_url=d.image_url or "",
        description=d.description or "",
        sort_order=d.sort_order,
        is_active=d.is_active,
        status=getattr(d, "status", "ACTIVE") or "ACTIVE",
        is_coming_soon=bool(getattr(d, "is_coming_soon", False)),
        package_count=cnt,
        min_price=min_p,
        breadcrumbs=breadcrumbs,
        children=children_nodes,
    )


@router.post("", response_model=DestinationNode, status_code=status.HTTP_201_CREATED)
def create_destination(
    data: DestinationIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("destination.manage"))
):
    repo = DestinationRepository(db)
    slug = slugify(data.slug or data.name)
    if not slug:
        raise BadRequestError("Destination name cannot be empty")
    if repo.get_by_slug(slug):
        raise ConflictError(f"Destination with slug '{slug}' already exists")

    if data.parent_id is not None:
        parent = repo.get(data.parent_id)
        if not parent:
            raise BadRequestError(f"Parent destination ID {data.parent_id} does not exist")

    payload = data.model_dump(exclude={"slug", "kind", "country", "best_months", "is_trending"})
    dest_obj = Destination(slug=slug, **payload)
    if data.kind == "international" and dest_obj.type == "city":
        dest_obj.type = "country"
    dest = repo.add(dest_obj)

    # Automatic Region sync: keep regions table synced when a region or zone destination is created
    if dest.type in ("region", "zone"):
        reg = db.query(Region).filter(Region.slug == dest.slug).first()
        if not reg:
            db.add(Region(
                destination_id=dest.parent_id or 1,
                name=dest.name,
                slug=dest.slug,
                description=dest.description or "",
                cover_image=dest.image_url or "",
                status=getattr(dest, "status", "ACTIVE") or "ACTIVE",
                display_order=dest.sort_order or 0,
            ))
            db.commit()

    return DestinationNode(
        id=dest.id,
        parent_id=dest.parent_id,
        type=dest.type,
        name=dest.name,
        slug=dest.slug,
        image_url=dest.image_url or "",
        description=dest.description or "",
        sort_order=dest.sort_order,
        is_active=dest.is_active,
        status=getattr(dest, "status", "ACTIVE") or "ACTIVE",
        is_coming_soon=bool(getattr(dest, "is_coming_soon", False)),
        package_count=0,
        min_price=None,
    )


@router.put("/{destination_id}", response_model=DestinationNode)
def update_destination(
    destination_id: int,
    data: DestinationIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("destination.manage"))
):
    repo = DestinationRepository(db)
    d = repo.get(destination_id)
    if not d:
        raise NotFoundError(f"Destination with ID {destination_id} not found")

    old_slug = d.slug
    if data.slug:
        new_slug = slugify(data.slug)
        existing = repo.get_by_slug(new_slug)
        if existing and existing.id != destination_id:
            raise ConflictError(f"Slug '{new_slug}' is already taken by another destination")
        d.slug = new_slug

    if data.parent_id is not None:
        if data.parent_id == destination_id:
            raise BadRequestError("A destination cannot be its own parent")
        parent = repo.get(data.parent_id)
        if not parent:
            raise BadRequestError(f"Parent destination ID {data.parent_id} does not exist")

    for k, v in data.model_dump(exclude={"slug", "kind", "country", "best_months", "is_trending"}).items():
        if hasattr(d, k):
            setattr(d, k, v)

    dest = repo.save(d)

    # Automatic Region sync: keep regions table synced when a region or zone destination is updated
    if dest.type in ("region", "zone"):
        reg = db.query(Region).filter((Region.slug == dest.slug) | (Region.slug == old_slug)).first()
        if reg:
            reg.destination_id = dest.parent_id or reg.destination_id
            reg.name = dest.name
            reg.slug = dest.slug
            reg.description = dest.description or ""
            reg.cover_image = dest.image_url or ""
            reg.status = getattr(dest, "status", "ACTIVE") or "ACTIVE"
            reg.display_order = dest.sort_order or 0
            db.commit()
        else:
            db.add(Region(
                destination_id=dest.parent_id or 1,
                name=dest.name,
                slug=dest.slug,
                description=dest.description or "",
                cover_image=dest.image_url or "",
                status=getattr(dest, "status", "ACTIVE") or "ACTIVE",
                display_order=dest.sort_order or 0,
            ))
            db.commit()

    all_stats = repo.get_stats_for_all()
    cnt, min_p = all_stats.get(dest.id, (0, None))
    return DestinationNode(
        id=dest.id,
        parent_id=dest.parent_id,
        type=dest.type,
        name=dest.name,
        slug=dest.slug,
        image_url=dest.image_url or "",
        description=dest.description or "",
        sort_order=dest.sort_order,
        is_active=dest.is_active,
        status=getattr(dest, "status", "ACTIVE") or "ACTIVE",
        is_coming_soon=bool(getattr(dest, "is_coming_soon", False)),
        package_count=cnt,
        min_price=min_p,
    )


@router.delete("/{destination_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_destination(
    destination_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("destination.manage"))
):
    repo = DestinationRepository(db)
    d = repo.get(destination_id)
    if not d:
        raise NotFoundError(f"Destination with ID {destination_id} not found")

    # Safe policy: Check if any packages are linked
    linked_packages_count = db.query(Package).filter(Package.destination_id == destination_id).count()
    if linked_packages_count > 0:
        raise BadRequestError(
            f"Cannot delete destination '{d.name}': {linked_packages_count} package(s) are currently associated with it. "
            "Please reassign or delete these packages first."
        )

    # Safe policy: Check if child destinations exist
    children_count = db.query(Destination).filter(Destination.parent_id == destination_id).count()
    if children_count > 0:
        raise BadRequestError(
            f"Cannot delete destination '{d.name}': it has {children_count} child destination(s). "
            "Please remove or reassign its children first."
        )

    # Safe policy: Check if regions exist (excluding self when destination is itself a region/zone)
    if d.type not in ("region", "zone"):
        regions_count = db.query(Region).filter(Region.destination_id == destination_id).count()
        if regions_count > 0:
            raise BadRequestError(
                f"Cannot delete destination '{d.name}': {regions_count} region(s) are currently associated with it. "
                "Please remove or reassign its regions first."
            )
    else:
        # If this destination represents a region, verify packages attached to the synced region
        matching_reg = db.query(Region).filter(Region.slug == d.slug).first()
        if matching_reg:
            pkg_reg_count = db.query(Package).filter(Package.region_id == matching_reg.id).count()
            if pkg_reg_count > 0:
                raise BadRequestError(
                    f"Cannot delete destination '{d.name}': {pkg_reg_count} package(s) are associated with its region. "
                    "Please reassign or delete these packages first."
                )

    # If deleting a region destination, remove matching synced region
    if d.type in ("region", "zone"):
        matching_reg = db.query(Region).filter(Region.slug == d.slug).first()
        if matching_reg:
            db.delete(matching_reg)
            db.commit()

    repo.delete(d)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
