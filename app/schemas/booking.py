from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field


class BookingIn(BaseModel):
    package_id: int
    departure_id: int | None = None
    hold_id: int | None = None
    payment_plan: str = "ADVANCE"  # ADVANCE, FULL
    travel_date: date | None = None
    adults: int = Field(2, ge=1, le=50)
    children: int = Field(0, ge=0, le=50)
    room_type: str = "twin"  # twin, triple, single
    children_with_bed: int = 0
    children_no_bed: int = 0
    single_rooms: int = 0
    travellers: list[dict] = []


class PaymentIn(BaseModel):
    amount: int | None = Field(None, description="paise; defaults to advance amount")
    method: str = "MOCK"


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    amount: int
    method: str
    status: str
    created_at: datetime | None = None


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    reference: str
    customer_id: int
    package_id: int
    departure_id: int | None = None
    travel_date: date | None = None
    adults: int
    children: int
    total_amount: int
    paid_amount: int
    price_breakdown: dict
    status: str
    created_at: datetime | None = None
    payments: list[PaymentOut] = []
