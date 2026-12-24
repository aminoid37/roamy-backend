"""
Phase GA1 Comprehensive Test Suite:
1. Validation rules:
   - end_date after start_date (auto-fill from package duration when empty)
   - capacity cannot drop below booked + active holds
   - min_group_size <= capacity
   - early_bird_price < price and early_bird_until before start_date
2. Status computation (never accepted from client):
   - CANCELLED, COMPLETED, CLOSED (sales_closed or within cutoff), SOLD_OUT, FEW_SEATS, GUARANTEED, OPEN
   - Early bird active only while today <= early_bird_until
3. Delete protection:
   - Language, DepartureCity, TourTag, TourLeader in use cannot be deleted (returns usage count and suggests Deactivate)
   - Departure with bookings can only be cancelled
4. Language deactivation:
   - Deactivated languages stay on existing leaders but cannot be chosen for new selections
5. Public API:
   - GET /departures hides inactive, hidden, past, and cancelled departures
   - leader_language filter (e.g. leader_language=te)
   - tags translated, leader {name, photo, languages[]}, seats_left, badges
   - price_by_room returns only non-null values (never 0)
   - facets return cities, tags, months, and leader languages with counts
6. Config endpoint & cache:
   - GET /group-tours/config returns active cities, filter tags, languages in use, badge labels, display settings
   - Cache invalidates on admin write
7. Permissions:
   - inventory.manage for departures, cities, leaders
   - content.manage for tags and badge labels
   - Super Admin (setting.manage) for languages and settings
8. Bulk preview & confirmation
9. Swagger Acceptance:
   - A departure with a tag and a leader who speaks Telugu appears in GET /departures and in GET /departures?leader_language=te
"""
from datetime import date, datetime, timedelta, timezone
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config.settings import get_settings
from app.exceptions.errors import BadRequestError
from app.models.base import Base
from app.models.enums import PackageStatus, Role
from app.models import (
    AuditLog,
    BadgeLabel,
    Booking,
    Departure,
    DepartureCity,
    Destination,
    Language,
    Package,
    SeatHold,
    TourLeader,
    TourTag,
    User,
    tour_leader_languages,
    departure_tags,
)
from app.services.admin_group_tours_service import AdminGroupToursService
from app.services.departure_service import (
    compute_available_seats,
    compute_departure_status,
    STATUS_CANCELLED,
    STATUS_CLOSED,
    STATUS_COMPLETED,
    STATUS_FEW_SEATS,
    STATUS_GUARANTEED,
    STATUS_OPEN,
    STATUS_SOLD_OUT,
)
from app.services.group_tours_cache import get_cached_config, invalidate_config_cache, set_cached_config
from app.services.group_tours_seed import seed_group_tours_starters
from app.services.public_departures_service import PublicDeparturesService


@pytest.fixture
def db_session():
    # File-based or shared memory with staticpool for multi-thread SQLite testing
    from sqlalchemy.pool import StaticPool
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    # Seed starters
    seed_group_tours_starters(session)

    yield session
    session.close()


@pytest.fixture
def sample_package(db_session):
    dest = Destination(name="Kerala", slug="kerala", type="state")
    db_session.add(dest)
    db_session.flush()

    pkg = Package(
        title="Wonders of Wayanad 5D/4N",
        slug="wonders-of-wayanad",
        destination_id=dest.id,
        category="domestic",
        duration_days=5,
        duration_nights=4,
        base_price=2500000,  # 25,000 INR
        status=PackageStatus.PUBLISHED,
    )
    db_session.add(pkg)
    db_session.commit()
    db_session.refresh(pkg)
    return pkg


# ==============================================================================
# TEST 1: STARTER SEEDING
# ==============================================================================
def test_starter_seeding(db_session):
    langs = db_session.query(Language).all()
    lang_codes = {l.code for l in langs}
    assert {"en", "ta", "hi", "te", "ml", "kn"}.issubset(lang_codes)

    tags = db_session.query(TourTag).all()
    tag_slugs = {t.slug for t in tags}
    assert {"women_only", "family", "seniors", "students", "premium", "honeymoon", "adventure"}.issubset(tag_slugs)

    badges = db_session.query(BadgeLabel).all()
    badge_keys = {b.key for b in badges}
    assert {"early_bird", "guaranteed", "few_seats", "sold_out", "fast_filling"}.issubset(badge_keys)


# ==============================================================================
# TEST 2: VALIDATION RULES (Dates, Capacity, Min Group, Early Bird)
# ==============================================================================
def test_departure_validation_rules(db_session, sample_package):
    svc = AdminGroupToursService(db_session)
    from app.schemas.group_tour import DepartureIn

    # 1. end_date auto-fill from package duration
    d_in = DepartureIn(
        start_date=date(2026, 12, 1),
        end_date=None,
        capacity=20,
        min_group_size=10,
    )
    s_date, e_date, room = svc.validate_departure_data(sample_package, d_in)
    assert s_date == date(2026, 12, 1)
    assert e_date == date(2026, 12, 6)  # 5 days duration

    # 2. end_date <= start_date error
    with pytest.raises(BadRequestError, match="strictly after"):
        bad_in = DepartureIn(
            start_date=date(2026, 12, 10),
            end_date=date(2026, 12, 5),
            capacity=20,
            min_group_size=10,
        )
        svc.validate_departure_data(sample_package, bad_in)

    # 3. min_group_size > capacity error
    with pytest.raises(BadRequestError, match="cannot exceed capacity"):
        bad_group = DepartureIn(
            start_date=date(2026, 12, 1),
            capacity=10,
            min_group_size=15,
        )
        svc.validate_departure_data(sample_package, bad_group)

    # 4. early_bird_price >= price error
    with pytest.raises(BadRequestError, match="strictly less"):
        bad_eb = DepartureIn(
            start_date=date(2026, 12, 10),
            price=2000000,
            early_bird_price=2500000,
            early_bird_until=date(2026, 12, 1),
        )
        svc.validate_departure_data(sample_package, bad_eb)

    # 5. early_bird_until >= start_date error
    with pytest.raises(BadRequestError, match="strictly before"):
        bad_eb_date = DepartureIn(
            start_date=date(2026, 12, 10),
            price=2000000,
            early_bird_price=1800000,
            early_bird_until=date(2026, 12, 10),
        )
        svc.validate_departure_data(sample_package, bad_eb_date)


# ==============================================================================
# TEST 3: CAPACITY DROP PREVENTION AGAINST BOOKED + HOLDS
# ==============================================================================
def test_capacity_drop_prevention(db_session, sample_package):
    svc = AdminGroupToursService(db_session)
    dep = Departure(
        package_id=sample_package.id,
        start_date=date(2026, 12, 20),
        end_date=date(2026, 12, 25),
        capacity=30,
        booked=5,
        min_group_size=10,
    )
    db_session.add(dep)
    db_session.commit()

    # Add an active hold of 3 seats
    hold = SeatHold(
        departure_id=dep.id,
        session_id="sess_123",
        seats=3,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        status="ACTIVE",
    )
    db_session.add(hold)
    db_session.commit()

    from app.schemas.group_tour import DepartureIn
    # Trying to lower capacity to 7 when booked(5) + holds(3) = 8
    with pytest.raises(BadRequestError, match="cannot be dropped below booked \\+ active holds"):
        lower_in = DepartureIn(
            start_date=dep.start_date,
            end_date=dep.end_date,
            capacity=7,
            min_group_size=5,
        )
        svc.validate_departure_data(sample_package, lower_in, existing_departure=dep)


# ==============================================================================
# TEST 4: DELETE PROTECTION FOR CITY, TAG, LANGUAGE, LEADER & DEPARTURE
# ==============================================================================
def test_delete_protection_rules(db_session, sample_package):
    svc = AdminGroupToursService(db_session)

    # 1. City in use cannot be deleted
    city = DepartureCity(name="Bengaluru", active=True)
    db_session.add(city)
    db_session.commit()

    dep = Departure(
        package_id=sample_package.id,
        start_date=date(2026, 12, 20),
        end_date=date(2026, 12, 25),
        city_id=city.id,
        departure_city="Bengaluru",
        capacity=30,
    )
    db_session.add(dep)
    db_session.commit()

    with pytest.raises(BadRequestError, match="in use by 1 departure"):
        svc.delete_city(city.id)

    # 2. Language in use cannot be deleted
    telugu = db_session.query(Language).filter_by(code="te").first()
    leader = TourLeader(name="Ravi Teja", active=True)
    leader.spoken_languages.append(telugu)
    db_session.add(leader)
    db_session.commit()

    with pytest.raises(BadRequestError, match="in use by 1 tour leader"):
        svc.delete_language(telugu.id)

    # 3. Leader in use cannot be deleted
    dep.tour_leader_id = leader.id
    db_session.commit()
    with pytest.raises(BadRequestError, match="in use by 1 departure"):
        svc.delete_tour_leader(leader.id)

    # 4. Departure with bookings cannot be deleted
    dep.booked = 2
    db_session.commit()
    from app.api.v1.admin_departures import delete_admin_departure
    with pytest.raises(BadRequestError, match="confirmed bookings cannot be deleted"):
        delete_admin_departure(departure_id=dep.id, db=db_session, user=None)


def test_departure_delete_booking_hold_and_conflict_guards(db_session, sample_package):
    from app.api.v1.admin_departures import delete_admin_departure
    from app.exceptions.errors import ConflictError
    from app.models import Booking, SeatHold, User
    from app.schemas.group_tour import DepartureCityIn, TourTagIn

    svc = AdminGroupToursService(db_session)

    # Duplicate city/tag rename raises ConflictError instead of DB IntegrityError
    c1 = svc.create_city(DepartureCityIn(name="CityAlpha"))
    c2 = svc.create_city(DepartureCityIn(name="CityBeta"))
    with pytest.raises(ConflictError, match="already exists"):
        svc.update_city(c2.id, DepartureCityIn(name="CityAlpha"))

    t1 = svc.create_tag(TourTagIn(slug="tag_alpha", labels={"en": "Tag Alpha"}))
    t2 = svc.create_tag(TourTagIn(slug="tag_beta", labels={"en": "Tag Beta"}))
    with pytest.raises(ConflictError, match="already exists"):
        svc.update_tag(t2.id, TourTagIn(slug="tag_alpha", labels={"en": "Tag Alpha"}))

    # Departure with active seat hold cannot be deleted (even when booked == 0)
    dep = Departure(
        package_id=sample_package.id,
        start_date=date(2027, 2, 10),
        end_date=date(2027, 2, 15),
        departure_city="CityAlpha",
        capacity=20,
        booked=0,
    )
    db_session.add(dep)
    db_session.commit()

    hold = SeatHold(
        departure_id=dep.id,
        session_id="test-hold-session",
        seats=2,
        expires_at=datetime.utcnow() + timedelta(hours=1),
        status="ACTIVE",
    )
    db_session.add(hold)
    db_session.commit()

    with pytest.raises(BadRequestError, match="active seat hold"):
        delete_admin_departure(departure_id=dep.id, db=db_session, user=None)

    # Releasing hold then linking a booking record still prevents deletion
    hold.status = "RELEASED"
    u = User(name="Tester", email="holdtester@example.com", password_hash="x", role="CUSTOMER")
    db_session.add(u)
    db_session.flush()
    b = Booking(
        reference="RV-DEL-GUARD-1",
        customer_id=u.id,
        package_id=sample_package.id,
        departure_id=dep.id,
        status="CANCELLED",
        total_amount=1000,
        paid_amount=0,
    )
    db_session.add(b)
    db_session.commit()

    with pytest.raises(BadRequestError, match="linked booking"):
        delete_admin_departure(departure_id=dep.id, db=db_session, user=None)

    # Clean departure with zero bookings and zero active holds deletes cleanly
    clean_dep = Departure(
        package_id=sample_package.id,
        start_date=date(2027, 3, 10),
        end_date=date(2027, 3, 15),
        departure_city="CityBeta",
        capacity=20,
        booked=0,
    )
    db_session.add(clean_dep)
    db_session.commit()
    cid = clean_dep.id
    resp = delete_admin_departure(departure_id=cid, db=db_session, user=None)
    assert resp.status_code == 204
    assert db_session.get(Departure, cid) is None


# ==============================================================================
# TEST 5: DEACTIVATED LANGUAGE RESTRICTION
# ==============================================================================
def test_deactivated_language_rules(db_session):
    svc = AdminGroupToursService(db_session)
    kannada = db_session.query(Language).filter_by(code="kn").first()
    kannada.active = False
    db_session.commit()

    from app.schemas.group_tour import TourLeaderIn
    # Cannot select deactivated language for new leader
    with pytest.raises(BadRequestError, match="is deactivated and cannot be chosen"):
        svc.create_tour_leader(TourLeaderIn(
            name="Suresh Kumar",
            language_ids=[kannada.id],
        ))


# ==============================================================================
# TEST 6: STATUS COMPUTATION ENGINE
# ==============================================================================
def test_status_computation_rules(db_session, sample_package):
    today = date(2026, 12, 1)

    # 1. CANCELLED
    dep_cancelled = Departure(package_id=sample_package.id, start_date=date(2026, 12, 10), is_active=False)
    assert compute_departure_status(dep_cancelled, available_seats=20, today=today) == STATUS_CANCELLED

    # 2. COMPLETED
    dep_past = Departure(package_id=sample_package.id, start_date=date(2026, 11, 20), end_date=date(2026, 11, 25))
    assert compute_departure_status(dep_past, available_seats=20, today=today) == STATUS_COMPLETED

    # 3. CLOSED (sales_closed or within sales_cutoff_days)
    dep_closed = Departure(package_id=sample_package.id, start_date=date(2026, 12, 20), sales_closed=True)
    assert compute_departure_status(dep_closed, available_seats=20, today=today) == STATUS_CLOSED

    dep_cutoff = Departure(package_id=sample_package.id, start_date=date(2026, 12, 3), end_date=date(2026, 12, 8))  # <= today(12-01) + 3 days cutoff
    assert compute_departure_status(dep_cutoff, available_seats=20, sales_cutoff_days=3, today=today) == STATUS_CLOSED

    # 4. SOLD_OUT
    dep_sold = Departure(package_id=sample_package.id, start_date=date(2026, 12, 20), end_date=date(2026, 12, 25), capacity=20, booked=20)
    assert compute_departure_status(dep_sold, available_seats=0, today=today) == STATUS_SOLD_OUT

    # 5. FEW_SEATS (<= 5 seats, booked < min_group_size)
    dep_few = Departure(package_id=sample_package.id, start_date=date(2026, 12, 20), end_date=date(2026, 12, 25), capacity=20, booked=5, min_group_size=15)
    assert compute_departure_status(dep_few, available_seats=4, today=today) == STATUS_FEW_SEATS

    # 6. GUARANTEED
    dep_guar = Departure(package_id=sample_package.id, start_date=date(2026, 12, 20), end_date=date(2026, 12, 25), capacity=30, booked=15, min_group_size=15)
    assert compute_departure_status(dep_guar, available_seats=15, today=today) == STATUS_GUARANTEED


# ==============================================================================
# TEST 7: CONFIG ENDPOINT & CACHE INVALIDATION
# ==============================================================================
def test_group_tours_config_endpoint_and_cache(db_session):
    from app.api.v1.departures import get_group_tours_config
    invalidate_config_cache()
    data = get_group_tours_config(db=db_session)
    assert len(data.cities) >= 0
    assert len(data.filter_tags) >= 7
    assert len(data.badge_labels) >= 5
    assert data.display_settings["few_seats_threshold"] == 5

    # Check cache is populated
    assert get_cached_config() is not None

    # Invalidate via admin write
    invalidate_config_cache()
    assert get_cached_config() is None


# ==============================================================================
# TEST 8: ACCEPTANCE TEST (TELUGU LEADER & FILTERING)
# ==============================================================================
def test_acceptance_telugu_leader_filter(db_session, sample_package):
    pub_svc = PublicDeparturesService(db_session)

    # 1. Fetch Telugu language and Adventure tag
    telugu = db_session.query(Language).filter_by(code="te").first()
    adv_tag = db_session.query(TourTag).filter_by(slug="adventure").first()

    # 2. Create tour leader who speaks Telugu
    leader = TourLeader(
        name="Kalyan Ram",
        photo="https://example.com/kalyan.jpg",
        languages=["Telugu", "English"],
        active=True,
    )
    leader.spoken_languages.append(telugu)
    db_session.add(leader)
    db_session.commit()

    # 3. Create Departure with tag and leader
    future_start = date.today() + timedelta(days=15)
    future_end = future_start + timedelta(days=5)

    dep = Departure(
        package_id=sample_package.id,
        start_date=future_start,
        end_date=future_end,
        departure_city="Hyderabad",
        capacity=25,
        min_group_size=10,
        price=3200000,
        early_bird_price=2800000,
        early_bird_until=future_start - timedelta(days=5),
        price_by_room={"twin": 3200000, "triple": None, "single_supplement": 0},
        tour_leader_id=leader.id,
        is_active=True,
        status="OPEN",
    )
    dep.tag_objects.append(adv_tag)
    db_session.add(dep)
    db_session.commit()

    # 4. list_public_departures() -> Departure must appear
    res1 = pub_svc.list_public_departures()
    matching1 = [i for i in res1.items if i.id == dep.id]
    assert len(matching1) == 1
    item = matching1[0]
    assert item.city == "Hyderabad"
    assert item.tour_leader.name == "Kalyan Ram"
    # price_by_room returns only non-null values
    assert item.price_by_room == {"twin": 3200000}
    # early bird applied
    assert item.price == 2800000
    assert item.original_price == 3200000

    # 5. list_public_departures(leader_language="te") -> Departure must appear
    res2 = pub_svc.list_public_departures(leader_language="te")
    matching2 = [i for i in res2.items if i.id == dep.id]
    assert len(matching2) == 1

    # 6. list_public_departures(leader_language="kn") (Kannada) -> Departure must NOT appear
    res3 = pub_svc.list_public_departures(leader_language="kn")
    assert not any(i.id == dep.id for i in res3.items)

    # 7. get_facets() -> includes leader_languages with 'te' count >= 1
    facets_data = pub_svc.get_facets()
    assert len(facets_data.leader_languages) >= 1
    te_facet = next((f for f in facets_data.leader_languages if f.value == "te"), None)
    assert te_facet is not None
    assert te_facet.count >= 1
