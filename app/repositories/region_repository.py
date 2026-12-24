from sqlalchemy import func, or_, select
from app.models.region import Region
from app.models.package import Package
from app.models.enums import PackageStatus
from app.repositories.base import BaseRepository


class RegionRepository(BaseRepository[Region]):
    model = Region

    def get_by_slug(self, slug: str) -> Region | None:
        return self.db.scalar(select(Region).where(Region.slug == slug))

    def list(self, destination_id: int | None = None, status: str | None = None, search: str | None = None) -> list[Region]:
        stmt = select(Region)
        if destination_id is not None:
            stmt = stmt.where(Region.destination_id == destination_id)
        if status:
            stmt = stmt.where(Region.status == status)
        if search:
            like = f"%{search.strip()}%"
            stmt = stmt.where(or_(Region.name.ilike(like), Region.description.ilike(like)))
        stmt = stmt.order_by(Region.display_order, Region.name)
        return list(self.db.scalars(stmt))

    def get_package_counts(self) -> dict[int, int]:
        stmt = (
            select(Package.region_id, func.count(Package.id))
            .where(
                Package.region_id.is_not(None),
                Package.status == PackageStatus.PUBLISHED
            )
            .group_by(Package.region_id)
        )
        return {r_id: count for r_id, count in self.db.execute(stmt).all()}

    def get_package_stats(self) -> dict[int, tuple[int, int | None]]:
        stmt = (
            select(Package.region_id, func.count(Package.id), func.min(Package.base_price))
            .where(
                Package.region_id.is_not(None),
                Package.status == PackageStatus.PUBLISHED
            )
            .group_by(Package.region_id)
        )
        return {r_id: (count, min_p) for r_id, count, min_p in self.db.execute(stmt).all()}
