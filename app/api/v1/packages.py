from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_optional_user, require_permission
from app.database.session import get_db
from app.exceptions.errors import NotFoundError
from app.models import PackageEvent, User
from app.models.enums import PackageStatus
from app.repositories.package_repository import PackageRepository
from app.schemas.common import Page
from app.schemas.package import DepartureIn, DepartureOut, PackageEventIn, PackageEventOut, PackageIn, PackageOut, PackageUpdate, QuoteIn, WizardIn
from app.services.package_service import PackageService
from app.utils.permissions import has_permission

router = APIRouter(prefix="/packages", tags=["Packages"])


@router.get("", response_model=Page[PackageOut])
def search_packages(
    q: str | None = None,
    category: str | None = None,
    category_id: int | None = None,
    destination: str | None = None,
    destination_id: int | None = None,
    region: str | None = None,
    region_id: int | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    days: int | None = None,
    theme: str | None = None,
    trending: bool | None = None,
    group_only: bool = False,
    has_departures: bool = False,
    status: str | None = None,
    sort: str = "popular",
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    # Only staff with package.view may view non-published packages.
    effective = PackageStatus.PUBLISHED
    if status and user and has_permission(user.role, "package.view"):
        effective = None if status == "ALL" else status

    dest_ids = None
    if destination:
        from app.repositories.destination_repository import DestinationRepository
        dest_repo = DestinationRepository(db)
        target_dest = dest_repo.get_by_slug(destination)
        if target_dest:
            dest_ids = dest_repo.get_descendant_ids(target_dest.id)
        else:
            dest_ids = set()

    if region and not region_id:
        from app.models.region import Region
        reg = db.query(Region).filter(Region.slug == region).first()
        if reg:
            region_id = reg.id
        else:
            # Region slug does not exist, filter should match none
            region_id = -1

    items, total = PackageRepository(db).search(
        q=q,
        category=category,
        category_id=category_id,
        destination_id=destination_id,
        destination_ids=dest_ids,
        region_id=region_id,
        min_price=min_price,
        max_price=max_price,
        days=days,
        theme=theme,
        trending=trending,
        group_only=group_only,
        has_departures=has_departures,
        status=effective,
        sort=sort,
        page=page,
        page_size=page_size
    )

    # Attach next_departure for published package cards
    from app.services.public_departures_service import PublicDeparturesService
    gt_service = PublicDeparturesService(db)
    for it in items:
        try:
            it.next_departure = gt_service.get_next_departure_for_package(it.id)
        except Exception:
            it.next_departure = None

    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/counts")
def counts(db: Session = Depends(get_db)):
    """Live counts for the homepage 'popular packages' section."""
    return PackageRepository(db).count_by_category()


@router.post("/wizard", summary="Find Your Perfect Holiday")
def wizard(data: WizardIn, db: Session = Depends(get_db)):
    return PackageService(db).recommend(data)


@router.get("/{identifier}", response_model=PackageOut)
def get_package(identifier: str, db: Session = Depends(get_db), user: User | None = Depends(get_optional_user)):
    """Retrieve package by slug or numeric ID."""
    repo = PackageRepository(db)
    pkg = None
    if identifier.isdigit():
        pkg = repo.get(int(identifier))
    if not pkg:
        pkg = repo.get_by_slug(identifier)

    if not pkg or (pkg.status != PackageStatus.PUBLISHED and not (user and has_permission(user.role, "package.view"))):
        raise NotFoundError("Package not found")

    from app.services.public_departures_service import PublicDeparturesService
    pkg.next_departure = PublicDeparturesService(db).get_next_departure_for_package(pkg.id)
    return pkg


@router.get("/{package_id}/departures", response_model=list[DepartureOut])
def departures(package_id: int, db: Session = Depends(get_db)):
    return PackageRepository(db).departures(package_id)


@router.post("/{package_id}/quote")
def quote(package_id: int, data: QuoteIn, db: Session = Depends(get_db)):
    return PackageService(db).quote(package_id, data)


@router.post("", response_model=PackageOut, status_code=201)
def create_package(data: PackageIn, db: Session = Depends(get_db), _: User = Depends(require_permission("package.create"))):
    return PackageService(db).create(data)


@router.put("/{package_id}", response_model=PackageOut)
def update_package(package_id: int, data: PackageUpdate, db: Session = Depends(get_db), _: User = Depends(require_permission("package.edit"))):
    return PackageService(db).update(package_id, data)


@router.delete("/{package_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_package(package_id: int, db: Session = Depends(get_db), _: User = Depends(require_permission("package.edit"))):
    PackageService(db).delete(package_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{package_id}/publish", response_model=PackageOut)
def publish(package_id: int, db: Session = Depends(get_db), _: User = Depends(require_permission("package.publish"))):
    return PackageService(db).set_status(package_id, PackageStatus.PUBLISHED)


@router.post("/{package_id}/unpublish", response_model=PackageOut)
def unpublish(package_id: int, db: Session = Depends(get_db), _: User = Depends(require_permission("package.publish"))):
    return PackageService(db).set_status(package_id, PackageStatus.UNPUBLISHED)


@router.patch("/{package_id}/status", response_model=PackageOut)
def patch_status(
    package_id: int,
    status_val: str = Query(..., alias="status", description="New status (PUBLISHED, UNPUBLISHED, DRAFT, ARCHIVED)"),
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("package.publish", "package.edit"))
):
    return PackageService(db).set_status(package_id, status_val)


@router.post("/{package_id}/departures", response_model=DepartureOut, status_code=201)
def add_departure(package_id: int, data: DepartureIn, db: Session = Depends(get_db), _: User = Depends(require_permission("inventory.manage"))):
    return PackageService(db).add_departure(package_id, data)


@router.post("/{package_id}/events", response_model=PackageEventOut, status_code=201)
def track_package_event(
    package_id: int,
    data: PackageEventIn,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    """
    Analytics tracking: Record VIEW or ENQUIRY events for packages with departure_id.
    """
    event = PackageEvent(
        package_id=package_id,
        departure_id=data.departure_id,
        event_type=data.event_type.upper(),
        user_id=user.id if user else None,
        session_id=data.session_id,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event

