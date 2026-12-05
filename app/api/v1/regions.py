from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_optional_user, require_permission
from app.database.session import get_db
from app.exceptions.errors import BadRequestError, ConflictError, NotFoundError
from app.models import Destination, Package, Region, User
from app.repositories.region_repository import RegionRepository
from app.schemas.region import RegionIn, RegionOut
from app.utils.helpers import slugify
from app.utils.permissions import has_permission

router = APIRouter(prefix="/regions", tags=["Regions"])


@router.get("", response_model=list[RegionOut])
def list_regions(
    destination_id: int | None = Query(None, description="Filter by parent destination ID"),
    destination_slug: str | None = Query(None, description="Filter by parent destination slug"),
    status: str | None = Query(None, description="Filter by status (ACTIVE / INACTIVE)"),
    search: str | None = Query(None, description="Filter by search query"),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user)
):
    repo = RegionRepository(db)
    is_staff = user and has_permission(user.role, "destination.manage")
    effective_status = status if is_staff else (status or "ACTIVE")

    if destination_slug and destination_id is None:
        dest = db.query(Destination).filter(Destination.slug == destination_slug).first()
        if dest:
            destination_id = dest.id
    regions = repo.list(destination_id=destination_id, status=effective_status, search=search)
    pkg_stats = repo.get_package_stats()

    return [
        RegionOut(
            id=r.id,
            destination_id=r.destination_id,
            name=r.name,
            slug=r.slug,
            description=r.description or "",
            cover_image=r.cover_image or "",
            status=r.status or "ACTIVE",
            display_order=r.display_order,
            created_at=r.created_at,
            updated_at=r.updated_at,
            package_count=pkg_stats.get(r.id, (0, None))[0],
            min_price=pkg_stats.get(r.id, (0, None))[1]
        )
        for r in regions
    ]


@router.get("/{identifier}", response_model=RegionOut)
def get_region(identifier: str, db: Session = Depends(get_db)):
    repo = RegionRepository(db)
    r = None
    if identifier.isdigit():
        r = repo.get(int(identifier))
    if not r:
        r = repo.get_by_slug(identifier)
    if not r:
        raise NotFoundError("Region not found")

    pkg_stats = repo.get_package_stats()
    cnt, min_p = pkg_stats.get(r.id, (0, None))
    return RegionOut(
        id=r.id,
        destination_id=r.destination_id,
        name=r.name,
        slug=r.slug,
        description=r.description or "",
        cover_image=r.cover_image or "",
        status=r.status or "ACTIVE",
        display_order=r.display_order,
        created_at=r.created_at,
        updated_at=r.updated_at,
        package_count=cnt,
        min_price=min_p
    )


@router.post("", response_model=RegionOut, status_code=status.HTTP_201_CREATED)
def create_region(
    data: RegionIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("destination.manage"))
):
    repo = RegionRepository(db)
    slug = slugify(data.slug or data.name)
    if not slug:
        raise BadRequestError("Region name cannot be empty")
    if repo.get_by_slug(slug):
        raise ConflictError(f"Region with slug '{slug}' already exists")

    # Validate destination_id exists
    parent_dest = db.get(Destination, data.destination_id)
    if not parent_dest:
        raise BadRequestError(f"Destination with ID {data.destination_id} does not exist")

    payload = data.model_dump(exclude={"slug"})
    region = repo.add(Region(slug=slug, **payload))
    return RegionOut(
        id=region.id,
        destination_id=region.destination_id,
        name=region.name,
        slug=region.slug,
        description=region.description or "",
        cover_image=region.cover_image or "",
        status=region.status or "ACTIVE",
        display_order=region.display_order,
        created_at=region.created_at,
        updated_at=region.updated_at,
        package_count=0
    )


@router.put("/{region_id}", response_model=RegionOut)
def update_region(
    region_id: int,
    data: RegionIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("destination.manage"))
):
    repo = RegionRepository(db)
    r = repo.get(region_id)
    if not r:
        raise NotFoundError(f"Region with ID {region_id} not found")

    if data.slug:
        new_slug = slugify(data.slug)
        existing = repo.get_by_slug(new_slug)
        if existing and existing.id != region_id:
            raise ConflictError(f"Slug '{new_slug}' is already taken by another region")
        r.slug = new_slug

    if data.destination_id != r.destination_id:
        parent_dest = db.get(Destination, data.destination_id)
        if not parent_dest:
            raise BadRequestError(f"Destination with ID {data.destination_id} does not exist")

    for k, v in data.model_dump(exclude={"slug"}).items():
        setattr(r, k, v)

    saved = repo.save(r)
    pkg_counts = repo.get_package_counts()
    return RegionOut(
        id=saved.id,
        destination_id=saved.destination_id,
        name=saved.name,
        slug=saved.slug,
        description=saved.description or "",
        cover_image=saved.cover_image or "",
        status=saved.status or "ACTIVE",
        display_order=saved.display_order,
        created_at=saved.created_at,
        updated_at=saved.updated_at,
        package_count=pkg_counts.get(saved.id, 0)
    )


@router.delete("/{region_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_region(
    region_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("destination.manage"))
):
    repo = RegionRepository(db)
    r = repo.get(region_id)
    if not r:
        raise NotFoundError(f"Region with ID {region_id} not found")

    # Safe policy: check if packages are linked directly to this region
    linked_packages_count = db.query(Package).filter(Package.region_id == region_id).count()
    if linked_packages_count > 0:
        raise BadRequestError(
            f"Cannot delete region '{r.name}': {linked_packages_count} package(s) are currently associated with it. "
            "Please reassign or delete these packages first."
        )

    repo.delete(r)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
