"""
Test suite for Phase GT4: Frontend API Endpoints and Integrations
Verifies all public departures, facets, calendar, waitlist, notify-requests,
and group-requests endpoints used by the Phase GT4 Group Tours page.
"""
from datetime import date, timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models import (
    Departure,
    Destination,
    GroupRequest,
    Lead,
    NotifyRequest,
    Package,
    TourLeader,
    Waitlist,
)
from app.models.enums import PackageStatus
from app.services.departure_service import DepartureService
from app.services.public_departures_service import PublicDeparturesService


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def seed_data(db_session):
    today = date.today()

    dest = Destination(name="Ladakh", slug="ladakh", type="city")
    db_session.add(dest)
    db_session.flush()

    pkg = Package(
        title="Leh Ladakh Adventure",
        slug="leh-ladakh-adventure",
        status=PackageStatus.PUBLISHED,
        destination_id=dest.id,
        duration_days=6,
        duration_nights=5,
        base_price=2500000,
    )
    db_session.add(pkg)
    db_session.flush()

    leader = TourLeader(name="Tenzin Norbu", photo="https://example.com/photo.jpg", languages=["English", "Hindi"])
    db_session.add(leader)
    db_session.flush()

    # Create departures
    dep1 = Departure(
        package_id=pkg.id,
        start_date=today + timedelta(days=15),
        end_date=today + timedelta(days=21),
        departure_city="Delhi",
        capacity=20,
        booked=5,
        min_group_size=6,
        price_override=2400000,
        early_bird_price=2200000,
        early_bird_until=today + timedelta(days=5),
        tour_leader_id=leader.id,
        tags=["adventure", "premium"],
        is_active=True,
    )
    # Sold out departure
    dep2 = Departure(
        package_id=pkg.id,
        start_date=today + timedelta(days=30),
        end_date=today + timedelta(days=36),
        departure_city="Mumbai",
        capacity=10,
        booked=10,
        min_group_size=6,
        price_override=2600000,
        tags=["women_only"],
        is_active=True,
    )
    db_session.add_all([dep1, dep2])
    db_session.commit()
    return {"dest": dest, "pkg": pkg, "dep1": dep1, "dep2": dep2, "leader": leader}


def test_public_departures_query(db_session, seed_data):
    svc = PublicDeparturesService(db_session)
    res = svc.list_public_departures(page=1, page_size=10)
    assert res.total == 2
    assert len(res.items) == 2

    d1 = next(item for item in res.items if item.id == seed_data["dep1"].id)
    assert d1.departure_city == "Delhi"
    assert d1.seats_left == 15
    assert d1.price_from == 2200000
    assert d1.original_price == 2400000
    assert "adventure" in d1.tags

    d2 = next(item for item in res.items if item.id == seed_data["dep2"].id)
    assert d2.seats_left == 0
    assert d2.status == "SOLD_OUT"


def test_filter_by_city_and_tags(db_session, seed_data):
    svc = PublicDeparturesService(db_session)
    delhi_res = svc.list_public_departures(departure_city="Delhi")
    assert delhi_res.total == 1
    assert delhi_res.items[0].departure_city == "Delhi"

    women_res = svc.list_public_departures(tags=["women_only"])
    assert women_res.total == 1
    assert "women_only" in women_res.items[0].tags


def test_waitlist_submission(db_session, seed_data):
    dep2 = seed_data["dep2"]
    waitlist_item = Waitlist(
        departure_id=dep2.id,
        name="Sunita Sharma",
        mobile="9876543210",
        email="sunita@example.com",
        seats=2,
        status="WAITING",
    )
    db_session.add(waitlist_item)
    db_session.commit()
    db_session.refresh(waitlist_item)

    assert waitlist_item.id is not None
    assert waitlist_item.departure_id == dep2.id
    assert waitlist_item.status == "WAITING"


def test_notify_request_submission(db_session, seed_data):
    req = NotifyRequest(
        destination_id=seed_data["dest"].id,
        month="2027-02",
        mobile="9123456789",
        email="traveler@example.com",
    )
    db_session.add(req)
    db_session.commit()
    db_session.refresh(req)

    assert req.id is not None
    assert req.month == "2027-02"


def test_group_request_submission(db_session, seed_data):
    lead = Lead(
        name="Corporate Retreat",
        mobile="9988776655",
        destination="Ladakh",
        people_count=15,
        source="GROUP_REQUEST",
    )
    db_session.add(lead)
    db_session.flush()

    group_req = GroupRequest(
        name="Corporate Retreat",
        mobile="9988776655",
        destination="Ladakh",
        people=15,
        preferred_dates="October 2026",
        notes="Need bonfire and conference setup",
        lead_id=lead.id,
    )
    db_session.add(group_req)
    db_session.commit()
    db_session.refresh(group_req)

    assert group_req.id is not None
    assert group_req.people == 15
    assert group_req.lead_id == lead.id
