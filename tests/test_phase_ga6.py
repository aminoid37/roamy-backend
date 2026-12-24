import pytest
from datetime import date, datetime, timedelta, timezone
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
    Lead,
    GroupRequest,
    NotifyRequest,
    Waitlist,
    GroupTourPageSetting,
)
from app.models.enums import Role
from app.models.package import PackageStatus
from app.services.group_tours_seed import seed_group_tours_starters
from app.services.dashboard_service import stats as dashboard_stats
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


def test_assignment_scoping(db_session):
    """
    Test that SALES_EXECUTIVE only sees requests assigned to them,
    while ADMIN / SUPER_ADMIN sees all requests.
    """
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)

    try:
        # Create Sales Executive 1
        sales1 = User(
            email="sales1@roamyvibes.com",
            name="Sales One",
            role=Role.SALES_EXECUTIVE,
            password_hash="mock",
            is_active=True,
        )
        # Create Sales Executive 2
        sales2 = User(
            email="sales2@roamyvibes.com",
            name="Sales Two",
            role=Role.SALES_EXECUTIVE,
            password_hash="mock",
            is_active=True,
        )
        # Create Admin
        admin = User(
            email="admin_ga6@roamyvibes.com",
            name="Admin User",
            role=Role.ADMIN,
            password_hash="mock",
            is_active=True,
        )
        db_session.add_all([sales1, sales2, admin])
        db_session.commit()

        # Create 3 leads / private group requests:
        # 1 assigned to sales1, 1 assigned to sales2, 1 unassigned
        lead1 = Lead(name="Cust 1", mobile="9876543210", assigned_to=sales1.id, source="PRIVATE_GROUP", status="NEW")
        lead2 = Lead(name="Cust 2", mobile="9876543211", assigned_to=sales2.id, source="PRIVATE_GROUP", status="NEW")
        lead3 = Lead(name="Cust 3", mobile="9876543212", assigned_to=None, source="PRIVATE_GROUP", status="NEW")
        db_session.add_all([lead1, lead2, lead3])
        db_session.flush()

        req1 = GroupRequest(name="Cust 1", mobile="9876543210", destination="Goa", people=4, lead_id=lead1.id)
        req2 = GroupRequest(name="Cust 2", mobile="9876543211", destination="Manali", people=6, lead_id=lead2.id)
        req3 = GroupRequest(name="Cust 3", mobile="9876543212", destination="Kerala", people=8, lead_id=lead3.id)
        db_session.add_all([req1, req2, req3])
        db_session.commit()

        # Generate tokens
        token_sales1 = create_access_token(sales1.id, sales1.role)
        token_admin = create_access_token(admin.id, admin.role)

        # Sales1 queries requests
        r_sales1 = client.get(
            "/api/v1/admin/group-requests?tab=private",
            headers={"Authorization": f"Bearer {token_sales1}"},
        )
        assert r_sales1.status_code == 200
        data1 = r_sales1.json()
        assert data1["total"] == 1
        assert data1["items"][0]["name"] == "Cust 1"

        # Admin queries requests
        r_admin = client.get(
            "/api/v1/admin/group-requests?tab=private",
            headers={"Authorization": f"Bearer {token_admin}"},
        )
        assert r_admin.status_code == 200
        data_admin = r_admin.json()
        assert data_admin["total"] == 3

    finally:
        app.dependency_overrides.clear()


def test_attention_list_counts(db_session):
    """
    Test that dashboard stats calculates the 6 Needs Attention items:
    - under_min_group
    - holds_expiring
    - unassigned_requests
    - no_tour_leader
    - early_bird_ending
    - sold_out_waitlist
    """
    admin = User(
        email="superadmin_ga6@roamyvibes.com",
        name="Super Admin",
        role=Role.SUPER_ADMIN,
        password_hash="mock",
        is_active=True,
    )
    db_session.add(admin)
    db_session.commit()

    initial_stats = dashboard_stats(db_session, admin)
    assert "needs_attention" in initial_stats
    assert len(initial_stats["needs_attention"]["items"]) == 6

    # Create an unassigned request and verify count increments
    lead_unassigned = Lead(name="Unassigned Enquiry", mobile="9123456780", assigned_to=None, status="NEW", source="ENQUIRY")
    db_session.add(lead_unassigned)
    db_session.commit()

    new_stats = dashboard_stats(db_session, admin)
    unassigned_item = next(it for it in new_stats["needs_attention"]["items"] if it["key"] == "unassigned_requests")
    assert unassigned_item["count"] >= 1


def test_draft_vs_publish_and_history_restore(db_session):
    """
    Test Page Settings:
    1. Saving draft does NOT affect public live settings.
    2. Preview query returns draft settings for staff.
    3. Publishing promotes draft to live, increments version, and archives previous version in history.
    4. Restoring history rolls draft back to the selected version.
    """
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)

    try:
        admin = User(
            email="admin_ps@roamyvibes.com",
            name="Admin Settings",
            role=Role.ADMIN,
            password_hash="mock",
            is_active=True,
        )
        db_session.add(admin)
        db_session.commit()
        token = create_access_token(admin.id, admin.role)
        auth_hdr = {"Authorization": f"Bearer {token}"}

        # 1. Check live config initially has default title
        cfg_live = client.get("/api/v1/group-tours/config").json()
        orig_ta_title = cfg_live["content"]["hero_title"]["ta"]
        orig_version = cfg_live["version"]

        # 2. Update draft with new Tamil hero title
        draft_payload = {
            "content": dict(cfg_live["content"]),
            "filters": dict(cfg_live["filters_config"]),
            "display": dict(cfg_live["display_settings"]),
            "seo": dict(cfg_live["seo"]),
            "summary": "Changed Tamil hero title",
        }
        draft_payload["content"]["hero_title"]["ta"] = "ஸ்பெஷல் குழுப் பயணங்கள்"

        save_res = client.put("/api/v1/admin/page-settings/draft", json=draft_payload, headers=auth_hdr)
        assert save_res.status_code == 200

        # Verify public live config has NOT changed
        cfg_live_after_draft = client.get("/api/v1/group-tours/config").json()
        assert cfg_live_after_draft["content"]["hero_title"]["ta"] == orig_ta_title
        assert cfg_live_after_draft["version"] == orig_version

        # Verify preview mode with staff token returns the draft title
        cfg_preview = client.get("/api/v1/group-tours/config?preview=true", headers=auth_hdr).json()
        assert cfg_preview["content"]["hero_title"]["ta"] == "ஸ்பெஷல் குழுப் பயணங்கள்"
        assert cfg_preview["is_preview"] is True

        # 3. Publish draft
        pub_res = client.post("/api/v1/admin/page-settings/publish", json={"summary": "Promoting Tamil title"}, headers=auth_hdr)
        assert pub_res.status_code == 200
        pub_data = pub_res.json()
        assert pub_data["live"]["version"] == orig_version + 1

        # Verify public live config NOW has the new Tamil title and updated version
        cfg_public_live = client.get("/api/v1/group-tours/config").json()
        assert cfg_public_live["content"]["hero_title"]["ta"] == "ஸ்பெஷல் குழுப் பயணங்கள்"
        assert cfg_public_live["version"] == orig_version + 1

        # 4. Check history contains version 1
        hist_res = client.get("/api/v1/admin/page-settings/history", headers=auth_hdr)
        assert hist_res.status_code == 200
        history = hist_res.json()
        assert len(history) >= 1
        v1_entry = next(h for h in history if h["version"] == 1)
        assert v1_entry["content"]["hero_title"]["ta"] == orig_ta_title

        # 5. Restore version 1 into draft
        restore_res = client.post(f"/api/v1/admin/page-settings/history/{v1_entry['id']}/restore", headers=auth_hdr)
        assert restore_res.status_code == 200
        restored_data = restore_res.json()
        assert restored_data["draft"]["content"]["hero_title"]["ta"] == orig_ta_title

    finally:
        app.dependency_overrides.clear()


def test_acceptance_criteria_tour_leader_toggle(db_session):
    """
    Acceptance criteria test:
    Switch off the leader row in page settings display options and verify
    it reflects as show_tour_leader: False in the public config.
    """
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)

    try:
        admin = User(
            email="admin_accept@roamyvibes.com",
            name="Acceptance Admin",
            role=Role.ADMIN,
            password_hash="mock",
            is_active=True,
        )
        db_session.add(admin)
        db_session.commit()
        token = create_access_token(admin.id, admin.role)
        auth_hdr = {"Authorization": f"Bearer {token}"}

        # Check default live has show_tour_leader: True
        cfg1 = client.get("/api/v1/group-tours/config").json()
        assert cfg1["display_settings"]["show_tour_leader"] is True

        # Toggle show_tour_leader off in draft
        draft_payload = {
            "content": dict(cfg1["content"]),
            "filters": dict(cfg1["filters_config"]),
            "display": {**dict(cfg1["display_settings"]), "show_tour_leader": False},
            "seo": dict(cfg1["seo"]),
            "summary": "Hide tour leader row",
        }
        client.put("/api/v1/admin/page-settings/draft", json=draft_payload, headers=auth_hdr)

        # Publish the change
        client.post("/api/v1/admin/page-settings/publish", json={"summary": "Disabled tour leader row"}, headers=auth_hdr)

        # Verify public config now returns show_tour_leader: False
        cfg2 = client.get("/api/v1/group-tours/config").json()
        assert cfg2["display_settings"]["show_tour_leader"] is False

    finally:
        app.dependency_overrides.clear()
