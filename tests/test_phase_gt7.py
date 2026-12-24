"""
Comprehensive test suite for Phase GT7:
- Scheduled functions with controllable clock (ref_time)
- Hold expiry & waitlist promotion
- 6h hold expiry reminder
- T-14 departures at risk alert
- Minimum group size guaranteed notification
- T-7 & T-1 travel briefings
- Sales cutoff & completion
- Strict idempotency (duplicate prevention via MessageLog)
- Group departures reporting & CSV export
- Group announcement broadcast
- Tour leader assignment notification
"""
from datetime import date, datetime, timedelta, timezone
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models import (
    Departure, Package, Destination, User, SeatHold, Waitlist, Booking, TourLeader, MessageLog
)
from app.models.enums import Role, BookingStatus, PackageStatus
from app.services.group_tour_jobs import (
    run_all_group_checks,
    release_expired_holds_job,
    remind_holders_before_expiry_job,
    check_departures_at_risk_t14_job,
    mark_guaranteed_and_notify_travellers_job,
    send_travel_briefings_job,
    close_sales_at_cutoff_job,
    mark_completed_after_end_date_job,
)
from app.services.report_service import get_group_departures_report, export_group_departures_csv
from app.services.notification_service import NotificationAdapter


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def sample_gt7_data(db_session):
    dest = Destination(name="Ladakh", slug="ladakh", type="region")
    db_session.add(dest)
    db_session.flush()

    pkg = Package(
        title="Ladakh Adventure Group Tour",
        slug="ladakh-adventure",
        destination_id=dest.id,
        category="domestic",
        status=PackageStatus.PUBLISHED,
        base_price=3500000,  # 35,000 INR
        duration_days=7,
        duration_nights=6,
    )
    db_session.add(pkg)
    db_session.flush()

    tl = TourLeader(name="Tenzing Norbu", photo="https://example.com/photo.jpg", rating=4.9)
    admin = User(name="Admin User", email="admin.gt7@example.com", mobile="9876543210", password_hash="hash", role=Role.ADMIN, is_active=True)
    cust1 = User(name="Traveller 1", email="traveller1@example.com", mobile="9880011223", password_hash="hash", role=Role.CUSTOMER, is_active=True)
    cust2 = User(name="Traveller 2", email="traveller2@example.com", mobile="9880011224", password_hash="hash", role=Role.CUSTOMER, is_active=True)
    db_session.add_all([tl, admin, cust1, cust2])
    db_session.flush()

    # 1. Normal future departure (starts in 20 days)
    start_future = date.today() + timedelta(days=20)
    dep_future = Departure(
        package_id=pkg.id,
        departure_city="Delhi",
        start_date=start_future,
        end_date=start_future + timedelta(days=7),
        capacity=20,
        booked=5,
        min_group_size=10,
        tour_leader_id=tl.id,
        tags=["adventure", "mountains"],
        is_active=True,
    )

    # 2. At-risk departure (starts in 10 days, only 2 booked out of 10 min)
    start_risk = date.today() + timedelta(days=10)
    dep_risk = Departure(
        package_id=pkg.id,
        departure_city="Manali",
        start_date=start_risk,
        end_date=start_risk + timedelta(days=7),
        capacity=15,
        booked=2,
        min_group_size=8,
        tour_leader_id=tl.id,
        tags=["adventure"],
        is_active=True,
    )

    # 3. Guaranteed departure (starts in 12 days, 10 booked out of 8 min)
    start_guar = date.today() + timedelta(days=12)
    dep_guar = Departure(
        package_id=pkg.id,
        departure_city="Leh",
        start_date=start_guar,
        end_date=start_guar + timedelta(days=7),
        capacity=20,
        booked=10,
        min_group_size=8,
        tour_leader_id=tl.id,
        tags=["family"],
        is_active=True,
    )

    # 4. Starting in 7 days (T-7 briefing)
    start_t7 = date.today() + timedelta(days=7)
    dep_t7 = Departure(
        package_id=pkg.id,
        departure_city="Delhi",
        start_date=start_t7,
        end_date=start_t7 + timedelta(days=7),
        capacity=20,
        booked=8,
        min_group_size=6,
        tour_leader_id=tl.id,
        is_active=True,
    )

    # 5. Starting in 1 day (T-1 briefing)
    start_t1 = date.today() + timedelta(days=1)
    dep_t1 = Departure(
        package_id=pkg.id,
        departure_city="Delhi",
        start_date=start_t1,
        end_date=start_t1 + timedelta(days=7),
        capacity=20,
        booked=12,
        min_group_size=6,
        tour_leader_id=tl.id,
        is_active=True,
    )

    # 6. Past departure (ended 2 days ago)
    end_past = date.today() - timedelta(days=2)
    dep_past = Departure(
        package_id=pkg.id,
        departure_city="Delhi",
        start_date=end_past - timedelta(days=7),
        end_date=end_past,
        capacity=20,
        booked=15,
        min_group_size=8,
        is_active=True,
    )

    db_session.add_all([dep_future, dep_risk, dep_guar, dep_t7, dep_t1, dep_past])
    db_session.flush()

    # Add confirmed bookings for dep_guar, dep_t7, dep_t1
    b1 = Booking(
        reference="BK-GT7-001",
        customer_id=cust1.id,
        package_id=pkg.id,
        departure_id=dep_guar.id,
        travel_date=dep_guar.start_date,
        adults=2,
        total_amount=7000000,
        paid_amount=7000000,
        status=BookingStatus.CONFIRMED,
    )
    b2 = Booking(
        reference="BK-GT7-002",
        customer_id=cust2.id,
        package_id=pkg.id,
        departure_id=dep_t7.id,
        travel_date=dep_t7.start_date,
        adults=2,
        total_amount=7000000,
        paid_amount=7000000,
        status=BookingStatus.CONFIRMED,
    )
    b3 = Booking(
        reference="BK-GT7-003",
        customer_id=cust1.id,
        package_id=pkg.id,
        departure_id=dep_t1.id,
        travel_date=dep_t1.start_date,
        adults=2,
        total_amount=7000000,
        paid_amount=7000000,
        status=BookingStatus.CONFIRMED,
    )
    db_session.add_all([b1, b2, b3])

    # Add holds: one expiring in 3 hours (should trigger 6h reminder), one expired 1 hour ago relative to test reference time
    ref_clock = datetime.combine(date.today(), datetime.min.time().replace(hour=10), tzinfo=timezone.utc)
    hold_remind = SeatHold(
        departure_id=dep_future.id,
        user_id=cust1.id,
        session_id="sess_remind",
        seats=2,
        expires_at=ref_clock + timedelta(hours=3),
        status="ACTIVE",
    )
    hold_expired = SeatHold(
        departure_id=dep_future.id,
        user_id=cust2.id,
        session_id="sess_exp",
        seats=3,
        expires_at=ref_clock - timedelta(hours=1),
        status="ACTIVE",
    )
    db_session.add_all([hold_remind, hold_expired])

    db_session.commit()

    return {
        "dest": dest,
        "pkg": pkg,
        "tl": tl,
        "admin": admin,
        "cust1": cust1,
        "cust2": cust2,
        "dep_future": dep_future,
        "dep_risk": dep_risk,
        "dep_guar": dep_guar,
        "dep_t7": dep_t7,
        "dep_t1": dep_t1,
        "dep_past": dep_past,
        "hold_remind": hold_remind,
        "hold_expired": hold_expired,
    }


def test_scheduled_checks_controllable_clock(db_session, sample_gt7_data):
    """Verify background automated checks execute accurately with simulated clock."""
    ref_time = datetime.combine(date.today(), datetime.min.time().replace(hour=10), tzinfo=timezone.utc)

    # 1. Run all checks
    result = run_all_group_checks(db_session, reference_time=ref_time)
    assert result["expired_holds"] == 1  # hold_expired marked EXPIRED
    assert result["reminded_holds"] >= 1  # hold_remind received 6h warning
    assert result["at_risk_departures_count"] >= 1  # dep_risk is within 14 days under min group
    assert result["guaranteed_notices_sent"] >= 1  # dep_guar reached min group
    assert result["briefings_t7_sent"] >= 1  # dep_t7 sent briefing
    assert result["briefings_t1_sent"] >= 1  # dep_t1 sent final briefing
    assert result["completed_departures_count"] >= 1  # dep_past marked COMPLETED

    # Verify hold_expired status in DB
    h_exp = sample_gt7_data["hold_expired"]
    db_session.refresh(h_exp)
    assert h_exp.status == "EXPIRED"

    # Verify dep_past is marked COMPLETED
    dep_past = sample_gt7_data["dep_past"]
    db_session.refresh(dep_past)
    assert dep_past.status == "COMPLETED"


def test_idempotency_second_run_produces_zero_duplicates(db_session, sample_gt7_data):
    """Executing jobs twice consecutively must not duplicate messages or actions."""
    ref_time = datetime.combine(date.today(), datetime.min.time().replace(hour=10), tzinfo=timezone.utc)

    # First run
    res1 = run_all_group_checks(db_session, reference_time=ref_time)
    msg_count_1 = db_session.query(MessageLog).count()
    assert msg_count_1 > 0

    # Second run immediately after
    res2 = run_all_group_checks(db_session, reference_time=ref_time)
    msg_count_2 = db_session.query(MessageLog).count()

    # MessageLog count must not increase on second execution
    assert msg_count_2 == msg_count_1
    assert res2["reminded_holds"] == 0
    assert res2["guaranteed_notices_sent"] == 0
    assert res2["briefings_t7_sent"] == 0
    assert res2["briefings_t1_sent"] == 0


def test_group_departures_report_metrics(db_session, sample_gt7_data):
    """Verify group departures report matches raw database counts."""
    report = get_group_departures_report(db_session)
    summary = report["summary"]

    assert summary["total_departures"] == 6
    assert summary["total_capacity"] > 0
    assert summary["total_booked_seats"] > 0
    assert summary["total_revenue_inr"] > 0
    assert summary["departures_at_risk_count"] >= 1

    # Check monthly breakdown
    assert len(report["seats_by_month"]) > 0
    # Check destination breakdown
    assert len(report["seats_by_destination"]) > 0
    assert report["seats_by_destination"][0]["destination"] == "Ladakh"

    # Test CSV export
    csv_str = export_group_departures_csv(db_session)
    assert "Departure ID,Tour Package,Destination" in csv_str
    assert "Ladakh Adventure Group Tour" in csv_str
    assert "YES" in csv_str  # At least one at-risk departure


def test_group_announcement_broadcast(db_session, sample_gt7_data):
    """Verify admin group announcement dispatches WhatsApp mock messages and logs."""
    from app.api.v1.admin_departures import send_group_announcement, AnnouncementIn

    dep = sample_gt7_data["dep_guar"]
    admin = sample_gt7_data["admin"]

    payload = AnnouncementIn(message="Meeting terminal shifted to Gate 4B.")
    res = send_group_announcement(departure_id=dep.id, data=payload, db=db_session, user=admin)

    assert res["departure_id"] == dep.id
    assert res["recipients_count"] >= 1
    assert res["dispatched_count"] >= 1

    # Check MessageLog record
    log = db_session.query(MessageLog).filter(
        MessageLog.message_type == "GROUP_ANNOUNCEMENT",
        MessageLog.recipient == sample_gt7_data["cust1"].mobile,
    ).first()
    assert log is not None
    assert "Gate 4B" in log.content
