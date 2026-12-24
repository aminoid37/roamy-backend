from sqlalchemy import func, select
from app.models import Booking
from app.repositories.base import BaseRepository


class BookingRepository(BaseRepository[Booking]):
    model = Booking

    def for_customer(self, customer_id: int) -> list[Booking]:
        return list(self.db.scalars(select(Booking).where(Booking.customer_id == customer_id).order_by(Booking.id.desc())))

    def list_all(self) -> list[Booking]:
        return list(self.db.scalars(select(Booking).order_by(Booking.id.desc())))

    def totals(self) -> tuple[int, int]:
        count = self.db.scalar(select(func.count()).select_from(Booking)) or 0
        revenue = self.db.scalar(select(func.coalesce(func.sum(Booking.paid_amount), 0))) or 0
        return count, revenue
