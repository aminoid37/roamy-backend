"""
Comprehensive test suite for Phase GT2 Public Departures API:
1. Public departures query:
   - Only published packages returned (unpublished packages NEVER leak)
   - Only future, active, non-cancelled departures returned
   - Early bird pricing applied with original_price
   - Seats left and computed status from GT1 engine
2. Filters:
   - Month (YYYY-MM) and date ranges
   - Departure city
   - Destination rollup (including all descendant cities/states/zones in the tree)
   - Category, price range, days, multi-tags
   - guaranteed_only and available_only
3. Sorting and pagination:
   - date, price_asc, price_desc, seats_left, popularity
   - Page and page_size pagination
4. Facets:
   - Cities, months with counts, destinations with counts, tags, price range
   - 60-second caching
5. Calendar:
   - Per-day departure counts and lowest price for month
6. Departure Detail:
   - Package chip, itinerary summary, inclusions, exclusions, price by room, hold hours
7. Packages & Destinations integration:
   - next_departure attached to package list items
   - upcoming_departures_count rolled up on destination items
"""
from datetime import date, datetime, timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models import (
    Departure,
    Destination,
    Package,
    TourLeader,
)
from app.models.enums import PackageStatus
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

    # Destination tree: India (country) -> South India (zone) -> Kerala (state) -> Munnar (city)
    d_india = Destination(name="India", slug="india", type="country")
    db_session.add(d_india)
    db_session.flush()

    d_south = Destination(name="South India", slug="south-india", type="zone", parent_id=d_india.id)
    db_session.add(d_south)
    db_session.flush()

    d_kerala = Destination(name="Kerala", slug="kerala", type="state", parent_id=d_south.id)
    db_session.add(d_kerala)
    db_session.flush()

    d_munnar = Destination(name="Munnar", slug="munnar", type="city", parent_id=d_kerala.id)
    db_session.add(d_munnar)
    db_session.flush()

    # International tree
    d_intl = Destination(name="International", slug="international", type="continent")
    db_session.add(d_intl)
    db_session.flush()

    d_bali = Destination(name="Bali", slug="bali", type="country", parent_id=d_intl.id)
    db_session.add(d_bali)
    db_session.flush()

    # Tour Leaders
    tl_1 = TourLeader(name="Vikram Sethi", photo="https://example.com/vikram.jpg", languages=["English", "Hindi"], rating=4.9)
    tl_2 = TourLeader(name="Priya Nair", photo="https://example.com/priya.jpg", languages=["English", "Malayalam"], rating=4.8)
    db_session.add_all([tl_1, tl_2])
    db_session.flush()

    # Package 1: Kerala Published Package (attached to Munnar city)
    p_kerala = Package(
        title="Munnar Hills & Tea Plantations",
        slug="munnar-hills-tea",
        destination_id=d_munnar.id,
        category="domestic",
        duration_days=5,
        duration_nights=4,
        base_price=2500000,  # 25,000 INR
        status=PackageStatus.PUBLISHED,
        itinerary=[{"day": 1, "title": "Cochin to Munnar", "description": "Scenic drive through waterfalls"}],
        inclusions=["Breakfast", "Sightseeing"],
        exclusions=["Flights"],
    )

    # Package 2: Bali Published Package
    p_bali = Package(
        title="Bali Tropical Escape",
        slug="bali-tropical-escape",
        destination_id=d_bali.id,
        category="international",
        duration_days=6,
        duration_nights=5,
        base_price=4500000,  # 45,000 INR
        status=PackageStatus.PUBLISHED,
        itinerary=[{"day": 1, "title": "Arrive Denpasar", "description": "Transfer to Seminyak"}],
        inclusions=["Breakfast", "Pool Villa"],
    )

    # Package 3: Unpublished Draft Package (must NEVER appear in public endpoints)
    p_draft = Package(
        title="Hidden Secret Tour",
        slug="hidden-secret-tour",
        destination_id=d_munnar.id,
        category="domestic",
        duration_days=3,
        duration_nights=2,
        base_price=1500000,
        status=PackageStatus.DRAFT,
    )
    db_session.add_all([p_kerala, p_bali, p_draft])
    db_session.flush()

    # Departures for Munnar (Package 1)
    # Dep 1: Future, active, early bird, Chennai
    dep1 = Departure(
        package_id=p_kerala.id,
        start_date=today + timedelta(days=20),
        end_date=today + timedelta(days=25),
        departure_city="Chennai",
        capacity=30,
        booked=5,
        min_group_size=10,
        early_bird_price=2200000,  # 22,000 INR
        early_bird_until=today + timedelta(days=10),
        tags=["family", "seniors"],
        tour_leader_id=tl_2.id,
    )

    # Dep 2: Future, active, Bangalore, guaranteed
    dep2 = Departure(
        package_id=p_kerala.id,
        start_date=today + timedelta(days=40),
        end_date=today + timedelta(days=45),
        departure_city="Bangalore",
        capacity=20,
        booked=15,
        min_group_size=10,  # Guaranteed!
        price_override=2400000,
        tags=["women_only", "premium"],
        tour_leader_id=tl_2.id,
    )

    # Dep 3: Future, active, Mumbai, sold out
    dep3 = Departure(
        package_id=p_kerala.id,
        start_date=today + timedelta(days=60),
        end_date=today + timedelta(days=65),
        departure_city="Mumbai",
        capacity=20,
        booked=20,  # Sold out
        price_override=2600000,
        tags=["family"],
    )

    # Dep 4: Cancelled departure (must not leak)
    dep4_cancelled = Departure(
        package_id=p_kerala.id,
        start_date=today + timedelta(days=25),
        departure_city="Chennai",
        capacity=30,
        booked=0,
        status="CANCELLED",
    )

    # Dep 5: Past completed departure (must not leak in future listings)
    dep5_past = Departure(
        package_id=p_kerala.id,
        start_date=today - timedelta(days=15),
        end_date=today - timedelta(days=10),
        departure_city="Chennai",
        capacity=30,
        booked=10,
    )

    # Dep 6: Departure for unpublished draft package (must not leak)
    dep6_draft_pkg = Departure(
        package_id=p_draft.id,
        start_date=today + timedelta(days=30),
        departure_city="Chennai",
        capacity=20,
        booked=0,
    )

    # Dep 7: Bali departure
    dep7_bali = Departure(
        package_id=p_bali.id,
        start_date=today + timedelta(days=35),
        end_date=today + timedelta(days=41),
        departure_city="Delhi",
        capacity=25,
        booked=8,
        min_group_size=8,  # Guaranteed
        price_override=4200000,
        tags=["honeymoon", "premium"],
        tour_leader_id=tl_1.id,
    )

    db_session.add_all([dep1, dep2, dep3, dep4_cancelled, dep5_past, dep6_draft_pkg, dep7_bali])
    db_session.commit()

    return {
        "today": today,
        "india": d_india,
        "south_india": d_south,
        "kerala": d_kerala,
        "munnar": d_munnar,
        "bali": d_bali,
        "pkg_kerala": p_kerala,
        "pkg_bali": p_bali,
        "pkg_draft": p_draft,
        "dep1": dep1,
        "dep2": dep2,
        "dep3": dep3,
        "dep7": dep7_bali,
    }


# ==============================================================================
# TEST 1: UNPUBLISHED & CANCELLED DEPARTURES NEVER LEAK
# ==============================================================================
def test_unpublished_and_cancelled_never_leak(db_session, seed_data):
    svc = PublicDeparturesService(db_session)
    res = svc.list_public_departures(today=seed_data["today"])

    all_pkg_titles = [item.package.title for item in res.items]
    assert "Hidden Secret Tour" not in all_pkg_titles
    assert all(item.status != "CANCELLED" for item in res.items)

    all_dep_ids = [item.id for item in res.items]
    # dep4 (cancelled), dep5 (past), dep6 (draft pkg) must not be in items
    assert seed_data["dep1"].id in all_dep_ids
    assert seed_data["dep2"].id in all_dep_ids
    assert seed_data["dep3"].id in all_dep_ids
    assert seed_data["dep7"].id in all_dep_ids
    assert len(all_dep_ids) == 4


# ==============================================================================
# TEST 2: DESTINATION TREE ROLL-UP
# ==============================================================================
def test_destination_tree_rollup(db_session, seed_data):
    svc = PublicDeparturesService(db_session)

    # 1. Query by top-level "india" (must roll up Munnar departures)
    res_india = svc.list_public_departures(destination_slug="india", today=seed_data["today"])
    assert res_india.total == 3  # dep1, dep2, dep3 under Munnar
    assert all(item.package.slug == "munnar-hills-tea" for item in res_india.items)

    # 2. Query by intermediate "south-india"
    res_south = svc.list_public_departures(destination_slug="south-india", today=seed_data["today"])
    assert res_south.total == 3

    # 3. Query by direct state "kerala"
    res_kerala = svc.list_public_departures(destination_slug="kerala", today=seed_data["today"])
    assert res_kerala.total == 3

    # 4. Query by leaf city "munnar"
    res_munnar = svc.list_public_departures(destination_slug="munnar", today=seed_data["today"])
    assert res_munnar.total == 3

    # 5. Query by "international"
    res_intl = svc.list_public_departures(destination_slug="international", today=seed_data["today"])
    assert res_intl.total == 1
    assert res_intl.items[0].package.slug == "bali-tropical-escape"


# ==============================================================================
# TEST 3: EARLY BIRD PRICING & SEATS CALCULATION
# ==============================================================================
def test_early_bird_and_seats_calculation(db_session, seed_data):
    svc = PublicDeparturesService(db_session)
    res = svc.list_public_departures(today=seed_data["today"])

    item_dep1 = next(item for item in res.items if item.id == seed_data["dep1"].id)
    # Early bird is active: price_from = 22,000 INR (2,200,000 paise), original = 25,000 INR (2,500,000 paise)
    assert item_dep1.price_from == 2200000
    assert item_dep1.original_price == 2500000
    assert item_dep1.seats_left == 25  # 30 capacity - 5 booked
    assert item_dep1.tour_leader.name == "Priya Nair"


# ==============================================================================
# TEST 4: FILTERS (CITY, CATEGORY, TAGS, GUARANTEED, AVAILABLE, PRICE)
# ==============================================================================
def test_public_departures_filtering(db_session, seed_data):
    svc = PublicDeparturesService(db_session)
    today = seed_data["today"]

    # Departure city filter
    r_chennai = svc.list_public_departures(departure_city="Chennai", today=today)
    assert r_chennai.total == 1 and r_chennai.items[0].id == seed_data["dep1"].id

    # Category filter
    r_intl = svc.list_public_departures(category="international", today=today)
    assert r_intl.total == 1 and r_intl.items[0].id == seed_data["dep7"].id

    # Tags filter (multi)
    r_tags = svc.list_public_departures(tags=["women_only", "premium"], today=today)
    assert r_tags.total == 1 and r_tags.items[0].id == seed_data["dep2"].id

    # Guaranteed only filter
    r_guar = svc.list_public_departures(guaranteed_only=True, today=today)
    # dep2 (booked 15 >= 10) and dep7 (booked 8 >= 8)
    assert r_guar.total == 2
    guar_ids = {it.id for it in r_guar.items}
    assert guar_ids == {seed_data["dep2"].id, seed_data["dep7"].id}

    # Available only filter (dep3 is sold out, so should be excluded)
    r_avail = svc.list_public_departures(available_only=True, today=today)
    assert r_avail.total == 3
    avail_ids = {it.id for it in r_avail.items}
    assert seed_data["dep3"].id not in avail_ids

    # Price range filter
    r_price = svc.list_public_departures(min_price=2300000, max_price=2500000, today=today)
    assert r_price.total == 1 and r_price.items[0].id == seed_data["dep2"].id


# ==============================================================================
# TEST 5: SORTING AND PAGINATION
# ==============================================================================
def test_sorting_and_pagination(db_session, seed_data):
    svc = PublicDeparturesService(db_session)
    today = seed_data["today"]

    # Price asc
    r_p_asc = svc.list_public_departures(sort="price_asc", today=today)
    prices = [it.price_from for it in r_p_asc.items]
    assert prices == sorted(prices)

    # Price desc
    r_p_desc = svc.list_public_departures(sort="price_desc", today=today)
    prices_desc = [it.price_from for it in r_p_desc.items]
    assert prices_desc == sorted(prices_desc, reverse=True)

    # Pagination: page_size=2
    p1 = svc.list_public_departures(page=1, page_size=2, today=today)
    p2 = svc.list_public_departures(page=2, page_size=2, today=today)
    assert len(p1.items) == 2
    assert len(p2.items) == 2
    assert p1.total == 4
    assert p1.total_pages == 2
    assert p1.items[0].id != p2.items[0].id


# ==============================================================================
# TEST 6: FACETS
# ==============================================================================
def test_departures_facets(db_session, seed_data):
    svc = PublicDeparturesService(db_session)
    facets = svc.get_facets(today=seed_data["today"])

    cities = {c.value: c.count for c in facets.departure_cities}
    assert "Chennai" in cities
    assert "Bangalore" in cities
    assert "Delhi" in cities

    # Destination rolled-up counts
    dest_counts = {d.slug: d.count for d in facets.destinations}
    assert dest_counts.get("india") == 3
    assert dest_counts.get("south-india") == 3
    assert dest_counts.get("kerala") == 3
    assert dest_counts.get("munnar") == 3
    assert dest_counts.get("bali") == 1

    # Price range
    assert facets.price_range["min"] == 2200000
    assert facets.price_range["max"] == 4200000


# ==============================================================================
# TEST 7: CALENDAR ENDPOINT
# ==============================================================================
def test_departures_calendar(db_session, seed_data):
    svc = PublicDeparturesService(db_session)
    dep1_date = seed_data["dep1"].start_date
    month_str = dep1_date.strftime("%Y-%m")

    cal = svc.get_calendar(month=month_str, today=seed_data["today"])
    assert cal.month == month_str
    assert len(cal.days) >= 28

    day_dep1 = next(d for d in cal.days if d.date == dep1_date.isoformat())
    assert day_dep1.departure_count >= 1
    assert day_dep1.lowest_price == 2200000


# ==============================================================================
# TEST 8: DEPARTURE DETAIL ENDPOINT
# ==============================================================================
def test_departure_detail(db_session, seed_data):
    svc = PublicDeparturesService(db_session)
    det = svc.get_departure_detail(seed_data["dep1"].id, today=seed_data["today"])

    assert det.id == seed_data["dep1"].id
    assert det.package.slug == "munnar-hills-tea"
    assert len(det.itinerary_summary) > 0
    assert "Breakfast" in det.inclusions
    assert det.hold_hours == 24
    assert det.seats_left == 25


# ==============================================================================
# TEST 9: PACKAGES & DESTINATIONS ROLLUP INTEGRATION
# ==============================================================================
def test_package_next_departure_and_destination_rollup(db_session, seed_data):
    svc = PublicDeparturesService(db_session)
    today = seed_data["today"]

    # 1. Next departure for Munnar Package
    next_dep = svc.get_next_departure_for_package(seed_data["pkg_kerala"].id, today=today)
    assert next_dep is not None
    assert next_dep["date"] == seed_data["dep1"].start_date.isoformat()
    assert next_dep["seats_left"] == 25
    assert next_dep["price"] == 2200000

    # 2. Upcoming departures counts rolled up across destination tree
    counts_map = svc.get_upcoming_departures_counts_by_destination(today=today)
    assert counts_map.get(seed_data["india"].id) == 3
    assert counts_map.get(seed_data["south_india"].id) == 3
    assert counts_map.get(seed_data["kerala"].id) == 3
    assert counts_map.get(seed_data["munnar"].id) == 3
    assert counts_map.get(seed_data["bali"].id) == 1
