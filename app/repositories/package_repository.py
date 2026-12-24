from datetime import date
from sqlalchemy import and_, func, or_, select
from app.models import Departure, Package
from app.models.enums import PackageStatus
from app.repositories.base import BaseRepository


class PackageRepository(BaseRepository[Package]):
    model = Package

    def get_by_slug(self, slug: str) -> Package | None:
        return self.db.scalar(select(Package).where(Package.slug == slug))

    def search(self, *, q=None, category=None, category_id=None, destination_id=None, destination_ids=None,
               region_id=None, min_price=None, max_price=None, days=None, theme=None, trending=None,
               group_only=False, has_departures=False, status=PackageStatus.PUBLISHED, sort="popular",
               page=1, page_size=12):
        stmt = select(Package)
        if status:
            stmt = stmt.where(Package.status == status)
        if q:
            like = f"%{q}%"
            stmt = stmt.where(or_(Package.title.ilike(like), Package.summary.ilike(like)))
        if category_id:
            stmt = stmt.where(Package.category_id == category_id)
        elif category:
            stmt = stmt.where(Package.category == category)
        if region_id:
            stmt = stmt.where(Package.region_id == region_id)
        if destination_ids is not None:
            stmt = stmt.where(Package.destination_id.in_(destination_ids))
        elif destination_id:
            stmt = stmt.where(Package.destination_id == destination_id)
        if min_price is not None:
            stmt = stmt.where(Package.base_price >= min_price)
        if max_price is not None:
            stmt = stmt.where(Package.base_price <= max_price)
        if days:
            stmt = stmt.where(Package.duration_days == days)
        if trending is not None:
            stmt = stmt.where(Package.is_trending.is_(trending))
        if group_only:
            stmt = stmt.where(or_(Package.category == "group", Package.is_premium_group.is_(True)))
        if has_departures:
            stmt = stmt.where(
                or_(
                    Package.departures.any(and_(Departure.is_active == True, Departure.start_date >= date.today(), Departure.status != "CANCELLED")),
                    Package.category == "group",
                    Package.is_premium_group.is_(True)
                )
            )
        items = list(self.db.scalars(stmt))
        if theme:
            items = [p for p in items if theme in (p.themes or [])]
        key = {"price_asc": (lambda p: p.base_price, False), "price_desc": (lambda p: p.base_price, True),
               "duration": (lambda p: p.duration_days, False), "newest": (lambda p: p.id, True)}.get(
            sort, (lambda p: p.rating, True))
        items.sort(key=key[0], reverse=key[1])
        total = len(items)
        start = (page - 1) * page_size
        return items[start:start + page_size], total

    def published(self) -> list[Package]:
        return list(self.db.scalars(select(Package).where(Package.status == PackageStatus.PUBLISHED)))

    def count_by_category(self) -> dict[str, int]:
        rows = self.db.execute(select(Package.category, func.count()).where(
            Package.status == PackageStatus.PUBLISHED).group_by(Package.category)).all()
        return {c: n for c, n in rows}

    def departures(self, package_id: int) -> list[Departure]:
        return list(self.db.scalars(select(Departure).where(Departure.package_id == package_id).order_by(Departure.start_date)))

    def get_departure(self, departure_id: int) -> Departure | None:
        return self.db.get(Departure, departure_id)
