"""
Test suite for Phase GT5:
Connecting group departures to Packages, Package Detail, Destinations, Home, and Analytics.
"""
from datetime import date, timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models import (
    Departure,
    Destination,
    Package,
    PackageEvent,
    TourLeader,
)
from app.models.enums import PackageStatus
from app.repositories.package_repository import PackageRepository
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

    # Destination tree: India -> North India -> Uttarakhand -> Rishikesh
    d_india = Destination(name="India", slug="india", type="country")
    db_session.add(d_india)
    db_session.flush()

    d_north = Destination(name="North India", slug="north-india", type="region", parent_id=d_india.id)
    db_session.add(d_north)
    db_session.flush()

    d_uk = Destination(name="Uttarakhand", slug="uttarakhand", type="state", parent_id=d_north.id)
    db_session.add(d_uk)
    db_session.flush()

    d_rishi = Destination(name="Rishikesh", slug="rishikesh", type="city", parent_id=d_uk.id)
    db_session.add(d_rishi)
    db_session.flush()

    # Packages
    pkg1 = Package(
        title="Rishikesh River Rafting & Yoga",
        slug="rishikesh-river-rafting",
        status=PackageStatus.PUBLISHED,
        destination_id=d_rishi.id,
        duration_days=5,
        duration_nights=4,
        base_price=1200000,
        is_trending=True,
    )
    pkg_no_dep = Package(
        title="Custom Trek Rishikesh",
        slug="custom-trek-rishikesh",
        status=PackageStatus.PUBLISHED,
        destination_id=d_rishi.id,
        duration_days=3,
        duration_nights=2,
        base_price=800000,
    )
    db_session.add_all([pkg1, pkg_no_dep])
    db_session.flush()

    # Tour leader
    leader = TourLeader(name="Aakash Sharma", photo="https://example.com/aakash.jpg", languages=["Hindi", "English"])
    db_session.add(leader)
    db_session.flush()

    # Departures for pkg1
    dep1 = Departure(
        package_id=pkg1.id,
        start_date=today + timedelta(days=12),
        end_date=today + timedelta(days=17),
        departure_city="Delhi",
        capacity=25,
        booked=7,
        min_group_size=6,
        price_override=1150000,
        early_bird_price=1050000,
        early_bird_until=today + timedelta(days=5),
        tour_leader_id=leader.id,
        status="OPEN",
        is_active=True,
    )
    db_session.add(dep1)
    db_session.commit()

    return {
        "india": d_india,
        "north": d_north,
        "uk": d_uk,
        "rishi": d_rishi,
        "pkg1": pkg1,
        "pkg_no_dep": pkg_no_dep,
        "dep1": dep1,
    }


def test_next_departure_badge_data(db_session, seed_data):
    """Verifies that next_departure is accurately computed with date, seats_left, and price."""
    svc = PublicDeparturesService(db_session)
    pkg1 = seed_data["pkg1"]
    next_dep = svc.get_next_departure_for_package(pkg1.id)

    assert next_dep is not None
    assert next_dep["date"] == (date.today() + timedelta(days=12)).isoformat()
    assert next_dep["seats_left"] == 18  # 25 - 7
    assert next_dep["price"] == 1050000  # Early bird price applied

    # Package without departures has None
    no_dep = svc.get_next_departure_for_package(seed_data["pkg_no_dep"].id)
    assert no_dep is None


def test_packages_filter_has_departures(db_session, seed_data):
    """Verifies the 'Has group departures' filter on packages search."""
    repo = PackageRepository(db_session)

    # Search with has_departures=True
    items_filtered, total_filtered = repo.search(has_departures=True)
    assert len(items_filtered) == 1
    assert total_filtered == 1
    assert items_filtered[0].id == seed_data["pkg1"].id

    # Search without filter returns all packages
    items_all, total_all = repo.search(has_departures=False)
    assert len(items_all) == 2
    assert total_all == 2


def test_destination_tree_descendants_rollup(db_session, seed_data):
    """Verifies departures are rolled up across all levels of the destination hierarchy."""
    svc = PublicDeparturesService(db_session)

    # Level 1: Country (India) rolls up Rishikesh departure
    res_india = svc.list_public_departures(destination_slug="india")
    assert res_india.total == 1
    assert res_india.items[0].id == seed_data["dep1"].id

    # Level 2: Region (North India) rolls up Rishikesh departure
    res_north = svc.list_public_departures(destination_slug="north-india")
    assert res_north.total == 1

    # Level 3: State (Uttarakhand) rolls up Rishikesh departure
    res_uk = svc.list_public_departures(destination_slug="uttarakhand")
    assert res_uk.total == 1

    # Level 4: City (Rishikesh) matches departure
    res_rishi = svc.list_public_departures(destination_slug="rishikesh")
    assert res_rishi.total == 1


def test_package_event_analytics_tracking(db_session, seed_data):
    """Verifies recording VIEW and ENQUIRY PackageEvents with departure_id."""
    pkg = seed_data["pkg1"]
    dep = seed_data["dep1"]

    # 1. VIEW event
    view_event = PackageEvent(
        package_id=pkg.id,
        departure_id=dep.id,
        event_type="VIEW",
        session_id="sess_12345",
    )
    db_session.add(view_event)
    db_session.commit()
    db_session.refresh(view_event)

    assert view_event.id is not None
    assert view_event.package_id == pkg.id
    assert view_event.departure_id == dep.id
    assert view_event.event_type == "VIEW"

    # 2. ENQUIRY event
    enquiry_event = PackageEvent(
        package_id=pkg.id,
        departure_id=dep.id,
        event_type="ENQUIRY",
        session_id="sess_12345",
    )
    db_session.add(enquiry_event)
    db_session.commit()
    db_session.refresh(enquiry_event)

    assert enquiry_event.id is not None
    assert enquiry_event.event_type == "ENQUIRY"
    assert enquiry_event.departure_id == dep.id
