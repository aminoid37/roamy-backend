from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class LeadIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    mobile: str = Field(min_length=8, max_length=20)
    whatsapp: str | None = None
    email: str | None = None
    city: str | None = None
    destination: str | None = None
    travel_date: str | None = None
    people_count: int | None = None
    vacation_type: str | None = None
    budget: str | None = None
    message: str | None = None
    source: str = "WEBSITE"
    utm: dict = {}
    extra: dict = {}
    consent: bool = False


class LeadOut(LeadIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str
    score: str
    assigned_to: int | None = None
    created_at: datetime | None = None


class LeadUpdateIn(BaseModel):
    status: str | None = None
    assigned_to: int | None = None


class NoteIn(BaseModel):
    text: str = Field(min_length=1)


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    text: str
    created_by: int | None = None
    created_at: datetime | None = None
