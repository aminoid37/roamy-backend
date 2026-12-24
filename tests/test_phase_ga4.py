import pytest
from datetime import date, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from app.main import app
from app.api.dependencies import get_db
from app.models.base import Base
from app.models import (
    Departure,
    DepartureCity,
    Language,
    Package,
    TourLeader,
    TourTag,
    User,
)
from app.models.package import PackageStatus
from app.services.group_tours_seed import seed_group_tours_starters
from app.utils.security import create_access_token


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


def test_public_departures_reflect_admin_data(db_session):
    # Override FastAPI db dependency with test db
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)

    try:
        # 1. Check /group-tours/config returns dynamic cities, filter_tags, languages_in_use, display_settings
        resp = client.get("/api/v1/group-tours/config")
        assert resp.status_code == 200
        cfg = resp.json()
        assert "cities" in cfg
        assert "filter_tags" in cfg
        assert "languages_in_use" in cfg
        assert "display_settings" in cfg
        assert "few_seats_threshold" in cfg["display_settings"]

        # 2. Create test package & leaders to verify filtering and preview mode
        pkg = Package(
            title="Spiritual Varanasi Discovery",
            slug="spiritual-varanasi-discovery",
            status=PackageStatus.PUBLISHED,
            base_price=2500000,
            duration_days=5,
            duration_nights=4,
        )
        db_session.add(pkg)
        db_session.commit()

        # Create leader who speaks Telugu (te)
        te_lang = db_session.query(Language).filter(Language.code == "te").first()
        leader = TourLeader(
            name="Ravi Teja",
            experience_years=8,
            active=True,
            spoken_languages=[te_lang] if te_lang else [],
            languages=["Telugu", "te"]
        )
        db_session.add(leader)
        db_session.commit()

        # Create departure with leader, early bird, and room prices
        dep1 = Departure(
            package_id=pkg.id,
            start_date=date.today() + timedelta(days=20),
            end_date=date.today() + timedelta(days=25),
            departure_city="Chennai",
            capacity=30,
            price=2500000,
            early_bird_price=2200000,
            early_bird_until=date.today() + timedelta(days=5),
            price_by_room={"twin": 2200000, "triple": 2000000, "single_supplement": 2800000, "child_no_bed": None},
            tour_leader_id=leader.id,
            is_active=True,
            hidden=False,
            status="CONFIRMED",
        )
        db_session.add(dep1)
        db_session.commit()

        # Query with leader_language=te
        resp_te = client.get("/api/v1/departures?leader_language=te")
        assert resp_te.status_code == 200
        data_te = resp_te.json()
        assert data_te["total"] >= 1
        found = [d for d in data_te["items"] if d["id"] == dep1.id]
        assert len(found) == 1
        assert found[0]["tour_leader"]["name"] == "Ravi Teja"

        # Check early bird strike-through is active (original_price present)
        assert found[0]["original_price"] == 2500000
        assert found[0]["price"] == 2200000

        # Check room price with null is filtered out (child_no_bed was None)
        assert "child_no_bed" not in found[0]["price_by_room"]
        assert found[0]["price_by_room"]["twin"] == 2200000

        # Test early bird expiry removes strike-through
        dep1.early_bird_until = date.today() - timedelta(days=1)
        db_session.commit()

        resp_expired = client.get(f"/api/v1/departures?package_id={pkg.id}")
        assert resp_expired.status_code == 200
        dep_expired_item = [d for d in resp_expired.json()["items"] if d["id"] == dep1.id][0]
        assert dep_expired_item["original_price"] is None
        assert dep_expired_item["price"] == 2500000

        # Test hidden departure behavior
        dep_hidden = Departure(
            package_id=pkg.id,
            start_date=date.today() + timedelta(days=30),
            end_date=date.today() + timedelta(days=35),
            departure_city="Chennai",
            capacity=20,
            price=1800000,
            is_active=True,
            hidden=True,
            status="CONFIRMED",
        )
        db_session.add(dep_hidden)
        db_session.commit()

        # Public request: hidden departure must NOT be present
        resp_pub = client.get(f"/api/v1/departures?package_id={pkg.id}")
        assert dep_hidden.id not in [d["id"] for d in resp_pub.json()["items"]]

        # Staff request with preview=true: hidden departure MUST be present
        admin_user = User(
            email="admin_ga4@roamyvibes.test",
            password_hash="testhash",
            role="ADMIN",
            name="Admin Tester",
            is_active=True,
        )
        db_session.add(admin_user)
        db_session.commit()

        token = create_access_token(admin_user.id, admin_user.role)
        resp_prev = client.get(
            f"/api/v1/departures?package_id={pkg.id}&preview=true",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert dep_hidden.id in [d["id"] for d in resp_prev.json()["items"]]

    finally:
        app.dependency_overrides.clear()

