import pytest
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.base import Base
from app.models import (
    Departure, Package, Destination, User, SeatHold, Waitlist, NotifyRequest, GroupRequest, Booking
)
from app.models.enums import Role, BookingStatus, PackageStatus
from app.services.departure_service import (
    DepartureService,
    get_active_holds_count,
    compute_available_seats,
    promote_waitlist_for_departure,
    notify_matching_requests,
)
from app.services.booking_service import BookingService
from app.schemas.booking import BookingIn, PaymentIn
from app.exceptions.errors import BadRequestError, ConflictError


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def sample_gt6_data(db_session):
    # Destination
    dest = Destination(name="Kerala GT6", slug="kerala-gt6", type="state")
    db_session.add(dest)
    db_session.flush()

    # Package
    pkg = Package(
        title="Wayanad Group Tour",
        slug="wayanad-group-tour",
        destination_id=dest.id,
        category="domestic",
        status=PackageStatus.PUBLISHED,
        base_price=1000000, # 10,000 INR
        duration_days=4,
        duration_nights=3,
    )
    db_session.add(pkg)
    db_session.flush()

    # Departure with capacity 10
    start = date.today() + timedelta(days=20)
    end = start + timedelta(days=4)
    dep = Departure(
        package_id=pkg.id,
        departure_city="Bengaluru",
        start_date=start,
        end_date=end,
        capacity=10,
        booked=0,
        min_group_size=4,
        price_override=950000,
        price_by_room={
            "twin": 950000,
            "triple": 850000,
            "single_supplement": 300000,
            "child_with_bed": 700000,
            "child_no_bed": 400000,
        },
        is_active=True,
    )
    db_session.add(dep)

    # Customer user
    cust = User(
        name="John Doe",
        email="john.doe.gt6@example.com",
        mobile="9876543210",
        password_hash="hash",
        role=Role.CUSTOMER,
        is_active=True,
    )
    # Sales Executive
    sales = User(
        name="Sales Officer",
        email="sales.gt6@example.com",
        mobile="9876500000",
        password_hash="hash",
        role=Role.SALES_EXECUTIVE,
        is_active=True,
    )
    db_session.add_all([cust, sales])
    db_session.commit()
    db_session.refresh(dep)
    db_session.refresh(cust)
    db_session.refresh(sales)
    return {"dest": dest, "pkg": pkg, "dep": dep, "cust": cust, "sales": sales}


def test_hold_creation_and_limit(db_session, sample_gt6_data):
    dep = sample_gt6_data["dep"]
    service = DepartureService(db_session)

    # Test limit: seats > max_seats_per_hold (9) raises BadRequestError
    with pytest.raises(BadRequestError):
        service.create_hold(departure_id=dep.id, seats=10, session_id="sess_1")

    # Valid hold: 4 seats
    hold = service.create_hold(departure_id=dep.id, seats=4, session_id="sess_1")
    assert hold.id is not None
    assert hold.status == "ACTIVE"
    assert hold.seats == 4

    active_holds = get_active_holds_count(db_session, dep.id)
    assert active_holds == 4
    avail = compute_available_seats(dep, active_holds)
    assert avail == 6


def test_one_active_hold_per_user_or_session(db_session, sample_gt6_data):
    dep = sample_gt6_data["dep"]
    service = DepartureService(db_session)

    # First hold with sess_abc
    h1 = service.create_hold(departure_id=dep.id, seats=2, session_id="sess_abc")
    assert h1.status == "ACTIVE"
    assert get_active_holds_count(db_session, dep.id) == 2

    # Second hold with same sess_abc releases first hold
    h2 = service.create_hold(departure_id=dep.id, seats=3, session_id="sess_abc")
    db_session.refresh(h1)
    assert h1.status == "RELEASED"
    assert h2.status == "ACTIVE"
    assert get_active_holds_count(db_session, dep.id) == 3


def test_hold_conversion_into_booking(db_session, sample_gt6_data):
    dep = sample_gt6_data["dep"]
    pkg = sample_gt6_data["pkg"]
    cust = sample_gt6_data["cust"]
    dep_svc = DepartureService(db_session)
    booking_svc = BookingService(db_session)

    hold = dep_svc.create_hold(departure_id=dep.id, seats=2, session_id="sess_convert", user_id=cust.id)

    b_in = BookingIn(
        package_id=pkg.id,
        departure_id=dep.id,
        hold_id=hold.id,
        payment_plan="FULL",
        adults=2,
        children=0,
        room_type="twin",
        travellers=[
            {"name": "Traveller 1", "age": 28, "gender": "M"},
            {"name": "Traveller 2", "age": 27, "gender": "F"},
        ],
    )
    booking = booking_svc.create(cust, b_in)
    assert booking.id is not None
    assert booking.departure_id == dep.id

    db_session.refresh(hold)
    assert hold.status == "CONVERTED"
    db_session.refresh(dep)
    assert dep.booked == 2


def test_cancellation_frees_seats_and_promotes_waitlist(db_session, sample_gt6_data):
    dep = sample_gt6_data["dep"]
    pkg = sample_gt6_data["pkg"]
    cust = sample_gt6_data["cust"]
    dep_svc = DepartureService(db_session)
    booking_svc = BookingService(db_session)

    # Fill all 10 seats
    dep.booked = 8
    db_session.commit()

    # Create a 2-seat booking
    b_in = BookingIn(
        package_id=pkg.id,
        departure_id=dep.id,
        adults=2,
        children=0,
    )
    booking = booking_svc.create(cust, b_in)
    db_session.refresh(dep)
    assert dep.booked == 10  # Sold out

    # Add a person to waitlist for 2 seats
    wl = Waitlist(
        departure_id=dep.id,
        name="Waitlist Hero",
        mobile="9998887776",
        email="hero@waitlist.com",
        seats=2,
        status="WAITING",
    )
    db_session.add(wl)
    db_session.commit()

    # Cancel the booking
    booking_svc.cancel(cust, booking.id, reason="Traveler change of plans")
    db_session.refresh(booking)
    assert booking.status == BookingStatus.CANCELLED
    db_session.refresh(dep)
    assert dep.booked == 8

    # Waitlist person should now be NOTIFIED with priority expires in 12 hours
    db_session.refresh(wl)
    assert wl.status == "NOTIFIED"
    assert wl.notified_at is not None
    assert wl.priority_expires_at is not None


def test_group_request_lead_assigned_to_sales(db_session, sample_gt6_data):
    sales = sample_gt6_data["sales"]
    from app.api.v1.departures import create_group_request
    from app.schemas.group_tour import GroupRequestIn

    req_in = GroupRequestIn(
        name="Corporate Team",
        mobile="9123456780",
        destination="Kerala",
        people=15,
        preferred_dates="Next Month",
        notes="Corporate offsite with team building",
    )
    res = create_group_request(req_in, db=db_session)
    assert res.id is not None
    assert res.lead_id is not None

    from app.models import Lead
    lead = db_session.get(Lead, res.lead_id)
    assert lead is not None
    assert lead.source == "GROUP_REQUEST"
    assert lead.assigned_to == sales.id


def test_notify_request_creates_lead(db_session, sample_gt6_data):
    pkg = sample_gt6_data["pkg"]
    from app.api.v1.departures import create_notify_request
    from app.schemas.group_tour import NotifyRequestIn

    req_in = NotifyRequestIn(
        package_id=pkg.id,
        email="notify_user@example.com",
        mobile="9887766554",
        month="2026-12",
    )
    res = create_notify_request(req_in, db=db_session)
    assert res.id is not None

    from app.models import Lead
    lead = db_session.query(Lead).filter(Lead.email == "notify_user@example.com").first()
    assert lead is not None
    assert lead.source == "NOTIFY_ME"


def test_invoice_html_rendering(db_session, sample_gt6_data):
    dep = sample_gt6_data["dep"]
    pkg = sample_gt6_data["pkg"]
    cust = sample_gt6_data["cust"]
    booking_svc = BookingService(db_session)

    b_in = BookingIn(
        package_id=pkg.id,
        departure_id=dep.id,
        adults=2,
        children=1,
        room_type="twin",
        travellers=[
            {"name": "Alice", "age": 30, "gender": "F"},
            {"name": "Bob", "age": 32, "gender": "M"},
            {"name": "Charlie", "age": 7, "gender": "M"},
        ],
    )
    booking = booking_svc.create(cust, b_in)

    from app.api.v1.bookings import get_booking_invoice
    resp = get_booking_invoice(booking.id, db=db_session, user=cust)
    assert resp.status_code == 200
    html_content = resp.body.decode("utf-8")
    assert "TAX INVOICE" in html_content
    assert booking.reference in html_content
    assert "Alice" in html_content
    assert "Bob" in html_content
    assert "Roamy Vibes" in html_content
