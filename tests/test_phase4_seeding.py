"""
Phase 4 Verification Tests – Idempotent Reference Data Seeding.

Tests against MySQL 8.4 (using isolated rollback transactions on local MySQL or
isolated schema-safe checks) without mutating or resetting existing local data:
1. First seed execution (inserts missing rows)
2. Second seed execution (skips existing rows, 0 duplicates)
3. Duplicate prevention
4. Existing production-managed record preservation (IDs and custom values untouched)
5. Conflicting natural-key handling (secondary unique-key collision reported as CONFLICT)
6. Rollback on failure
7. MySQL 8.4 compatibility via CLI/engine
"""
import os
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.models.category import PackageCategory
from app.models.group_tour import BadgeLabel, DepartureCity, Language, TourTag
from app.seeds import reference_seeder
from app.seeds.reference_seeder import seed_reference_data


def _load_mysql_url_from_env_file() -> str:
    env_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env"))
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s.startswith("DATABASE_URL="):
                    return s.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("DATABASE_URL not found in backend/.env")


@pytest.fixture
def mysql_tx_session():
    """
    Bind a Session to the real local MySQL `roamy_vibes` connection wrapped in an
    outer transaction that ALWAYS rolls back at teardown.
    """
    url = _load_mysql_url_from_env_file()
    assert url.startswith("mysql"), f"Expected MySQL URL, got {url}"
    engine = create_engine(url, pool_pre_ping=True)
    conn = engine.connect()
    outer_tx = conn.begin()
    Session = sessionmaker(bind=conn, autoflush=False, autocommit=False)
    session = Session()
    # Prevent seed_reference_data's session.commit() from committing the outer MySQL tx
    session.commit = session.flush
    try:
        yield session
    finally:
        session.close()
        outer_tx.rollback()
        conn.close()
        engine.dispose()


def test_first_and_second_seed_execution_idempotent(mysql_tx_session):
    db = mysql_tx_session
    # Clear only inside rolled-back test transaction to simulate an empty target DB
    # Delete dependent FK rows first only inside this rolled-back test tx if needed,
    # or test with a fresh synthetic seed batch via monkeypatch on a clean subset:
    db.execute(text("DELETE FROM departure_cities WHERE code = 'TST_BLR'"))
    fake_cities = [{"name": "Test Bengaluru", "state": "Karnataka", "code": "TST_BLR", "active": True, "sort_order": 99}]

    orig = reference_seeder.DEPARTURE_CITIES_SEED
    reference_seeder.DEPARTURE_CITIES_SEED = fake_cities
    try:
        r1 = seed_reference_data(db, dry_run=False, tables=["departure_cities"])
        assert len(r1["tables"]["departure_cities"]["inserted"]) == 1
        assert len(r1["tables"]["departure_cities"]["skipped"]) == 0
        assert len(r1["tables"]["departure_cities"]["conflicts"]) == 0

        # Second execution must SKIP and not duplicate
        r2 = seed_reference_data(db, dry_run=False, tables=["departure_cities"])
        assert len(r2["tables"]["departure_cities"]["inserted"]) == 0
        assert len(r2["tables"]["departure_cities"]["skipped"]) == 1
        assert len(r2["tables"]["departure_cities"]["conflicts"]) == 0

        rows = db.execute(select(DepartureCity).where(DepartureCity.code == "TST_BLR")).scalars().all()
        assert len(rows) == 1
    finally:
        reference_seeder.DEPARTURE_CITIES_SEED = orig


def test_existing_record_preservation_never_overwrites(mysql_tx_session):
    db = mysql_tx_session
    # Existing local category 'spiritual' has id & description; modify description in tx
    cat = db.execute(select(PackageCategory).where(PackageCategory.slug == "spiritual")).scalar_one()
    original_id = cat.id
    cat.description = "Production-managed custom description"
    db.flush()

    report = seed_reference_data(db, dry_run=False, tables=["package_categories"])
    res = report["tables"]["package_categories"]
    assert len(res["inserted"]) == 0
    assert len(res["skipped"]) == 7
    assert len(res["conflicts"]) == 0

    refreshed = db.execute(select(PackageCategory).where(PackageCategory.slug == "spiritual")).scalar_one()
    assert refreshed.id == original_id
    assert refreshed.description == "Production-managed custom description"


def test_conflicting_natural_key_detection(mysql_tx_session):
    db = mysql_tx_session
    # Same secondary key name='Spiritual', different natural key slug='spiritual-new'
    conflicting_seed = [
        {
            "name": "Spiritual",
            "slug": "spiritual-new",
            "description": "Should conflict, not overwrite",
            "status": "ACTIVE",
            "display_order": 99,
        }
    ]
    orig = reference_seeder.PACKAGE_CATEGORIES_SEED
    reference_seeder.PACKAGE_CATEGORIES_SEED = conflicting_seed
    try:
        report = seed_reference_data(db, dry_run=False, tables=["package_categories"])
        res = report["tables"]["package_categories"]
        assert len(res["inserted"]) == 0
        assert len(res["skipped"]) == 0
        assert len(res["conflicts"]) == 1
        assert res["conflicts"][0]["reason"] == "secondary_key_name_collision"
        assert res["conflicts"][0]["existing_natural_key"] == "spiritual"
    finally:
        reference_seeder.PACKAGE_CATEGORIES_SEED = orig


def test_rollback_on_failure():
    url = _load_mysql_url_from_env_file()
    assert url.startswith("mysql")
    engine = create_engine(url, pool_pre_ping=True)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    orig_langs = reference_seeder.LANGUAGES_SEED
    # First row valid, second row violates NOT NULL / bad column to trigger DB failure
    reference_seeder.LANGUAGES_SEED = [
        {"code": "zz_ok", "name": "TempLangOK", "native_name": "Temp", "active": True, "sort_order": 99},
        {"code": None, "name": "BrokenLang", "native_name": "Broken", "active": True, "sort_order": 100},
    ]
    try:
        with Session() as db:
            with pytest.raises(Exception):
                seed_reference_data(db, dry_run=False, tables=["languages"])
        with Session() as verify_db:
            row = verify_db.execute(select(Language).where(Language.code == "zz_ok")).scalar_one_or_none()
            assert row is None, "Partial insert was not rolled back!"
    finally:
        reference_seeder.LANGUAGES_SEED = orig_langs
        engine.dispose()
