def test_health(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_register_login_and_rbac(client, admin_headers):
    r = client.post("/api/v1/auth/register", json={"name": "Asha", "email": "asha@example.com", "password": "Password123"})
    assert r.status_code == 201
    token = r.json()["access_token"]
    cust = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/auth/me", headers=cust).json()["role"] == "CUSTOMER"
    assert client.get("/api/v1/users", headers=cust).status_code == 403      # customer cannot list users
    assert client.get("/api/v1/users", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/users").status_code == 401                     # anonymous


def test_package_flow_wizard_and_booking(client, admin_headers):
    dest = client.post("/api/v1/destinations", headers=admin_headers, json={
        "name": "Bali", "country": "Indonesia", "kind": "international", "best_months": [4, 5, 9], "is_trending": True}).json()
    pkg = client.post("/api/v1/packages", headers=admin_headers, json={
        "title": "Bali Escape 6D/5N", "destination_id": dest["id"], "category": "honeymoon",
        "duration_days": 6, "duration_nights": 5, "base_price": 4500000, "themes": ["beach", "luxury"],
        "suitable_for": ["couple"], "itinerary": [{"day": 1, "title": "Arrival", "description": "Transfer to resort"}]}).json()
    assert pkg["status"] == "DRAFT"
    assert client.get(f"/api/v1/packages/{pkg['slug']}").status_code == 404          # hidden until published
    assert client.post(f"/api/v1/packages/{pkg['id']}/publish", headers=admin_headers).status_code == 200
    listing = client.get("/api/v1/packages").json()
    assert listing["total"] == 1
    recs = client.post("/api/v1/packages/wizard", json={"destination": "Bali", "budget_per_person": 60000, "days": 6,
                                                         "experiences": ["beach"], "traveller_type": "couple"}).json()
    assert recs and recs[0]["slug"] == pkg["slug"] and recs[0]["reasons"]
    q = client.post(f"/api/v1/packages/{pkg['id']}/quote", json={"adults": 2, "children": 0}).json()
    assert q["subtotal"] == 9000000 and q["tcs"] > 0 and q["total"] == q["subtotal"] + q["gst"] + q["tcs"]

    cust = client.post("/api/v1/auth/register", json={"name": "Ravi", "email": "ravi@example.com", "password": "Password123"}).json()
    h = {"Authorization": f"Bearer {cust['access_token']}"}
    b = client.post("/api/v1/bookings", headers=h, json={"package_id": pkg["id"], "adults": 2}).json()
    assert b["status"] == "PENDING"
    paid = client.post(f"/api/v1/bookings/{b['id']}/pay", headers=h, json={}).json()
    assert paid["status"] == "PARTIALLY_PAID" and paid["paid_amount"] == b["price_breakdown"]["advance"]
    done = client.post(f"/api/v1/bookings/{b['id']}/pay", headers=h, json={}).json()
    assert done["status"] == "CONFIRMED"
    other = client.post("/api/v1/auth/register", json={"name": "Sam", "email": "sam@example.com", "password": "Password123"}).json()
    oh = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"/api/v1/bookings/{b['id']}", headers=oh).status_code == 403   # ownership enforced


def test_leads_assignment_and_scoping(client, admin_headers):
    for i in (1, 2):
        client.post("/api/v1/users", headers=admin_headers, json={
            "name": f"Exec {i}", "email": f"exec{i}@roamyvibes.test", "password": "Password123", "role": "SALES_EXECUTIVE"})
    lead = client.post("/api/v1/leads", json={"name": "Meena", "mobile": "9876543210", "destination": "Bali",
                                              "travel_date": "2026-12", "people_count": 4, "budget": "50-100k",
                                              "source": "CALLBACK", "consent": True}).json()
    assert lead["assigned_to"] and lead["score"] == "HOT"
    again = client.post("/api/v1/leads", json={"name": "Meena", "mobile": "9876543210"}).json()
    assert again["id"] == lead["id"]                                        # duplicate merged
    owner = next(e for e in (1, 2) if True)  # login as both execs; only the owner can open the lead
    statuses = []
    for i in (1, 2):
        r = client.post("/api/v1/auth/login", json={"email": f"exec{i}@roamyvibes.test", "password": "Password123"}).json()
        h = {"Authorization": f"Bearer {r['access_token']}"}
        statuses.append(client.get(f"/api/v1/leads/{lead['id']}", headers=h).status_code)
    assert sorted(statuses) == [200, 403]
    assert client.get("/api/v1/dashboard/stats", headers=admin_headers).json()["total_enquiries"] >= 1


def test_ai_chat(client):
    r = client.post("/api/v1/ai/chat", json={"message": "How much advance payment is required?"}).json()
    assert "advance" in r["reply"].lower()
    r = client.post("/api/v1/ai/chat", json={"message": "I want a Bali beach trip 6 days under 60k"}).json()
    assert r["packages"] or "destination" in r["reply"].lower()
    assert client.post("/api/v1/ai/chat", json={"message": "talk to a human"}).json()["handoff"] is True
