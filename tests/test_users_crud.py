def test_users_crud_and_authorization_guards(client, admin_headers):
    # Create an Admin user and a Sales Executive user via Super Admin
    admin_res = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "name": "Portal Admin",
            "email": "portal.admin@roamyvibes.test",
            "mobile": "+919900001111",
            "password": "Password123!",
            "role": "ADMIN",
        },
    )
    assert admin_res.status_code == 201, admin_res.text
    admin_user = admin_res.json()

    staff_res = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "name": "Staff Planner",
            "email": "staff.planner@roamyvibes.test",
            "password": "Password123!",
            "role": "TRAVEL_PLANNER",
        },
    )
    assert staff_res.status_code == 201, staff_res.text
    staff_user = staff_res.json()

    # Duplicate email on create fails with 409
    dup_create = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "name": "Dup Staff",
            "email": "staff.planner@roamyvibes.test",
            "password": "Password123!",
            "role": "SALES_EXECUTIVE",
        },
    )
    assert dup_create.status_code == 409

    # Update name, email, mobile, role on staff user
    upd = client.patch(
        f"/api/v1/users/{staff_user['id']}",
        headers=admin_headers,
        json={
            "name": "Senior Planner",
            "email": "senior.planner@roamyvibes.test",
            "mobile": "+919900002222",
            "role": "FINANCE",
        },
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["name"] == "Senior Planner"
    assert upd.json()["email"] == "senior.planner@roamyvibes.test"
    assert upd.json()["mobile"] == "+919900002222"
    assert upd.json()["role"] == "FINANCE"

    # Duplicate email on update fails with 409
    dup_upd = client.patch(
        f"/api/v1/users/{staff_user['id']}",
        headers=admin_headers,
        json={"email": "portal.admin@roamyvibes.test"},
    )
    assert dup_upd.status_code == 409

    # Login as ADMIN and verify protection guards
    sub_login = client.post(
        "/api/v1/auth/login",
        json={"email": "portal.admin@roamyvibes.test", "password": "Password123!"},
    )
    assert sub_login.status_code == 200
    sub_headers = {"Authorization": f"Bearer {sub_login.json()['access_token']}"}

    # ADMIN cannot deactivate or edit Super Admin (id=1)
    users_list = client.get("/api/v1/users", headers=sub_headers).json()
    super_admin = next(u for u in users_list if u["role"] == "SUPER_ADMIN")
    assert (
        client.patch(
            f"/api/v1/users/{super_admin['id']}",
            headers=sub_headers,
            json={"is_active": False},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/users/{super_admin['id']}", headers=sub_headers).status_code == 403

    # Self-deactivation, self-role-escalation, and self-deletion are blocked
    assert (
        client.patch(
            f"/api/v1/users/{admin_user['id']}",
            headers=sub_headers,
            json={"is_active": False},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/users/{admin_user['id']}",
            headers=sub_headers,
            json={"role": "SUPER_ADMIN"},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/users/{admin_user['id']}", headers=sub_headers).status_code == 403

    # Super Admin cannot be deleted even by self
    assert client.delete(f"/api/v1/users/{super_admin['id']}", headers=admin_headers).status_code == 403

    # Deactivate and re-activate staff user works
    deact = client.patch(
        f"/api/v1/users/{staff_user['id']}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert deact.status_code == 200 and deact.json()["is_active"] is False
    react = client.patch(
        f"/api/v1/users/{staff_user['id']}",
        headers=admin_headers,
        json={"is_active": True},
    )
    assert react.status_code == 200 and react.json()["is_active"] is True

    # Delete unlinked staff user succeeds
    dele = client.delete(f"/api/v1/users/{staff_user['id']}", headers=admin_headers)
    assert dele.status_code == 200 and dele.json()["deleted"] is True
    assert all(u["id"] != staff_user["id"] for u in client.get("/api/v1/users", headers=admin_headers).json())

    # User with existing booking cannot be deleted (409 Conflict preserves booking history)
    ravi = next((u for u in client.get("/api/v1/users", headers=admin_headers).json() if u["email"] == "ravi@example.com"), None)
    if ravi:
        blocked = client.delete(f"/api/v1/users/{ravi['id']}", headers=admin_headers)
        assert blocked.status_code == 409
