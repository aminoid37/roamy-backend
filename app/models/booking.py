from datetime import date
from sqlalchemy import JSON, Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import BookingStatus


class Booking(Base, TimestampMixin):
    __tablename__ = "bookings"
    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    package_id: Mapped[int] = mapped_column(ForeignKey("packages.id"))
    departure_id: Mapped[int | None] = mapped_column(ForeignKey("departures.id"), nullable=True)
    travel_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    adults: Mapped[int] = mapped_column(Integer, default=1)
    children: Mapped[int] = mapped_column(Integer, default=0)
    total_amount: Mapped[int] = mapped_column(Integer, default=0)   # paise
    paid_amount: Mapped[int] = mapped_column(Integer, default=0)    # paise
    price_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    travellers: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(30), default=BookingStatus.PENDING, index=True)

    package = relationship("Package", lazy="joined")
    departure = relationship("Departure", back_populates="bookings", lazy="joined")
    payments = relationship("Payment", back_populates="booking", cascade="all, delete-orphan")


class Payment(Base, TimestampMixin):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id"), index=True)
    amount: Mapped[int] = mapped_column(Integer)  # paise
    method: Mapped[str] = mapped_column(String(30), default="MOCK")
    status: Mapped[str] = mapped_column(String(20), default="VERIFIED")
    reference: Mapped[str | None] = mapped_column(String(80), nullable=True)

    booking = relationship("Booking", back_populates="payments")
