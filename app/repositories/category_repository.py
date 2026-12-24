from sqlalchemy import func, or_, select
from app.models.category import PackageCategory
from app.models.package import Package
from app.models.enums import PackageStatus
from app.repositories.base import BaseRepository


class CategoryRepository(BaseRepository[PackageCategory]):
    model = PackageCategory

    def get_by_slug(self, slug: str) -> PackageCategory | None:
        return self.db.scalar(select(PackageCategory).where(PackageCategory.slug == slug))

    def list(self, status: str | None = None, search: str | None = None) -> list[PackageCategory]:
        stmt = select(PackageCategory)
        if status:
            stmt = stmt.where(PackageCategory.status == status)
        if search:
            like = f"%{search.strip()}%"
            stmt = stmt.where(or_(PackageCategory.name.ilike(like), PackageCategory.description.ilike(like)))
        stmt = stmt.order_by(PackageCategory.display_order, PackageCategory.name)
        return list(self.db.scalars(stmt))

    def get_package_counts(self) -> dict[int, int]:
        stmt = (
            select(Package.category_id, func.count(Package.id))
            .where(
                Package.category_id.is_not(None),
                Package.status == PackageStatus.PUBLISHED
            )
            .group_by(Package.category_id)
        )
        return {c_id: count for c_id, count in self.db.execute(stmt).all()}
