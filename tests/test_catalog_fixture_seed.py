"""
Verification tests for the version-controlled `catalog_fixture.json` and
idempotent `seed_catalog_from_fixture` startup seeder.
"""
import json
import subprocess
import sys

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.base import Base
from app.models.category import PackageCategory
from app.models.destination import Destination
from app.models.enums import Role
from app.models.group_tour import BadgeLabel, DepartureCity, Language, TourLeader, TourTag
from app.models.package import Departure, Package
from app.models.region import Region
from app.models.user import User
from app.seeds.catalog_seeder import DEFAULT_FIXTURE_PATH, seed_catalog_from_fixture
from app.sync.catalog_sync import is_valid_cloudinary_url


def _make_isolated_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return Session(), engine


def test_fixture_has_no_secrets_or_invalid_images():
    raw = DEFAULT_FIXTURE_PATH.read_text(encoding="utf-8")
    lower = raw.lower()
    assert "password_hash" not in lower
    assert "secret_key" not in lower
    assert "mysql+pymysql://" not in lower
    assert "images.unsplash.com" not in lower
    assert "/uploads/" not in lower
    assert "localhost" not in lower

    data = json.loads(raw)
    assert len(data["destinations"]) == 78
    assert len(data["package_categories"]) == 7
    assert len(data["regions"]) == 15
    assert len(data["packages"]) == 18
    assert len(data["departures"]) == 17
    assert len(data["tour_leaders"]) == 2
    assert len(data["languages"]) == 7
    assert len(data["tour_tags"]) == 7
    assert len(data["badge_labels"]) == 5
    assert len(data["departure_cities"]) == 1

    for d in data["destinations"]:
        assert is_valid_cloudinary_url(d.get("image_url"), allow_empty=True)
    for r in data["regions"]:
        assert is_valid_cloudinary_url(r.get("cover_image"), allow_empty=True)
    for p in data["packages"]:
        assert is_valid_cloudinary_url(p.get("cover_image"), allow_empty=False)


def test_fixture_seed_is_idempotent_across_repeated_runs():
    db, engine = _make_isolated_session()
    try:
        first = seed_catalog_from_fixture(db)
        assert first["totals"]["conflicts"] == 0
        assert first["totals"]["inserted"] > 0

        assert db.scalar(select(func.count()).select_from(Destination)) == 78
        assert db.scalar(select(func.count()).select_from(PackageCategory)) == 7
        assert db.scalar(select(func.count()).select_from(Region)) == 15
        assert db.scalar(select(func.count()).select_from(Package)) == 18
        assert db.scalar(select(func.count()).select_from(Departure)) == 17
        assert db.scalar(select(func.count()).select_from(TourLeader)) == 2
        assert db.scalar(select(func.count()).select_from(Language)) == 7
        assert db.scalar(select(func.count()).select_from(TourTag)) == 7
        assert db.scalar(select(func.count()).select_from(BadgeLabel)) == 5
        assert db.scalar(select(func.count()).select_from(DepartureCity)) == 1

        # Second run (simulating Railway restart/redeploy): 0 inserts, 0 updates, 0 conflicts
        second = seed_catalog_from_fixture(db)
        assert second["totals"]["inserted"] == 0
        assert second["totals"]["updated"] == 0
        assert second["totals"]["conflicts"] == 0
        assert second["totals"]["skipped"] == first["totals"]["inserted"]

        # Counts unchanged (0 duplicates, 0 deletes)
        assert db.scalar(select(func.count()).select_from(Package)) == 18
        assert db.scalar(select(func.count()).select_from(Destination)) == 78
        assert db.scalar(select(func.count()).select_from(Departure)) == 17
    finally:
        db.close()
        engine.dispose()


def test_railway_scenario_preserves_users_and_repairs_india_unsplash_url():
    db, engine = _make_isolated_session()
    try:
        # Simulate live Railway operational user & existing destination with old Unsplash URL
        user = User(
            id=42,
            name="Live Customer",
            email="customer@roamyvibes.com",
            password_hash="hashed",
            role=Role.CUSTOMER,
        )
        india = Destination(
            id=1,
            parent_id=None,
            type="country",
            name="India",
            slug="india",
            image_url="https://images.unsplash.com/photo-1524492412937-b28074a5d7da",
            description="Existing Railway India",
            sort_order=1,
            is_active=True,
            status="ACTIVE",
            is_coming_soon=False,
        )
        db.add_all([user, india])
        db.commit()

        summary = seed_catalog_from_fixture(db)
        assert summary["totals"]["conflicts"] == 0
        assert summary["tables"]["destinations"]["updated"] == 1

        # Existing user & destination ID preserved, image repaired to Cloudinary
        preserved_user = db.execute(select(User).where(User.id == 42)).scalar_one()
        assert preserved_user.email == "customer@roamyvibes.com"

        repaired_india = db.execute(select(Destination).where(Destination.slug == "india")).scalar_one()
        assert repaired_india.id == 1
        assert is_valid_cloudinary_url(repaired_india.image_url, allow_empty=False)
        assert db.scalar(select(func.count()).select_from(Package)) == 18
    finally:
        db.close()
        engine.dispose()


def test_obsolete_seed_packages_script_is_blocked():
    proc = subprocess.run(
        [sys.executable, "scripts/seed_packages.py"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "OBSOLETE" in (proc.stderr + proc.stdout)
