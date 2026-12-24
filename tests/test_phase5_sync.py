"""
Phase 5 Verification Tests – Controlled Catalog Synchronization.

Uses isolated separate SQLAlchemy test databases (Base.metadata.create_all)
to test destructive, shifted-ID, conflict, rollback, and invalid-image scenarios
without modifying local MySQL `roamy_vibes` or Railway Production.
"""
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.base import Base
from app.models.category import PackageCategory
from app.models.destination import Destination
from app.models.enums import PackageStatus, Role
from app.models.group_tour import DepartureCity, Language, TourLeader, TourTag, tour_leader_languages
from app.models.package import Departure, Package
from app.models.region import Region
from app.models.user import User
from app.sync.catalog_sync import is_valid_cloudinary_url, sync_catalog, validate_catalog_images


def _make_isolated_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return Session(), engine


def _seed_sample_source(db):
    cat = PackageCategory(id=13, name="Spiritual", slug="spiritual", description="Sacred tours", status="ACTIVE", display_order=1)
    lang = Language(id=2, code="ta", name="Tamil", native_name="தமிழ்", active=True, sort_order=2)
    tag = TourTag(id=1, slug="women_only", labels={"en": "Women only"}, colour="#ec4899", icon="female", active=True)
    city = DepartureCity(id=1, name="Coimbatore", state="Tamil Nadu", code="CJB", active=True, sort_order=0)
    db.add_all([cat, lang, tag, city])
    db.flush()

    india = Destination(
        id=1, parent_id=None, type="country", name="India", slug="india",
        image_url="https://res.cloudinary.com/wmra6iks/image/upload/v1/india.jpg",
        description="India", sort_order=1, is_active=True, status="ACTIVE", is_coming_soon=False,
    )
    db.add(india)
    db.flush()

    kerala = Destination(
        id=20, parent_id=1, type="state", name="Kerala", slug="kerala-state",
        image_url="https://res.cloudinary.com/wmra6iks/image/upload/v1/kerala.jpg",
        description="Kerala", sort_order=2, is_active=True, status="ACTIVE", is_coming_soon=False,
    )
    db.add(kerala)
    db.flush()

    reg = Region(
        id=15, destination_id=1, name="South India", slug="south-india",
        description="South India", cover_image="https://res.cloudinary.com/wmra6iks/image/upload/v1/south.jpg",
        status="ACTIVE", display_order=2,
    )
    db.add(reg)
    db.flush()

    leader = TourLeader(
        id=1, name="Vikram Sethi",
        photo="https://res.cloudinary.com/wmra6iks/image/upload/v1/vikram.jpg",
        languages=["Hindi", "English"], bio="Director", rating=5.0, experience_years=5, active=True,
    )
    db.add(leader)
    db.flush()
    db.execute(tour_leader_languages.insert().values(leader_id=leader.id, language_id=lang.id))

    pkg = Package(
        id=10, title="Kerala Escape", slug="kerala-escape", category="domestic",
        category_id=cat.id, region_id=reg.id, destination_id=kerala.id,
        duration_days=5, duration_nights=4, base_price=2499900,
        summary="Backwaters", description="Kerala backwater tour", highlights=["Houseboat"], themes=["nature"],
        suitable_for=["family"], departure_cities=["Coimbatore"], rating=4.9,
        inclusions=["Breakfast"], exclusions=["Flights"],
        itinerary=[{"day": 1, "title": "Arrival", "image": "https://res.cloudinary.com/wmra6iks/image/upload/v1/day1.jpg"}],
        cover_image="https://res.cloudinary.com/wmra6iks/image/upload/v1/kerala-cover.jpg",
        status=PackageStatus.PUBLISHED,
    )
    db.add(pkg)
    db.flush()

    dep = Departure(
        id=50, package_id=pkg.id, city_id=city.id,
        start_date=date.today() + timedelta(days=30),
        end_date=date.today() + timedelta(days=34),
        departure_city="Coimbatore", capacity=30, booked=2, min_group_size=10,
        price=2499900, tour_leader_id=leader.id, transport_mode="flight",
        flight_included=False, is_active=True, status="OPEN",
    )
    db.add(dep)
    db.commit()


def test_dry_run_makes_zero_writes_and_reports_inserts():
    src, e1 = _make_isolated_session()
    tgt, e2 = _make_isolated_session()
    try:
        _seed_sample_source(src)
        report = sync_catalog(src, tgt, dry_run=True)
        assert report["dry_run"] is True
        assert len(report["tables"]["packages"]["inserted"]) == 1
        assert len(report["tables"]["departures"]["inserted"]) == 1
        assert len(report["tables"]["destinations"]["inserted"]) == 2
        assert tgt.execute(select(Package)).scalars().all() == []
        assert tgt.execute(select(Destination)).scalars().all() == []
    finally:
        src.close(); tgt.close(); e1.dispose(); e2.dispose()


def test_shifted_fk_mapping_and_repeated_idempotent_sync():
    src, e1 = _make_isolated_session()
    tgt, e2 = _make_isolated_session()
    try:
        _seed_sample_source(src)
        # Pre-populate target with different auto-increment IDs for India & Spiritual
        tgt_cat = PackageCategory(id=99, name="Spiritual", slug="spiritual", description="Prod desc", status="ACTIVE", display_order=1)
        tgt_india = Destination(
            id=500, parent_id=None, type="country", name="India", slug="india",
            image_url="https://res.cloudinary.com/wmra6iks/image/upload/v1/prod-india.jpg",
            description="Prod India", sort_order=1, is_active=True, status="ACTIVE", is_coming_soon=False,
        )
        prod_user = User(name="Prod Customer", email="prod_cust@example.com", password_hash="x", role=Role.CUSTOMER, is_active=True)
        tgt.add_all([tgt_cat, tgt_india, prod_user])
        tgt.commit()

        # 1st execute: inserts missing rows and maps FKs to target IDs (99, 500)
        r1 = sync_catalog(src, tgt, dry_run=False)
        assert len(r1["tables"]["package_categories"]["skipped"]) == 1
        assert len(r1["tables"]["destinations"]["skipped"]) == 1  # India preserved
        assert len(r1["tables"]["destinations"]["inserted"]) == 1  # Kerala inserted
        assert len(r1["tables"]["packages"]["inserted"]) == 1
        assert len(r1["tables"]["departures"]["inserted"]) == 1

        synced_pkg = tgt.execute(select(Package).where(Package.slug == "kerala-escape")).scalar_one()
        assert synced_pkg.category_id == 99  # Mapped from src id 13 -> tgt id 99
        synced_kerala = tgt.execute(select(Destination).where(Destination.slug == "kerala-state")).scalar_one()
        assert synced_kerala.parent_id == 500  # Mapped from src id 1 -> tgt id 500
        assert synced_pkg.destination_id == synced_kerala.id

        # Prod India Cloudinary image and Prod Customer must remain untouched
        refreshed_india = tgt.execute(select(Destination).where(Destination.id == 500)).scalar_one()
        assert refreshed_india.image_url.endswith("prod-india.jpg")
        assert tgt.execute(select(User).where(User.email == "prod_cust@example.com")).scalar_one() is not None

        # 2nd execute: 100% SKIP, 0 INSERT, 0 duplicates
        r2 = sync_catalog(src, tgt, dry_run=False)
        for tname, res in r2["tables"].items():
            assert len(res["inserted"]) == 0, f"Unexpected insert on 2nd run in {tname}"
            assert len(res["conflicts"]) == 0
    finally:
        src.close(); tgt.close(); e1.dispose(); e2.dispose()


def test_conflicting_natural_key_and_invalid_image_rejected():
    src, e1 = _make_isolated_session()
    tgt, e2 = _make_isolated_session()
    try:
        _seed_sample_source(src)
        # Conflict: target has same name="Spiritual" with different slug="spiritual-prod"
        tgt.add(PackageCategory(id=1, name="Spiritual", slug="spiritual-prod", description="Existing", status="ACTIVE"))
        tgt.commit()
        # Corrupt source package cover_image with local /uploads/ path
        src_pkg = src.execute(select(Package).where(Package.slug == "kerala-escape")).scalar_one()
        src_pkg.cover_image = "/uploads/packages/broken.jpg"
        src.commit()

        img_audit = validate_catalog_images(src)
        assert len(img_audit["invalid"]) == 1
        assert img_audit["invalid"][0]["entity"] == "package.cover_image"

        rep = sync_catalog(src, tgt, dry_run=False)
        assert len(rep["tables"]["package_categories"]["conflicts"]) == 1
        assert rep["tables"]["package_categories"]["conflicts"][0]["reason"] == "secondary_key_name_collision"
        # Package should conflict due to missing_parent_fk (category) or invalid image, and NOT be inserted
        assert len(rep["tables"]["packages"]["inserted"]) == 0
        assert len(rep["tables"]["packages"]["conflicts"]) == 1
        assert is_valid_cloudinary_url("/uploads/x.jpg") is False
    finally:
        src.close(); tgt.close(); e1.dispose(); e2.dispose()


def test_missing_parent_destination_reports_conflict():
    src, e1 = _make_isolated_session()
    tgt, e2 = _make_isolated_session()
    try:
        _seed_sample_source(src)
        # Point package destination_id to non-existent id 9999
        src_pkg = src.execute(select(Package).where(Package.slug == "kerala-escape")).scalar_one()
        src_pkg.destination_id = 9999
        src.commit()

        rep = sync_catalog(src, tgt, dry_run=False)
        assert len(rep["tables"]["packages"]["conflicts"]) == 1
        assert rep["tables"]["packages"]["conflicts"][0]["reason"] == "missing_parent_fk"
        assert tgt.execute(select(Package)).scalars().all() == []
    finally:
        src.close(); tgt.close(); e1.dispose(); e2.dispose()


def test_transaction_rollback_on_sync_failure(monkeypatch):
    src, e1 = _make_isolated_session()
    tgt, e2 = _make_isolated_session()
    try:
        _seed_sample_source(src)
        # Force an error during Departure creation after Destinations/Packages were flushed
        orig_flush = tgt.flush
        call_count = {"n": 0}

        def failing_flush(*args, **kwargs):
            call_count["n"] += 1
            if call_count["n"] >= 7:
                raise RuntimeError("Simulated DB failure mid-sync")
            return orig_flush(*args, **kwargs)

        monkeypatch.setattr(tgt, "flush", failing_flush)
        with pytest.raises(RuntimeError, match="Simulated DB failure"):
            sync_catalog(src, tgt, dry_run=False)

        # Target must be completely rolled back (0 destinations, 0 packages)
        assert tgt.execute(select(Destination)).scalars().all() == []
        assert tgt.execute(select(Package)).scalars().all() == []
    finally:
        src.close(); tgt.close(); e1.dispose(); e2.dispose()
