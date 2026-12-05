from sqlalchemy import func, or_, select
from app.models.destination import Destination
from app.models.package import Package
from app.models.enums import PackageStatus
from app.repositories.base import BaseRepository


class DestinationRepository(BaseRepository[Destination]):
    model = Destination

    def get_by_slug(self, slug: str) -> Destination | None:
        return self.db.scalar(select(Destination).where(Destination.slug == slug))

    def get_all(self, parent_id: int | None = None, is_active: bool | None = None) -> list[Destination]:
        stmt = select(Destination)
        if parent_id is not None:
            stmt = stmt.where(Destination.parent_id == parent_id)
        if is_active is not None:
            stmt = stmt.where(Destination.is_active.is_(is_active))
        stmt = stmt.order_by(Destination.sort_order, Destination.name)
        return list(self.db.scalars(stmt))

    def get_all_active(self) -> list[Destination]:
        return list(self.db.scalars(
            select(Destination)
            .where(Destination.is_active.is_(True))
            .order_by(Destination.sort_order, Destination.name)
        ))

    def get_children(self, parent_id: int | None) -> list[Destination]:
        stmt = select(Destination).where(Destination.is_active.is_(True))
        if parent_id is None:
            stmt = stmt.where(Destination.parent_id.is_(None))
        else:
            stmt = stmt.where(Destination.parent_id == parent_id)
        stmt = stmt.order_by(Destination.sort_order, Destination.name)
        return list(self.db.scalars(stmt))

    def get_descendant_ids(self, destination_id: int) -> set[int]:
        """Collect the destination id and all its descendant IDs in the tree."""
        all_dests = self.db.execute(select(Destination.id, Destination.parent_id)).all()
        children_map: dict[int | None, list[int]] = {}
        for d_id, p_id in all_dests:
            children_map.setdefault(p_id, []).append(d_id)

        descendants = {destination_id}
        queue = [destination_id]
        while queue:
            curr = queue.pop()
            for ch in children_map.get(curr, []):
                if ch not in descendants:
                    descendants.add(ch)
                    queue.append(ch)
        return descendants

    def calculate_stats(self, destination_ids: set[int]) -> tuple[int, int | None]:
        """Returns (package_count, min_price) in paise for published packages in these destinations."""
        if not destination_ids:
            return 0, None
        stmt = (
            select(
                func.count(Package.id),
                func.min(Package.base_price)
            )
            .where(
                Package.destination_id.in_(destination_ids),
                Package.status == PackageStatus.PUBLISHED,
                Package.base_price > 0
            )
        )
        row = self.db.execute(stmt).first()
        if not row:
            return 0, None
        cnt, min_p = row
        return cnt or 0, min_p

    def get_stats_for_all(self) -> dict[int, tuple[int, int | None]]:
        """Precomputes rolled up package_count and min_price for every destination in one pass."""
        all_dests = self.db.execute(select(Destination.id, Destination.parent_id)).all()
        children_map: dict[int | None, list[int]] = {}
        all_ids = set()
        for d_id, p_id in all_dests:
            all_ids.add(d_id)
            children_map.setdefault(p_id, []).append(d_id)

        direct_stmt = (
            select(
                Package.destination_id,
                func.count(Package.id),
                func.min(Package.base_price)
            )
            .where(
                Package.destination_id.is_not(None),
                Package.status == PackageStatus.PUBLISHED,
                Package.base_price > 0
            )
            .group_by(Package.destination_id)
        )
        direct_stats = {}
        for d_id, count, min_price in self.db.execute(direct_stmt).all():
            direct_stats[d_id] = (count or 0, min_price)

        memo: dict[int, tuple[int, int | None]] = {}

        def rollup(node_id: int) -> tuple[int, int | None]:
            if node_id in memo:
                return memo[node_id]
            cnt, min_p = direct_stats.get(node_id, (0, None))
            for child_id in children_map.get(node_id, []):
                c_cnt, c_min = rollup(child_id)
                cnt += c_cnt
                if c_min is not None:
                    min_p = c_min if min_p is None else min(min_p, c_min)
            memo[node_id] = (cnt, min_p)
            return memo[node_id]

        for d_id in all_ids:
            rollup(d_id)
        return memo

    def get_breadcrumbs(self, destination: Destination) -> list[dict]:
        """Build breadcrumbs from root down to current node."""
        crumbs = []
        curr = destination.parent
        while curr:
            crumbs.append({
                "id": curr.id,
                "name": curr.name,
                "slug": curr.slug,
                "type": curr.type
            })
            curr = curr.parent
        crumbs.reverse()
        return crumbs

    def build_path_string(self, destination: Destination) -> str:
        """Returns string like 'Madurai, Tamil Nadu, South India, India'."""
        parts = [destination.name]
        curr = destination.parent
        while curr:
            parts.append(curr.name)
            curr = curr.parent
        return ", ".join(parts)
