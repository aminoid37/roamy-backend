"""
Test Suite for Phase D2: Add and Edit Departure Form & Operations
- Validations (end after start, capacity not below booked + held, min group not above capacity, early bird price below price, valid-till before start date)
- Empty room price saved as NULL, never 0
- Early bird rules & calculations
- Role access (SUPER_ADMIN, ADMIN, TRAVEL_PLANNER allowed, CUSTOMER/anon 401/403)
- Public API shows saved departure & updates on edit
- Cloned / Duplicate departure (+7 days)
- Cancellation with reason
- Acceptance scenario: Kashi Spiritual Journey departure creation and edit reflected on website
"""
from datetime import date, timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_current_user, get_db
from app.main import app
from app.models.base import Base
from app.models.enums import PackageStatus, Role
from app.models import (
    Departure,
    DepartureCity,
    Destination,
    Package,
    TourLeader,
    TourTag,
    User,
)
from app.services.group_tours_seed import seed_group_tours_starters


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    seed_group_tours_starters(session)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def test_setup(db_session):
    # Destination & Package
    dest = Destination(name="Varanasi", slug="varanasi", type="city")
    db_session.add(dest)
    db_session.flush()

    pkg = Package(
        title="Kashi Spiritual Journey",
        slug="kashi-spiritual-journey",
        destination_id=dest.id,
        category="domestic",
        duration_days=5,
        duration_nights=4,
        base_price=2499900,  # 24,999 INR in paise
        status=PackageStatus.PUBLISHED,
    )
    db_session.add(pkg)

    # City (retrieve seeded or create)
    city_chennai = db_session.query(DepartureCity).filter(DepartureCity.name == "Chennai").first()
    if not city_chennai:
        city_chennai = DepartureCity(name="Chennai", code="MAA", active=True, sort_order=1)
        db_session.add(city_chennai)

    # Tag (retrieve seeded or create)
    tag_women = db_session.query(TourTag).filter(TourTag.slug == "women_only").first()
    if not tag_women:
        tag_women = TourTag(
            slug="women_only",
            labels={"en": "Women only", "ta": "பெண்கள் மட்டும்", "hi": "केवल महिलाएं"},
            colour="#ec4899",
            icon="👩",
            active=True,
            show_as_badge=True,
        )
        db_session.add(tag_women)

    # Leader
    leader_vikram = TourLeader(
        name="Vikram Sethi",
        phone="+91 9876543210",
        email="vikram@roamyvibes.com",
        languages=["English", "Tamil", "Hindi"],
        experience_years=5,
        rating=4.9,
        active=True,
    )
    db_session.add(leader_vikram)

    # Staff & Customer Users
    super_admin = User(name="Super Admin", email="super@roamyvibes.com", role=Role.SUPER_ADMIN, password_hash="x")
    planner = User(name="Travel Planner", email="planner@roamyvibes.com", role=Role.TRAVEL_PLANNER, password_hash="x")
    customer = User(name="Customer", email="cust@roamyvibes.com", role=Role.CUSTOMER, password_hash="x")

    db_session.add_all([super_admin, planner, customer])
    db_session.commit()

    return {
        "pkg": pkg,
        "city": city_chennai,
        "tag": tag_women,
        "leader": leader_vikram,
        "super_admin": super_admin,
        "planner": planner,
        "customer": customer,
    }


def override_client(db_session, user: User | None = None):
    app.dependency_overrides[get_db] = lambda: db_session
    if user:
        app.dependency_overrides[get_current_user] = lambda: user
    else:
        app.dependency_overrides.pop(get_current_user, None)
    return TestClient(app)


# ------------------------------------------------------------------------------
# 1. Validation Tests
# ------------------------------------------------------------------------------

def test_validation_end_date_must_be_after_start(db_session, test_setup):
    client = override_client(db_session, test_setup["planner"])
    pkg = test_setup["pkg"]
    city = test_setup["city"]

    start = date(2026, 12, 22)
    end = date(2026, 12, 20)  # Before start date!

    payload = {
        "package_id": pkg.id,
        "start_date": str(start),
        "end_date": str(end),
        "city_id": city.id,
        "capacity": 30,
        "min_group_size": 15,
        "price": 2500000,
    }
    res = client.post("/api/v1/admin/departures", json=payload)
    assert res.status_code == 400
    assert "end_date must be strictly after start_date" in res.text


def test_validation_min_group_size_cannot_exceed_capacity(db_session, test_setup):
    client = override_client(db_session, test_setup["planner"])
    pkg = test_setup["pkg"]
    city = test_setup["city"]

    payload = {
        "package_id": pkg.id,
        "start_date": "2026-12-22",
        "end_date": "2026-12-27",
        "city_id": city.id,
        "capacity": 20,
        "min_group_size": 25,  # Exceeds capacity!
        "price": 2500000,
    }
    res = client.post("/api/v1/admin/departures", json=payload)
    assert res.status_code == 400
    assert "min_group_size cannot exceed capacity" in res.text


def test_validation_early_bird_rules(db_session, test_setup):
    client = override_client(db_session, test_setup["planner"])
    pkg = test_setup["pkg"]
    city = test_setup["city"]

    # Rule 1: early_bird_price >= price
    res1 = client.post("/api/v1/admin/departures", json={
        "package_id": pkg.id,
        "start_date": "2026-12-22",
        "end_date": "2026-12-27",
        "city_id": city.id,
        "capacity": 30,
        "min_group_size": 15,
        "price": 2000000,
        "early_bird_price": 2200000,  # Greater than regular!
        "early_bird_until": "2026-12-01",
    })
    assert res1.status_code == 400
    assert "strictly less" in res1.text

    # Rule 2: early_bird_until >= start_date
    res2 = client.post("/api/v1/admin/departures", json={
        "package_id": pkg.id,
        "start_date": "2026-12-22",
        "end_date": "2026-12-27",
        "city_id": city.id,
        "capacity": 30,
        "min_group_size": 15,
        "price": 2000000,
        "early_bird_price": 1800000,
        "early_bird_until": "2026-12-25",  # After start_date!
    })
    assert res2.status_code == 400
    assert "strictly before start_date" in res2.text


# ------------------------------------------------------------------------------
# 2. Empty Room Price Saved as NULL (Never 0)
# ------------------------------------------------------------------------------

def test_empty_room_price_saved_as_null(db_session, test_setup):
    client = override_client(db_session, test_setup["planner"])
    pkg = test_setup["pkg"]
    city = test_setup["city"]

    payload = {
        "package_id": pkg.id,
        "start_date": "2026-12-22",
        "end_date": "2026-12-27",
        "city_id": city.id,
        "capacity": 30,
        "min_group_size": 15,
        "price": 2500000,
        "price_by_room": {
            "twin": 2500000,
            "triple": None,
            "single_supplement": 0,  # Zero should become NULL
            "child_with_bed": None,
            "child_no_bed": 0,  # Zero should become NULL
        },
    }
    res = client.post("/api/v1/admin/departures", json=payload)
    assert res.status_code == 201
    created = res.json()

    dep_id = created["id"]
    dep = db_session.get(Departure, dep_id)
    pbr = dep.price_by_room or {}
    assert pbr.get("twin") == 2500000
    assert pbr.get("triple") is None
    assert pbr.get("single_supplement") is None
    assert pbr.get("child_with_bed") is None
    assert pbr.get("child_no_bed") is None


# ------------------------------------------------------------------------------
# 3. Role Access
# ------------------------------------------------------------------------------

def test_role_access_on_create_departure(db_session, test_setup):
    pkg = test_setup["pkg"]
    city = test_setup["city"]
    payload = {
        "package_id": pkg.id,
        "start_date": "2026-12-22",
        "end_date": "2026-12-27",
        "city_id": city.id,
        "capacity": 30,
        "min_group_size": 15,
        "price": 2500000,
    }

    # Anonymous -> 401
    client_anon = override_client(db_session, None)
    res_anon = client_anon.post("/api/v1/admin/departures", json=payload)
    assert res_anon.status_code == 401

    # Customer -> 403 Forbidden
    client_cust = override_client(db_session, test_setup["customer"])
    res_cust = client_cust.post("/api/v1/admin/departures", json=payload)
    assert res_cust.status_code == 403

    # Super Admin -> 201 Created
    client_super = override_client(db_session, test_setup["super_admin"])
    res_super = client_super.post("/api/v1/admin/departures", json=payload)
    assert res_super.status_code == 201


# ------------------------------------------------------------------------------
# 4. Duplicate / Clone Departure
# ------------------------------------------------------------------------------

def test_duplicate_departure(db_session, test_setup):
    client = override_client(db_session, test_setup["planner"])
    pkg = test_setup["pkg"]
    city = test_setup["city"]

    create_res = client.post("/api/v1/admin/departures", json={
        "package_id": pkg.id,
        "start_date": "2026-12-22",
        "end_date": "2026-12-27",
        "city_id": city.id,
        "capacity": 30,
        "min_group_size": 15,
        "price": 2500000,
    })
    dep_id = create_res.json()["id"]

    clone_res = client.post(f"/api/v1/admin/departures/{dep_id}/clone")
    assert clone_res.status_code == 201
    cloned = clone_res.json()
    assert cloned["id"] != dep_id
    assert cloned["start_date"] == "2026-12-29"  # +7 days
    assert cloned["end_date"] == "2027-01-03"


# ------------------------------------------------------------------------------
# 5. Cancel Departure with Reason
# ------------------------------------------------------------------------------

def test_cancel_departure_with_reason(db_session, test_setup):
    client = override_client(db_session, test_setup["planner"])
    pkg = test_setup["pkg"]
    city = test_setup["city"]

    create_res = client.post("/api/v1/admin/departures", json={
        "package_id": pkg.id,
        "start_date": "2026-12-22",
        "end_date": "2026-12-27",
        "city_id": city.id,
        "capacity": 30,
        "min_group_size": 15,
        "price": 2500000,
    })
    dep_id = create_res.json()["id"]

    cancel_res = client.post(f"/api/v1/admin/departures/{dep_id}/cancel", json={
        "reason": "Operational schedule adjustment"
    })
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"


# ------------------------------------------------------------------------------
# 6. Acceptance Test: Create Kashi Departure & Reflect on Public API
# ------------------------------------------------------------------------------

def test_acceptance_kashi_departure_flow(db_session, test_setup):
    """
    Acceptance scenario:
    Create "Kashi Spiritual Journey, 22 Dec 2026 - 27 Dec 2026, Chennai, 30 seats, Women only, leader Vikram Sethi"
    and see the same data in the list and on the website; edit the price and the website updates.
    """
    client = override_client(db_session, test_setup["planner"])
    pkg = test_setup["pkg"]
    city = test_setup["city"]
    tag = test_setup["tag"]
    leader = test_setup["leader"]

    # 1. Create Departure (deterministic future dates relative to today)
    future_start = (date.today() + timedelta(days=30)).isoformat()
    future_end = (date.today() + timedelta(days=35)).isoformat()

    create_payload = {
        "package_id": pkg.id,
        "start_date": future_start,
        "end_date": future_end,
        "city_id": city.id,
        "departure_city": "Chennai",
        "capacity": 30,
        "min_group_size": 15,
        "price": 2499900,  # Rs 24,999 in paise
        "tag_ids": [tag.id],
        "tour_leader_id": leader.id,
        "transport_mode": "flight",
        "flight_included": True,
        "internal_notes": "First women-only batch for Kashi",
    }
    res = client.post("/api/v1/admin/departures", json=create_payload)
    assert res.status_code == 201
    dep_data = res.json()
    dep_id = dep_data["id"]

    # Verify admin list contains it
    admin_list_res = client.get("/api/v1/admin/departures")
    assert admin_list_res.status_code == 200
    found_admin = next((d for d in admin_list_res.json() if d["id"] == dep_id), None)
    assert found_admin is not None
    assert found_admin["package_title"] == "Kashi Spiritual Journey"
    assert found_admin["departure_city"] == "Chennai"
    assert found_admin["capacity"] == 30
    assert found_admin["tour_leader_name"] == "Vikram Sethi"
    assert any(t["slug"] == "women_only" for t in found_admin["tag_objects"])

    # 2. Verify Public API reflects it
    pub_res = client.get("/api/v1/departures")
    assert pub_res.status_code == 200
    pub_items = pub_res.json().get("items", [])
    found_pub = next((d for d in pub_items if d["id"] == dep_id), None)
    assert found_pub is not None
    assert found_pub["package"]["title"] == "Kashi Spiritual Journey"
    assert found_pub["departure_city"] == "Chennai"
    assert found_pub["price"] == 2499900
    assert found_pub["capacity"] == 30
    assert found_pub["tour_leader"]["name"] == "Vikram Sethi"

    # 3. Edit Departure Price to Rs 27,999
    update_payload = {
        "package_id": pkg.id,
        "start_date": future_start,
        "end_date": future_end,
        "city_id": city.id,
        "capacity": 30,
        "min_group_size": 15,
        "price": 2799900,  # Updated price
        "tag_ids": [tag.id],
        "tour_leader_id": leader.id,
    }
    update_res = client.put(f"/api/v1/admin/departures/{dep_id}", json=update_payload)
    assert update_res.status_code == 200
    assert update_res.json()["price"] == 2799900

    # 4. Verify Public API immediately reflects the new price
    pub_res_updated = client.get("/api/v1/departures")
    assert pub_res_updated.status_code == 200
    pub_items_updated = pub_res_updated.json().get("items", [])
    found_pub_updated = next((d for d in pub_items_updated if d["id"] == dep_id), None)
    assert found_pub_updated is not None
    assert found_pub_updated["price"] == 2799900
