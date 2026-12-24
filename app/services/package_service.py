from sqlalchemy.orm import Session

from app.exceptions.errors import BadRequestError, ConflictError, NotFoundError
from app.models import Departure, Destination, Package, Region
from app.models.category import PackageCategory
from app.models.enums import PackageStatus
from app.repositories.destination_repository import DestinationRepository
from app.repositories.package_repository import PackageRepository
from app.schemas.package import DepartureIn, DepartureOut, PackageIn, PackageUpdate, QuoteIn, WizardIn
from app.services import pricing_service
from app.utils.helpers import slugify


class PackageService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = PackageRepository(db)
        self.destinations = DestinationRepository(db)

    def _sync_category_and_region(self, data_dict: dict, pkg: Package | None = None) -> dict:
        """Keep string category and category_id in sync; resolve region_id if omitted."""
        cat_id = data_dict.get("category_id")
        cat_str = data_dict.get("category")

        if cat_id:
            cat_obj = self.db.get(PackageCategory, cat_id)
            if not cat_obj:
                raise BadRequestError(f"PackageCategory ID {cat_id} does not exist")
            data_dict["category"] = cat_obj.slug
        elif cat_str:
            cat_obj = self.db.query(PackageCategory).filter_by(slug=cat_str).first()
            if cat_obj:
                data_dict["category_id"] = cat_obj.id

        dest_id = data_dict.get("destination_id")
        if dest_id is not None:
            dest_obj = self.db.get(Destination, dest_id)
            if not dest_obj:
                raise BadRequestError(f"Destination ID {dest_id} does not exist")

        reg_id = data_dict.get("region_id")
        if reg_id:
            reg_obj = self.db.get(Region, reg_id)
            if not reg_obj:
                raise BadRequestError(f"Region ID {reg_id} does not exist")
        elif dest_id and not reg_id:
            # Auto-infer region from destination tree if omitted
            curr = dest_id
            visited = set()
            while curr and curr not in visited:
                visited.add(curr)
                reg_row = self.db.query(Region).join(Destination, Destination.slug == Region.slug).filter(Destination.id == curr).first()
                if reg_row:
                    data_dict["region_id"] = reg_row.id
                    break
                dest_row = self.db.get(Destination, curr)
                curr = dest_row.parent_id if dest_row else None

        return data_dict

    def create(self, data: PackageIn) -> Package:
        slug = slugify(data.slug or data.title)
        if not slug:
            raise BadRequestError("Package title or slug cannot be empty")
        if self.repo.get_by_slug(slug):
            raise ConflictError("A package with this slug already exists")

        payload = data.model_dump(exclude={"slug"})
        payload = self._sync_category_and_region(payload)
        return self.repo.add(Package(slug=slug, **payload))

    def update(self, package_id: int, data: PackageUpdate | PackageIn) -> Package:
        pkg = self._get(package_id)
        if data.slug:
            new_slug = slugify(data.slug)
            existing = self.repo.get_by_slug(new_slug)
            if existing and existing.id != package_id:
                raise ConflictError(f"Slug '{new_slug}' is already taken by another package")
            pkg.slug = new_slug

        payload = data.model_dump(exclude={"slug"}, exclude_unset=True)
        payload = self._sync_category_and_region(payload, pkg)
        for k, v in payload.items():
            setattr(pkg, k, v)
        return self.repo.save(pkg)

    def set_status(self, package_id: int, status: str) -> Package:
        pkg = self._get(package_id)
        if status == PackageStatus.PUBLISHED and not pkg.base_price:
            raise ConflictError("Add a price before publishing")
        pkg.status = status
        return self.repo.save(pkg)

    def delete(self, package_id: int) -> None:
        pkg = self._get(package_id)
        from app.models.booking import Booking
        linked_bookings = self.db.query(Booking).filter(Booking.package_id == package_id).count()
        if linked_bookings > 0:
            raise BadRequestError(
                f"Cannot delete package '{pkg.title}': {linked_bookings} booking(s) exist for it. "
                "Please archive or unpublish the package instead."
            )
        self.db.delete(pkg)
        self.db.commit()

    def _get(self, package_id: int) -> Package:
        pkg = self.repo.get(package_id)
        if not pkg:
            raise NotFoundError("Package not found")
        return pkg

    def quote(self, package_id: int, data: QuoteIn) -> dict:
        pkg = self._get(package_id)
        dep = self.repo.get_departure(data.departure_id) if data.departure_id else None
        return pricing_service.quote(
            pkg,
            adults=data.adults,
            children=data.children,
            departure=dep,
            room_type=data.room_type,
            children_with_bed=data.children_with_bed,
            children_no_bed=data.children_no_bed,
            single_rooms=data.single_rooms,
        )

    def add_departure(self, package_id: int, data: DepartureIn) -> Departure:
        self._get(package_id)
        if data.start_date and data.end_date and data.end_date <= data.start_date:
            raise BadRequestError("end_date must be strictly after start_date")
        dep = Departure(package_id=package_id, **data.model_dump())
        self.db.add(dep)
        self.db.commit()
        self.db.refresh(dep)
        return dep

    # ---------- "Find Your Perfect Holiday" wizard ----------
    def recommend(self, w: WizardIn, limit: int = 3) -> list[dict]:
        results = []
        for p in self.repo.published():
            score, reasons = 0, []
            dest = p.destination
            if w.destination and dest:
                path_text = self.destinations.build_path_string(dest).lower()
                if w.destination.lower() in (dest.name.lower() + " " + path_text):
                    score += 4; reasons.append(f"Matches your choice of {dest.name}")
            if w.kind and dest:
                root_slug = self.destinations.build_path_string(dest).split("/")[0].lower()
                dest_kind = getattr(dest, "kind", None) or ("domestic" if root_slug == "india" else "international" if root_slug == "international" else None)
                if dest_kind == w.kind:
                    score += 2; reasons.append(f"A {w.kind} trip as you wanted")
            if w.budget_per_person:
                price = p.base_price / 100
                if price <= w.budget_per_person:
                    score += 3; reasons.append("Within your budget")
                elif price <= w.budget_per_person * 1.15:
                    score += 1; reasons.append("Slightly above budget but good value")
            if w.days and abs(p.duration_days - w.days) <= 1:
                score += 2; reasons.append(f"{p.duration_days} days fits your plan")
            overlap = set(w.experiences) & set(p.themes or [])
            if overlap:
                score += len(overlap); reasons.append("Great for " + ", ".join(sorted(overlap)))
            if w.traveller_type and w.traveller_type in (p.suitable_for or []):
                score += 1; reasons.append(f"Suitable for {w.traveller_type}")
            if w.month and dest and w.month in (getattr(dest, "best_months", None) or []):
                score += 1; reasons.append("Good weather in your travel month")
            if score:
                results.append((score, p, reasons))
        results.sort(key=lambda r: (r[0], r[1].rating), reverse=True)
        return [{"package_id": p.id, "slug": p.slug, "title": p.title, "days": p.duration_days,
                 "price_from": p.base_price, "cover_image": p.cover_image, "score": sc, "reasons": rs}
                for sc, p, rs in results[:limit]]
