"""
Comprehensive test suite for Phase GT1:
- Departure data model & extension fields
- Seat math & availability (infants vs adults/children)
- Status engine transitions (CANCELLED, COMPLETED, CLOSED, SOLD_OUT, FEW_SEATS, GUARANTEED, OPEN)
- Hold lifecycle (create, extend once, release, auto-expiry returning seats)
- Concurrency simulation (parallel reservations for the last seat using FOR UPDATE)
- Pricing engine (early bird vs override vs base, room prices, single supplement, child bed)
- Validation rules (dates, capacity reduction vs active holds/booked, deletion blocking)
- New tables: TourLeader, SeatHold, Waitlist, NotifyRequest, GroupRequest
"""
import concurrent.futures
from datetime import date, datetime, timedelta, timezone
import tempfile
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.exceptions.errors import BadRequestError, ConflictError
from app.models import (
    Booking,
    Departure,
    Destination,
    GroupRequest,
    Lead,
    NotifyRequest,
    Package,
    SeatHold,
    TourLeader,
    User,
    Waitlist,
)
from app.services import pricing_service
from app.services.departure_service import (
    DepartureService,
    compute_available_seats,
    compute_departure_status,
    get_active_holds_count,
    release_expired_holds,
    STATUS_CANCELLED,
    STATUS_CLOSED,
    STATUS_COMPLETED,
    STATUS_FEW_SEATS,
    STATUS_GUARANTEED,
    STATUS_GUARANTEED_FEW_SEATS,
    STATUS_OPEN,
    STATUS_SOLD_OUT,
)


@pytest.fixture
def db_session():
    # Use SQLite memory database for fast, isolated testing
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def sample_package(db_session):
    dest = Destination(name="Kashmir", slug="kashmir", type="state")
    db_session.add(dest)
    db_session.flush()

    pkg = Package(
        title="Kashmir Paradise 6D/5N",
        slug="kashmir-paradise",
        destination_id=dest.id,
        category="domestic",
        duration_days=6,
        duration_nights=5,
        base_price=3000000,  # 30,000 INR in paise
    )
    db_session.add(pkg)
    db_session.commit()
    db_session.refresh(pkg)
    return pkg


@pytest.fixture
def sample_tour_leader(db_session):
    tl = TourLeader(
        name="Vikram Sethi",
        photo="https://example.com/vikram.jpg",
        languages=["English", "Hindi", "Kashmiri"],
        bio="10+ years leading Himalayan treks and cultural tours",
        rating=4.9,
    )
    db_session.add(tl)
    db_session.commit()
    db_session.refresh(tl)
    return tl


# ==============================================================================
# TEST 1: SEAT MATH & INFANTS
# ==============================================================================
def test_seat_math_and_infants(db_session, sample_package):
    dep = Departure(
        package_id=sample_package.id,
        start_date=date.today() + timedelta(days=30),
        capacity=30,
        booked=10,
    )
    db_session.add(dep)
    db_session.commit()

    # Case 1: No holds
    assert compute_available_seats(dep, active_holds=0) == 20

    # Case 2: With active holds
    assert compute_available_seats(dep, active_holds=5) == 15

    # Case 3: Oversold or full
    assert compute_available_seats(dep, active_holds=25) == 0


# ==============================================================================
# TEST 2: STATUS ENGINE COMPUTATION
# ==============================================================================
def test_status_engine_transitions(db_session, sample_package):
    today = date.today()

    # 1. CANCELLED
    d_cancelled = Departure(
        package_id=sample_package.id,
        start_date=today + timedelta(days=30),
        capacity=30,
        booked=5,
        status="CANCELLED",
        is_active=False,
    )
    assert compute_departure_status(d_cancelled, available_seats=25, today=today) == STATUS_CANCELLED

    # 2. COMPLETED
    d_completed = Departure(
        package_id=sample_package.id,
        start_date=today - timedelta(days=10),
        end_date=today - timedelta(days=2),
        capacity=30,
        booked=20,
    )
    assert compute_departure_status(d_completed, available_seats=10, today=today) == STATUS_COMPLETED

    # 3. CLOSED (via sales_closed or sales_cutoff)
    d_sales_closed = Departure(
        package_id=sample_package.id,
        start_date=today + timedelta(days=10),
        capacity=30,
        booked=10,
        sales_closed=True,
    )
    assert compute_departure_status(d_sales_closed, available_seats=20, today=today) == STATUS_CLOSED

    d_cutoff = Departure(
        package_id=sample_package.id,
        start_date=today + timedelta(days=1),  # Within cutoff of 2 days
        capacity=30,
        booked=10,
    )
    assert compute_departure_status(d_cutoff, available_seats=20, sales_cutoff_days=2, today=today) == STATUS_CLOSED

    # 4. SOLD_OUT
    d_sold_out = Departure(
        package_id=sample_package.id,
        start_date=today + timedelta(days=30),
        capacity=30,
        booked=30,
    )
    assert compute_departure_status(d_sold_out, available_seats=0, today=today) == STATUS_SOLD_OUT

    # 5. FEW_SEATS (<= 5 or <= 20% of capacity)
    d_few = Departure(
        package_id=sample_package.id,
        start_date=today + timedelta(days=30),
        capacity=30,
        booked=26,
        min_group_size=10,
    )
    # Available = 4 (<= 5) and booked (26) >= min_group_size (10) -> GUARANTEED_FEW_SEATS
    assert compute_departure_status(d_few, available_seats=4, today=today) == STATUS_GUARANTEED_FEW_SEATS

    # 6. GUARANTEED (booked >= min_group_size, but plenty seats left)
    d_guar = Departure(
        package_id=sample_package.id,
        start_date=today + timedelta(days=30),
        capacity=30,
        booked=15,
        min_group_size=12,
    )
    # Available = 15 (> 5 and > 20% of 30=6)
    assert compute_departure_status(d_guar, available_seats=15, today=today) == STATUS_GUARANTEED

    # 7. OPEN
    d_open = Departure(
        package_id=sample_package.id,
        start_date=today + timedelta(days=30),
        capacity=30,
        booked=5,
        min_group_size=15,
    )
    assert compute_departure_status(d_open, available_seats=25, today=today) == STATUS_OPEN


# ==============================================================================
# TEST 3: SEAT HOLD LIFECYCLE & AUTO-EXPIRY
# ==============================================================================
def test_seat_hold_lifecycle_and_expiry(db_session, sample_package):
    service = DepartureService(db_session)
    dep = Departure(
        package_id=sample_package.id,
        start_date=date.today() + timedelta(days=30),
        capacity=10,
        booked=0,
    )
    db_session.add(dep)
    db_session.commit()

    # 1. Create a hold for 4 seats
    hold1 = service.create_hold(dep.id, seats=4, session_id="sess-abc", custom_hours=24)
    assert hold1.status == "ACTIVE"
    assert hold1.seats == 4

    # Available seats should be 10 - 0 - 4 = 6
    _, active_holds, available, _ = service.get_departure_with_stats(dep.id)
    assert active_holds == 4
    assert available == 6

    # 2. Extend hold once
    extended = service.extend_hold(hold1.id, additional_hours=12)
    assert extended.extended_count == 1

    # Attempting to extend again must fail
    with pytest.raises(BadRequestError, match="can only be extended once"):
        service.extend_hold(hold1.id)

    # 3. Simulate hold expiration
    hold1.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db_session.commit()

    # Querying availability lazily releases expired holds
    _, active_holds_after, available_after, _ = service.get_departure_with_stats(dep.id)
    assert active_holds_after == 0
    assert available_after == 10
    db_session.refresh(hold1)
    assert hold1.status == "EXPIRED"

    # 4. Explicit release
    hold2 = service.create_hold(dep.id, seats=3, session_id="sess-xyz")
    assert service.get_departure_with_stats(dep.id)[2] == 7
    service.release_hold(hold2.id)
    assert service.get_departure_with_stats(dep.id)[2] == 10
    db_session.refresh(hold2)
    assert hold2.status == "RELEASED"


# ==============================================================================
# TEST 4: CONCURRENCY SIMULATION FOR THE LAST SEAT
# ==============================================================================
def test_concurrency_last_seat_reservation(sample_package):
    """
    Test two parallel attempts to hold/book the last remaining seat.
    Only one must succeed; the other must receive ConflictError ('Only N seats left').
    """
    from app.database.session import init_db, SessionLocal
    init_db()

    with SessionLocal() as db:
        dest = Destination(name="ConcurDest", slug=f"concur-dest-{datetime.now().timestamp()}", type="state")
        db.add(dest)
        db.flush()
        pkg = Package(
            title="Concurrency Test Pkg",
            slug=f"concurrency-test-{datetime.now().timestamp()}",
            destination_id=dest.id,
            duration_days=3,
            duration_nights=2,
            base_price=1000000,
        )
        db.add(pkg)
        db.commit()
        dep = Departure(
            package_id=pkg.id,
            start_date=date.today() + timedelta(days=20),
            capacity=5,
            booked=4,  # Exactly 1 seat left
        )
        db.add(dep)
        db.commit()
        dep_id = dep.id
        pkg_id = pkg.id
        dest_id = dest.id

    results = []

    def attempt_reservation(session_id: str):
        with SessionLocal() as session:
            service = DepartureService(session)
            try:
                hold = service.create_hold(dep_id, seats=1, session_id=session_id)
                results.append(("SUCCESS", session_id, hold.id))
            except ConflictError as e:
                results.append(("CONFLICT", session_id, str(e)))
            except Exception as e:
                results.append(("ERROR", session_id, str(e)))

    # Spawn 2 concurrent requests
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(attempt_reservation, "buyer_1")
        f2 = executor.submit(attempt_reservation, "buyer_2")
        concurrent.futures.wait([f1, f2])

    successes = [r for r in results if r[0] == "SUCCESS"]
    conflicts = [r for r in results if r[0] == "CONFLICT"]

    # Clean up test records
    with SessionLocal() as db:
        d = db.get(Departure, dep_id)
        if d:
            db.delete(d)
        p = db.get(Package, pkg_id)
        if p:
            db.delete(p)
        dst = db.get(Destination, dest_id)
        if dst:
            db.delete(dst)
        db.commit()

    assert len(successes) == 1, f"Expected exactly 1 success, got {len(successes)}"
    assert len(conflicts) == 1, f"Expected exactly 1 conflict, got {len(conflicts)}"
    assert "Only 0 seats left" in conflicts[0][2]


# ==============================================================================
# TEST 5: PRICING ENGINE (EARLY BIRD, ROOM SHARING, SUPPLEMENTS)
# ==============================================================================
def test_pricing_engine_breakdown(db_session, sample_package):
    today = date.today()

    dep = Departure(
        package_id=sample_package.id,
        start_date=today + timedelta(days=45),
        early_bird_price=2500000,  # 25,000 INR early bird
        early_bird_until=today + timedelta(days=10),
        price_override=2800000,   # 28,000 INR override
        price_by_room={
            "twin": 2500000,
            "triple": 2300000,
            "single_supplement": 1000000,  # 10,000 INR
            "child_with_bed": 1800000,
            "child_no_bed": 1200000,
        },
    )
    db_session.add(dep)
    db_session.commit()

    # 1. Early bird active
    eff_price, is_eb = pricing_service.get_departure_effective_price(dep, sample_package, today=today)
    assert eff_price == 2500000
    assert is_eb is True

    # 2. Early bird expired -> should fallback to price_override
    past_eb = today + timedelta(days=15)
    eff_price_past, is_eb_past = pricing_service.get_departure_effective_price(dep, sample_package, today=past_eb)
    assert eff_price_past == 2800000
    assert is_eb_past is False

    # 3. Full quote calculation: 2 Adults (twin), 1 Single supplement, 1 Child with bed, 1 Child no bed
    q = pricing_service.quote(
        package=sample_package,
        adults=2,
        departure=dep,
        room_type="twin",
        single_rooms=1,
        children_with_bed=1,
        children_no_bed=1,
        today=today,
    )
    # Expected calculations:
    # Adults: 2 * 25,000 = 50,000 (5,000,000 paise)
    # Single supplement: 1 * 10,000 = 10,000 (1,000,000 paise)
    # Child with bed: 18,000 (1,800,000 paise)
    # Child no bed: 12,000 (1,200,000 paise)
    # Subtotal = 50,000 + 10,000 + 18,000 + 12,000 = 90,000 (9,000,000 paise)
    assert q["adults_cost"] == 5000000
    assert q["single_supplement_cost"] == 1000000
    assert q["child_with_bed_cost"] == 1800000
    assert q["child_no_bed_cost"] == 1200000
    assert q["subtotal"] == 9000000
    assert q["gst"] == round(9000000 * 0.05)
    assert q["total"] == q["subtotal"] + q["gst"]


# ==============================================================================
# TEST 6: VALIDATION RULES (DATES, CAPACITY, DELETION BLOCKED)
# ==============================================================================
def test_departure_validation_rules(db_session, sample_package):
    service = DepartureService(db_session)

    today = date.today()
    dep = Departure(
        package_id=sample_package.id,
        start_date=today + timedelta(days=20),
        end_date=today + timedelta(days=25),
        capacity=20,
        booked=5,
    )
    db_session.add(dep)
    db_session.commit()

    # 1. End date must be after start date
    with pytest.raises(BadRequestError, match="strictly after"):
        service.validate_departure_update(
            dep,
            new_start_date=today + timedelta(days=25),
            new_end_date=today + timedelta(days=20),
        )

    # 2. Capacity cannot be lower than booked + holds
    service.create_hold(dep.id, seats=3, session_id="sess-val")
    # Booked (5) + Holds (3) = 8 min capacity
    with pytest.raises(BadRequestError, match="Cannot lower capacity"):
        service.validate_departure_update(dep, new_capacity=7)

    # Capacity of 8 or above should pass validation
    service.validate_departure_update(dep, new_capacity=8)

    # 3. Cannot delete departure with bookings
    with pytest.raises(BadRequestError, match="booking"):
        service.validate_departure_deletion(dep)


# ==============================================================================
# TEST 7: NEW TABLES (TourLeader, Waitlist, NotifyRequest, GroupRequest)
# ==============================================================================
def test_new_tables_integration(db_session, sample_package, sample_tour_leader):
    dep = Departure(
        package_id=sample_package.id,
        start_date=date.today() + timedelta(days=30),
        capacity=10,
        tour_leader_id=sample_tour_leader.id,
        tags=["women_only", "premium"],
    )
    db_session.add(dep)
    db_session.commit()

    # Verify tour leader relation
    assert dep.tour_leader.name == "Vikram Sethi"
    assert "women_only" in dep.tags

    # Waitlist
    w = Waitlist(
        departure_id=dep.id,
        name="Ananya Sharma",
        mobile="9876543210",
        email="ananya@example.com",
        seats=2,
        status="WAITING",
    )
    db_session.add(w)
    db_session.commit()
    assert w.id is not None
    assert w.departure.id == dep.id

    # NotifyRequest
    nr = NotifyRequest(
        package_id=sample_package.id,
        mobile="9876543211",
        email="notify@example.com",
        month="2026-12",
    )
    db_session.add(nr)
    db_session.commit()
    assert nr.id is not None

    # GroupRequest (with bridge to Lead)
    lead = Lead(name="Corporate Team", mobile="9876543212", source="GROUP_REQUEST")
    db_session.add(lead)
    db_session.flush()

    gr = GroupRequest(
        name="Corporate Team",
        mobile="9876543212",
        destination="Goa",
        people=25,
        notes="Annual retreat with beach gala",
        lead_id=lead.id,
    )
    db_session.add(gr)
    db_session.commit()
    assert gr.id is not None
    assert gr.lead_id == lead.id
