from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_optional_user, require_permission
from app.database.session import get_db
from app.exceptions.errors import BadRequestError, ConflictError, NotFoundError
from app.models import Package, PackageCategory, User
from app.repositories.category_repository import CategoryRepository
from app.schemas.category import PackageCategoryIn, PackageCategoryOut
from app.utils.helpers import slugify
from app.utils.permissions import has_permission

router = APIRouter(prefix="/package-categories", tags=["Package Categories"])


@router.get("", response_model=list[PackageCategoryOut])
def list_categories(
    status: str | None = Query(None, description="Filter by status (ACTIVE / INACTIVE)"),
    search: str | None = Query(None, description="Filter by search query"),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user)
):
    repo = CategoryRepository(db)
    is_staff = user and has_permission(user.role, "package.view")
    effective_status = status if is_staff else (status or "ACTIVE")
    categories = repo.list(status=effective_status, search=search)
    pkg_counts = repo.get_package_counts()

    return [
        PackageCategoryOut(
            id=c.id,
            name=c.name,
            slug=c.slug,
            description=c.description or "",
            status=c.status or "ACTIVE",
            display_order=c.display_order,
            created_at=c.created_at,
            updated_at=c.updated_at,
            package_count=pkg_counts.get(c.id, 0)
        )
        for c in categories
    ]


@router.get("/{identifier}", response_model=PackageCategoryOut)
def get_category(identifier: str, db: Session = Depends(get_db)):
    repo = CategoryRepository(db)
    c = None
    if identifier.isdigit():
        c = repo.get(int(identifier))
    if not c:
        c = repo.get_by_slug(identifier)
    if not c:
        raise NotFoundError("Package Category not found")

    pkg_counts = repo.get_package_counts()
    return PackageCategoryOut(
        id=c.id,
        name=c.name,
        slug=c.slug,
        description=c.description or "",
        status=c.status or "ACTIVE",
        display_order=c.display_order,
        created_at=c.created_at,
        updated_at=c.updated_at,
        package_count=pkg_counts.get(c.id, 0)
    )


@router.post("", response_model=PackageCategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(
    data: PackageCategoryIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("package.create", "package.edit"))
):
    repo = CategoryRepository(db)
    slug = slugify(data.slug or data.name)
    if not slug:
        raise BadRequestError("Category name cannot be empty")
    if repo.get_by_slug(slug):
        raise ConflictError(f"Category with slug '{slug}' already exists")

    payload = data.model_dump(exclude={"slug"})
    cat = repo.add(PackageCategory(slug=slug, **payload))
    return PackageCategoryOut(
        id=cat.id,
        name=cat.name,
        slug=cat.slug,
        description=cat.description or "",
        status=cat.status or "ACTIVE",
        display_order=cat.display_order,
        created_at=cat.created_at,
        updated_at=cat.updated_at,
        package_count=0
    )


@router.put("/{category_id}", response_model=PackageCategoryOut)
def update_category(
    category_id: int,
    data: PackageCategoryIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("package.edit"))
):
    repo = CategoryRepository(db)
    c = repo.get(category_id)
    if not c:
        raise NotFoundError(f"Category with ID {category_id} not found")

    old_slug = c.slug
    if data.slug:
        new_slug = slugify(data.slug)
        existing = repo.get_by_slug(new_slug)
        if existing and existing.id != category_id:
            raise ConflictError(f"Slug '{new_slug}' is already taken by another category")
        c.slug = new_slug
    else:
        new_slug = old_slug

    for k, v in data.model_dump(exclude={"slug"}).items():
        setattr(c, k, v)

    saved = repo.save(c)

    # Sync any legacy string category field in packages if slug changed
    if new_slug != old_slug:
        db.query(Package).filter(Package.category_id == category_id).update({Package.category: new_slug})
        db.commit()

    pkg_counts = repo.get_package_counts()
    return PackageCategoryOut(
        id=saved.id,
        name=saved.name,
        slug=saved.slug,
        description=saved.description or "",
        status=saved.status or "ACTIVE",
        display_order=saved.display_order,
        created_at=saved.created_at,
        updated_at=saved.updated_at,
        package_count=pkg_counts.get(saved.id, 0)
    )


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("package.edit"))
):
    repo = CategoryRepository(db)
    c = repo.get(category_id)
    if not c:
        raise NotFoundError(f"Category with ID {category_id} not found")

    # Safe policy: check if packages are linked
    linked_packages_count = db.query(Package).filter(Package.category_id == category_id).count()
    if linked_packages_count > 0:
        raise BadRequestError(
            f"Cannot delete category '{c.name}': {linked_packages_count} package(s) are currently associated with it. "
            "Please reassign or delete these packages first."
        )

    repo.delete(c)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
