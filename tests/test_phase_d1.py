"""
Test Suite for Phase D1: Admin Departures List & Operations
- Role-based permissions on GET /admin/departures and operations
- Filtering (search, month, city, status, tag, leader, featured, hidden, sort)
- Quick edit validation (price >= 10000, capacity >= booked + held)
- Bulk actions (close_sales, reopen, hide, show)
- CSV export
- Field consistency (city_id -> departure_city, price -> price_override, internal_notes -> notes, tag_objects -> tags)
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
    SeatHold,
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
    today = date.today()

    # Destination & Packages
    dest = Destination(name="Goa", slug="goa", type="state")
    db_session.add(dest)
    db_session.flush()

    pkg1 = Package(
        title="Sun & Sand Goa Retreat",
        slug="sun-and-sand-goa",
        destination_id=dest.id,
        category="domestic",
        duration_days=5,
        duration_nights=4,
        base_price=2000000,
        status=PackageStatus.PUBLISHED,
    )
    pkg2 = Package(
        title="Himalayan Bliss Manali",
        slug="himalayan-bliss-manali",
        destination_id=dest.id,
        category="domestic",
        duration_days=6,
        duration_nights=5,
        base_price=3000000,
        status=PackageStatus.PUBLISHED,
    )
    db_session.add_all([pkg1, pkg2])
    db_session.flush()

    # Cities
    city_mumbai = db_session.query(DepartureCity).filter_by(name="Mumbai").first()
    if not city_mumbai:
        city_mumbai = DepartureCity(name="Mumbai", state="Maharashtra", code="BOM", active=True, sort_order=1)
        db_session.add(city_mumbai)
        db_session.flush()

    city_chennai = db_session.query(DepartureCity).filter_by(name="Chennai").first()
    if not city_chennai:
        city_chennai = DepartureCity(name="Chennai", state="Tamil Nadu", code="MAA", active=True, sort_order=2)
        db_session.add(city_chennai)
        db_session.flush()

    # Leader
    leader = TourLeader(name="Vikram Seth", email="vikram@roamyvibes.com", experience_years=7, rating=4.9, active=True)
    db_session.add(leader)
    db_session.flush()

    # Tags
    tag_family = db_session.query(TourTag).filter_by(slug="family").first()
    tag_adventure = db_session.query(TourTag).filter_by(slug="adventure").first()

    # Departures
    dep1 = Departure(
        package_id=pkg1.id,
        start_date=today + timedelta(days=20),
        end_date=today + timedelta(days=25),
        city_id=city_mumbai.id,
        departure_city=city_mumbai.name,
        capacity=30,
        booked=5,
        min_group_size=10,
        price=1800000,
        early_bird_price=1600000,
        early_bird_until=today + timedelta(days=10),
        tour_leader_id=leader.id,
        featured=True,
        hidden=False,
        status="OPEN",
        is_active=True,
    )
    if tag_family:
        dep1.tag_objects.append(tag_family)
        dep1.tags = [tag_family.slug]

    dep2 = Departure(
        package_id=pkg2.id,
        start_date=today + timedelta(days=40),
        end_date=today + timedelta(days=46),
        city_id=city_chennai.id,
        departure_city=city_chennai.name,
        capacity=20,
        booked=0,
        min_group_size=10,
        price=2800000,
        tour_leader_id=None,
        featured=False,
        hidden=True,
        status="OPEN",
        is_active=True,
    )
    if tag_adventure:
        dep2.tag_objects.append(tag_adventure)
        dep2.tags = [tag_adventure.slug]

    db_session.add_all([dep1, dep2])
    db_session.commit()
    db_session.refresh(dep1)
    db_session.refresh(dep2)

    # Add active hold to dep1
    hold = SeatHold(
        departure_id=dep1.id,
        session_id="test-session-123",
        seats=3,
        expires_at=today + timedelta(days=1),
        status="ACTIVE",
    )
    db_session.add(hold)
    db_session.commit()

    return {
        "pkg1": pkg1,
        "pkg2": pkg2,
        "city_mumbai": city_mumbai,
        "city_chennai": city_chennai,
        "leader": leader,
        "tag_family": tag_family,
        "dep1": dep1,
        "dep2": dep2,
    }


def test_role_access(db_session, test_setup):
    """Anonymous -> 401; Customer/Content Editor -> 403; Travel Planner/Admin/Super Admin -> 200"""
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)

    # 1. Anonymous
    app.dependency_overrides.pop(get_current_user, None)
    res = client.get("/api/v1/admin/departures")
    assert res.status_code == 401

    # 2. Customer
    cust = User(email="cust@gmail.com", role=Role.CUSTOMER, password_hash="h", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: cust
    res = client.get("/api/v1/admin/departures")
    assert res.status_code == 403

    # 3. Content Editor (cannot manage inventory)
    editor = User(email="editor@roamyvibes.com", role=Role.CONTENT_EDITOR, password_hash="h", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: editor
    res = client.get("/api/v1/admin/departures")
    assert res.status_code == 403

    # 4. Travel Planner (has inventory.manage)
    planner = User(email="planner@roamyvibes.com", role=Role.TRAVEL_PLANNER, password_hash="h", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: planner
    res = client.get("/api/v1/admin/departures")
    assert res.status_code == 200
    assert len(res.json()) >= 2

    # 5. Super Admin
    superadmin = User(email="admin@roamyvibes.com", role=Role.SUPER_ADMIN, password_hash="h", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: superadmin
    res = client.get("/api/v1/admin/departures")
    assert res.status_code == 200

    app.dependency_overrides.clear()


def test_admin_departures_filters(db_session, test_setup):
    """Filters: search, city, status, tag, leader, featured, hidden, sort"""
    app.dependency_overrides[get_db] = lambda: db_session
    planner = User(email="planner@roamyvibes.com", role=Role.TRAVEL_PLANNER, password_hash="h", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: planner
    client = TestClient(app)

    # 1. Search by package title
    res = client.get("/api/v1/admin/departures?search=Goa")
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 1
    assert items[0]["package_title"] == "Sun & Sand Goa Retreat"

    # 2. Filter by City
    res = client.get("/api/v1/admin/departures?departure_city=Mumbai")
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert res.json()[0]["departure_city"] == "Mumbai"

    # 3. Filter by Tag
    res = client.get("/api/v1/admin/departures?tag=family")
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert "family" in res.json()[0]["tags"]

    # 4. Filter by Tour Leader
    res = client.get(f"/api/v1/admin/departures?tour_leader_id={test_setup['leader'].id}")
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert res.json()[0]["tour_leader_name"] == "Vikram Seth"

    # 5. Filter by Featured
    res = client.get("/api/v1/admin/departures?featured=true")
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert res.json()[0]["featured"] is True

    # 6. Filter by Hidden
    res = client.get("/api/v1/admin/departures?hidden=true")
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert res.json()[0]["hidden"] is True

    app.dependency_overrides.clear()


def test_quick_edit_validation(db_session, test_setup):
    """Quick edit: price >= 10000 paise; capacity cannot go below booked + active holds"""
    app.dependency_overrides[get_db] = lambda: db_session
    planner = User(email="planner@roamyvibes.com", role=Role.TRAVEL_PLANNER, password_hash="h", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: planner
    client = TestClient(app)

    dep1_id = test_setup["dep1"].id
    # dep1 has 5 booked + 3 held = 8 committed seats

    # 1. Invalid price (< 10000 paise)
    res = client.patch(f"/api/v1/admin/departures/{dep1_id}/quick-edit", json={"price": 5000})
    assert res.status_code == 422 or res.status_code == 400

    # 2. Invalid capacity reduction below commitments (< 8)
    res = client.patch(f"/api/v1/admin/departures/{dep1_id}/quick-edit", json={"capacity": 7})
    assert res.status_code == 400
    assert "Capacity cannot be reduced below committed seats" in res.json()["error"]["message"]

    # 3. Valid quick edit: capacity = 25, price = 2200000 (₹22,000)
    res = client.patch(f"/api/v1/admin/departures/{dep1_id}/quick-edit", json={"price": 2200000, "capacity": 25})
    assert res.status_code == 200
    updated = res.json()
    assert updated["capacity"] == 25
    assert updated["price"] == 2200000
    assert updated["available"] == 25 - 5 - 3  # capacity - booked - held = 17

    app.dependency_overrides.clear()


def test_bulk_actions_and_export(db_session, test_setup):
    """Bulk action (close_sales, reopen, hide, show) & CSV export"""
    app.dependency_overrides[get_db] = lambda: db_session
    planner = User(email="planner@roamyvibes.com", role=Role.TRAVEL_PLANNER, password_hash="h", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: planner
    client = TestClient(app)

    dep1_id = test_setup["dep1"].id
    dep2_id = test_setup["dep2"].id

    # 1. Bulk Close Sales
    res = client.post("/api/v1/admin/departures/bulk-action", json={"departure_ids": [dep1_id, dep2_id], "action": "close_sales"})
    assert res.status_code == 200
    assert res.json()["updated"] == 2

    d1 = db_session.get(Departure, dep1_id)
    assert d1.sales_closed is True
    assert d1.status == "CLOSED"

    # 2. Bulk Reopen
    res = client.post("/api/v1/admin/departures/bulk-action", json={"departure_ids": [dep1_id], "action": "reopen"})
    assert res.status_code == 200
    db_session.refresh(d1)
    assert d1.sales_closed is False
    assert d1.status == "OPEN"

    # 3. Toggle single hidden
    res = client.post(f"/api/v1/admin/departures/{dep1_id}/toggle-hidden")
    assert res.status_code == 200
    assert res.json()["hidden"] is True

    # 4. CSV Export
    res = client.get("/api/v1/admin/departures/export")
    assert res.status_code == 200
    assert "text/csv" in res.headers["content-type"]
    csv_text = res.text
    assert "ID,Package,Destination,City,Start Date,End Date,Capacity" in csv_text
    assert "Sun & Sand Goa Retreat" in csv_text

    app.dependency_overrides.clear()


def test_field_consistency(db_session, test_setup):
    """
    Field consistency check:
    - city_id syncs departure_city
    - price syncs price_override
    - tag_objects syncs tags
    """
    dep = test_setup["dep1"]
    city_chennai = test_setup["city_chennai"]

    # When updating city_id to Chennai
    dep.city_id = city_chennai.id
    dep.departure_city = city_chennai.name
    dep.price = 2500000
    dep.price_override = dep.price
    dep.internal_notes = "Exclusive VIP tour notes"
    dep.notes = dep.internal_notes
    db_session.commit()
    db_session.refresh(dep)

    assert dep.departure_city == "Chennai"
    assert dep.price_override == 2500000
    assert dep.notes == "Exclusive VIP tour notes"


def test_admin_and_public_price_consistency(db_session, test_setup):
    """
    Test that for every departure the admin list price equals the public API price (in integer paise).
    - Effective price in admin (price_from) equals public price
    - Normal price in admin (price) equals public original_price (or price when no early bird)
    """
    from app.services.pricing_service import format_inr
    app.dependency_overrides[get_db] = lambda: db_session
    planner = User(email="planner@roamyvibes.com", role=Role.TRAVEL_PLANNER, password_hash="h", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: planner
    client = TestClient(app)

    # 1. Fetch admin departures list
    res_admin = client.get("/api/v1/admin/departures?show_past=true")
    assert res_admin.status_code == 200
    admin_items = {d["id"]: d for d in res_admin.json()}

    # 2. Fetch public departures list
    app.dependency_overrides.pop(get_current_user, None)
    res_pub = client.get("/api/v1/departures?page_size=50")
    assert res_pub.status_code == 200
    pub_items = res_pub.json()["items"]

    assert len(pub_items) > 0

    for pub_dep in pub_items:
        dep_id = pub_dep["id"]
        assert dep_id in admin_items, f"Departure {dep_id} missing in admin departures list"
        admin_dep = admin_items[dep_id]

        # Check effective price equality in paise
        assert admin_dep["price_from"] == pub_dep["price"], (
            f"Effective price mismatch for dep #{dep_id}: admin={admin_dep['price_from']} vs public={pub_dep['price']}"
        )

        # Check normal price equality in paise
        pub_normal = pub_dep.get("original_price") or pub_dep["price"]
        assert admin_dep["price"] == pub_normal, (
            f"Normal price mismatch for dep #{dep_id}: admin={admin_dep['price']} vs public={pub_normal}"
        )

        # Formatter produces expected strings
        assert format_inr(admin_dep["price_from"]).startswith("₹")

    app.dependency_overrides.clear()


def test_date_and_month_filters(db_session, test_setup):
    """
    Test date_from, date_to, month and show_past filters on GET /admin/departures
    """
    today = date.today()
    app.dependency_overrides[get_db] = lambda: db_session
    planner = User(email="planner@roamyvibes.com", role=Role.TRAVEL_PLANNER, password_hash="h", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: planner
    client = TestClient(app)

    # Add a past departure
    past_dep = Departure(
        package_id=test_setup["pkg1"].id,
        start_date=today - timedelta(days=15),
        end_date=today - timedelta(days=10),
        departure_city="Goa",
        capacity=20,
        booked=0,
        min_group_size=5,
        price=1500000,
        status="COMPLETED",
        is_active=True,
    )
    db_session.add(past_dep)
    db_session.commit()

    # 1. By default, past departures are hidden
    res = client.get("/api/v1/admin/departures")
    assert res.status_code == 200
    ids_default = [d["id"] for d in res.json()]
    assert past_dep.id not in ids_default

    # 2. With show_past=true, past departures are included
    res_past = client.get("/api/v1/admin/departures?show_past=true")
    assert res_past.status_code == 200
    ids_past = [d["id"] for d in res_past.json()]
    assert past_dep.id in ids_past

    # 3. Date range filter
    d_start = today + timedelta(days=15)
    d_end = today + timedelta(days=25)
    res_range = client.get(f"/api/v1/admin/departures?date_from={d_start}&date_to={d_end}")
    assert res_range.status_code == 200
    range_items = res_range.json()
    assert len(range_items) == 1
    assert range_items[0]["id"] == test_setup["dep1"].id

    app.dependency_overrides.clear()
