import json
import urllib.request
import urllib.error

BASE_URL = "http://127.0.0.1:8010/api/v1"

def get_err_msg(res):
    if isinstance(res, dict):
        if "error" in res and isinstance(res["error"], dict):
            return res["error"].get("message", str(res))
        return res.get("detail", str(res))
    return str(res)

def api_request(path, method="GET", data=None, token=None):
    url = f"{BASE_URL}{path}"
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    
    encoded_data = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=encoded_data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            status_code = resp.status
            body = resp.read().decode("utf-8")
            return status_code, json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        status_code = e.code
        body = e.read().decode("utf-8")
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = body
        return status_code, parsed

def run_tests():
    print("=" * 60)
    print("STARTING PHASE 3 BACKEND CRUD API TEST SUITE")
    print("=" * 60)

    # 1. AUTHENTICATION
    print("\n[AUTH] Logging in as Super Admin...")
    code, res = api_request("/auth/login", method="POST", data={
        "email": "admin@roamyvibes.com",
        "password": "ChangeMe@12345"
    })
    assert code == 200, f"Login failed: {code} {res}"
    token = res.get("access_token")
    assert token, "No access token received"
    print(f"SUCCESS: Logged in as {res['user']['email']} (Role: {res['user']['role']})")

    # Clean up any leftover test data from previous runs if any
    for leftover_slug in ["phase3-test-paradise", "phase3-test-paradise-updated"]:
        code, prev = api_request(f"/destinations/{leftover_slug}")
        if code == 200 and "id" in prev:
            api_request(f"/destinations/{prev['id']}", method="DELETE", token=token)

    for leftover_slug in ["phase3-alpine-region", "phase3-alpine-highlands"]:
        code, prev = api_request(f"/regions/{leftover_slug}")
        if code == 200 and "id" in prev:
            api_request(f"/regions/{prev['id']}", method="DELETE", token=token)

    for leftover_slug in ["phase3-luxury-wellness", "phase3-luxury-wellness-spa"]:
        code, prev = api_request(f"/package-categories/{leftover_slug}")
        if code == 200 and "id" in prev:
            api_request(f"/package-categories/{prev['id']}", method="DELETE", token=token)

    for leftover_slug in ["phase3-exotic-royal-rajasthan-voyage"]:
        code, prev = api_request(f"/packages/{leftover_slug}", token=token)
        if code == 200 and "id" in prev:
            api_request(f"/packages/{prev['id']}", method="DELETE", token=token)

    # -------------------------------------------------------------
    # MODULE 1: DESTINATION MANAGEMENT
    # -------------------------------------------------------------
    print("\n" + "=" * 40)
    print("MODULE 1: DESTINATION MANAGEMENT")
    print("=" * 40)

    # GET /destinations (public root listing)
    code, res = api_request("/destinations")
    assert code == 200, f"GET /destinations failed: {code}"
    print(f"1. GET /destinations (roots): {len(res)} root destinations found: {[d['name'] for d in res]}")

    # GET /destinations?all=true
    code, res = api_request("/destinations?all=true")
    assert code == 200, f"GET /destinations?all=true failed: {code}"
    total_dests = len(res)
    print(f"2. GET /destinations?all=true: {total_dests} total destinations across hierarchy")

    # POST /destinations (Create new destination)
    test_dest_payload = {
        "name": "Phase3 Test Paradise",
        "slug": "phase3-test-paradise",
        "type": "city",
        "parent_id": None,
        "description": "A breathtaking tropical paradise for testing Phase 3 CRUD",
        "image_url": "https://images.unsplash.com/photo-test",
        "sort_order": 99,
        "is_active": True,
        "status": "ACTIVE",
        "is_coming_soon": False
    }
    code, res = api_request("/destinations", method="POST", data=test_dest_payload, token=token)
    assert code == 201, f"POST /destinations failed: {code} {res}"
    dest_id = res["id"]
    print(f"3. POST /destinations: Created ID={dest_id}, slug='{res['slug']}', name='{res['name']}' (HTTP {code})")

    # Duplicate slug check (Conflict 409)
    code, res = api_request("/destinations", method="POST", data=test_dest_payload, token=token)
    assert code == 409, f"Duplicate slug check failed: expected 409, got {code}"
    print(f"4. POST /destinations (Duplicate Slug): Correctly rejected with HTTP 409 Conflict: {get_err_msg(res)}")

    # GET /destinations/{id} (numeric & slug)
    code, res_num = api_request(f"/destinations/{dest_id}")
    assert code == 200 and res_num["id"] == dest_id, f"GET /destinations/{dest_id} failed: {code}"
    code, res_slug = api_request(f"/destinations/phase3-test-paradise")
    assert code == 200 and res_slug["id"] == dest_id, f"GET /destinations/phase3-test-paradise failed: {code}"
    print(f"5. GET /destinations/{{id}}: Retrieved by numeric ID ({res_num['name']}) and by slug ({res_slug['slug']}) (HTTP 200)")

    # PUT /destinations/{id} (Update destination)
    update_dest_payload = {
        "name": "Phase3 Test Paradise Updated",
        "slug": "phase3-test-paradise-updated",
        "type": "state",
        "parent_id": None,
        "description": "Updated description with new activities",
        "image_url": "https://images.unsplash.com/photo-updated",
        "sort_order": 50,
        "is_active": True,
        "status": "ACTIVE",
        "is_coming_soon": False
    }
    code, res = api_request(f"/destinations/{dest_id}", method="PUT", data=update_dest_payload, token=token)
    assert code == 200 and res["name"] == "Phase3 Test Paradise Updated", f"PUT /destinations/{dest_id} failed: {code}"
    print(f"6. PUT /destinations/{{id}}: Updated name='{res['name']}', slug='{res['slug']}' (HTTP 200)")

    # Safe Deletion: verify destination with packages cannot be deleted
    code, res = api_request("/destinations/1", method="DELETE", token=token)
    assert code == 400, f"Expected 400 when deleting destination with dependencies, got {code}"
    print(f"7. DELETE /destinations/1 (Safe deletion check): Correctly rejected with HTTP 400: {get_err_msg(res)}")

    # DELETE /destinations/{id} (Clean up test destination)
    code, res = api_request(f"/destinations/{dest_id}", method="DELETE", token=token)
    assert code == 204, f"DELETE /destinations/{dest_id} failed: {code}"
    print(f"8. DELETE /destinations/{{id}}: Test destination {dest_id} deleted successfully (HTTP 204)")

    # -------------------------------------------------------------
    # MODULE 2: REGION MANAGEMENT
    # -------------------------------------------------------------
    print("\n" + "=" * 40)
    print("MODULE 2: REGION MANAGEMENT")
    print("=" * 40)

    # GET /regions
    code, res = api_request("/regions")
    assert code == 200, f"GET /regions failed: {code}"
    print(f"1. GET /regions: Found {len(res)} regions: {[r['name'] for r in res]}")

    # GET /regions?destination_id=1
    code, res_filtered = api_request("/regions?destination_id=1")
    assert code == 200, f"GET /regions?destination_id=1 failed: {code}"
    print(f"2. GET /regions?destination_id=1: Filtered {len(res_filtered)} regions for destination ID=1")

    # POST /regions (Create region)
    test_region_payload = {
        "name": "Phase3 Alpine Region",
        "slug": "phase3-alpine-region",
        "destination_id": 1, # India
        "description": "High mountain valleys and scenic trails",
        "cover_image": "https://images.unsplash.com/alpine",
        "status": "ACTIVE",
        "display_order": 20
    }
    code, res = api_request("/regions", method="POST", data=test_region_payload, token=token)
    assert code == 201, f"POST /regions failed: {code} {res}"
    region_id = res["id"]
    print(f"3. POST /regions: Created region ID={region_id}, name='{res['name']}', slug='{res['slug']}' (HTTP 201)")

    # Invalid destination_id validation
    bad_region_payload = dict(test_region_payload, slug="bad-region", destination_id=99999)
    code, res = api_request("/regions", method="POST", data=bad_region_payload, token=token)
    assert code == 400, f"Invalid destination_id check failed: expected 400, got {code}"
    print(f"4. POST /regions (Invalid destination_id): Correctly rejected with HTTP 400: {get_err_msg(res)}")

    # GET /regions/{id}
    code, res_num = api_request(f"/regions/{region_id}")
    assert code == 200 and res_num["id"] == region_id, f"GET /regions/{region_id} failed"
    code, res_slug = api_request("/regions/phase3-alpine-region")
    assert code == 200 and res_slug["id"] == region_id, f"GET /regions/slug failed"
    print(f"5. GET /regions/{{id}}: Retrieved by numeric ID and by slug (HTTP 200)")

    # PUT /regions/{id}
    update_region_payload = {
        "name": "Phase3 Alpine Highlands",
        "slug": "phase3-alpine-highlands",
        "destination_id": 1,
        "description": "Updated highlands description",
        "cover_image": "https://images.unsplash.com/alpine-updated",
        "status": "ACTIVE",
        "display_order": 25
    }
    code, res = api_request(f"/regions/{region_id}", method="PUT", data=update_region_payload, token=token)
    assert code == 200 and res["name"] == "Phase3 Alpine Highlands", f"PUT /regions/{region_id} failed"
    print(f"6. PUT /regions/{{id}}: Updated name='{res['name']}', slug='{res['slug']}' (HTTP 200)")

    # Safe Deletion: Check that deleting a region with linked packages is prevented
    code, all_regs = api_request("/regions")
    regs_with_pkgs = [r for r in all_regs if r.get("package_count", 0) > 0]
    if regs_with_pkgs:
        target_reg = regs_with_pkgs[0]
        code, res = api_request(f"/regions/{target_reg['id']}", method="DELETE", token=token)
        assert code == 400, f"Expected 400 when deleting region with packages, got {code}"
        print(f"7. DELETE /regions/{target_reg['id']} (Safe deletion check): Correctly rejected with HTTP 400: {get_err_msg(res)}")

    # DELETE /regions/{id} (Clean up test region)
    code, res = api_request(f"/regions/{region_id}", method="DELETE", token=token)
    assert code == 204, f"DELETE /regions/{region_id} failed: {code}"
    print(f"8. DELETE /regions/{{id}}: Test region {region_id} deleted successfully (HTTP 204)")

    # -------------------------------------------------------------
    # MODULE 3: CATEGORY MANAGEMENT
    # -------------------------------------------------------------
    print("\n" + "=" * 40)
    print("MODULE 3: CATEGORY MANAGEMENT")
    print("=" * 40)

    # GET /package-categories
    code, res = api_request("/package-categories")
    assert code == 200, f"GET /package-categories failed: {code}"
    print(f"1. GET /package-categories: Found {len(res)} categories: {[c['name'] for c in res]}")

    # POST /package-categories
    test_cat_payload = {
        "name": "Phase3 Luxury Wellness",
        "slug": "phase3-luxury-wellness",
        "description": "Premium spa, ayurveda and retreat tours",
        "status": "ACTIVE",
        "display_order": 90
    }
    code, res = api_request("/package-categories", method="POST", data=test_cat_payload, token=token)
    assert code == 201, f"POST /package-categories failed: {code} {res}"
    cat_id = res["id"]
    print(f"2. POST /package-categories: Created category ID={cat_id}, name='{res['name']}', slug='{res['slug']}' (HTTP 201)")

    # Duplicate slug check
    code, res = api_request("/package-categories", method="POST", data=test_cat_payload, token=token)
    assert code == 409, f"Duplicate category slug check failed: expected 409, got {code}"
    print(f"3. POST /package-categories (Duplicate Slug): Correctly rejected with HTTP 409: {get_err_msg(res)}")

    # GET /package-categories/{id}
    code, res_num = api_request(f"/package-categories/{cat_id}")
    assert code == 200 and res_num["id"] == cat_id
    code, res_slug = api_request("/package-categories/phase3-luxury-wellness")
    assert code == 200 and res_slug["id"] == cat_id
    print(f"4. GET /package-categories/{{id}}: Retrieved by numeric ID and by slug (HTTP 200)")

    # PUT /package-categories/{id}
    update_cat_payload = {
        "name": "Phase3 Luxury Wellness & Spa",
        "slug": "phase3-luxury-wellness-spa",
        "description": "Updated spa retreats description",
        "status": "ACTIVE",
        "display_order": 95
    }
    code, res = api_request(f"/package-categories/{cat_id}", method="PUT", data=update_cat_payload, token=token)
    assert code == 200 and res["name"] == "Phase3 Luxury Wellness & Spa"
    print(f"5. PUT /package-categories/{{id}}: Updated name='{res['name']}', slug='{res['slug']}' (HTTP 200)")

    # Safe Deletion: Check that deleting a category with packages is rejected
    code, all_cats = api_request("/package-categories")
    cats_with_pkgs = [c for c in all_cats if c.get("package_count", 0) > 0]
    if cats_with_pkgs:
        target_cat = cats_with_pkgs[0]
        code, res = api_request(f"/package-categories/{target_cat['id']}", method="DELETE", token=token)
        assert code == 400, f"Expected 400 when deleting category with packages, got {code}"
        print(f"6. DELETE /package-categories/{target_cat['id']} (Safe deletion check): Correctly rejected with HTTP 400: {get_err_msg(res)}")

    # DELETE /package-categories/{id} (Clean up test category)
    code, res = api_request(f"/package-categories/{cat_id}", method="DELETE", token=token)
    assert code == 204, f"DELETE /package-categories/{cat_id} failed: {code}"
    print(f"7. DELETE /package-categories/{{id}}: Test category {cat_id} deleted successfully (HTTP 204)")

    # -------------------------------------------------------------
    # MODULE 4: PACKAGE MANAGEMENT
    # -------------------------------------------------------------
    print("\n" + "=" * 40)
    print("MODULE 4: PACKAGE MANAGEMENT")
    print("=" * 40)

    # 1. Verify existing packages and category filtering
    code, res = api_request("/packages?page_size=30")
    assert code == 200, f"GET /packages failed: {code}"
    print(f"1. GET /packages: {res['total']} total published packages in database")
    assert res["total"] >= 18, f"Expected at least 18 existing packages, found {res['total']}"

    # Category filters check
    for cat_slug in ["spiritual", "honeymoon", "family", "friends", "adventure", "international"]:
        code, cat_res = api_request(f"/packages?category={cat_slug}&page_size=5")
        assert code == 200
        print(f"   - Category filter '{cat_slug}': {cat_res['total']} matching package(s)")

    # 2. POST /packages (Create new test package)
    test_pkg_payload = {
        "title": "Phase3 Exotic Royal Rajasthan Voyage",
        "slug": "phase3-exotic-royal-rajasthan-voyage",
        "destination_id": 1, # India
        "category": "family",
        "summary": "An extraordinary 6-day royal journey through forts, palaces, and deserts.",
        "description": "Experience Rajasthan with luxury heritage stays, camel safaris, and fine cuisine.",
        "duration_days": 6,
        "duration_nights": 5,
        "base_price": 4500000, # Rs 45,000 in paise
        "cover_image": "https://images.unsplash.com/rajasthan-test",
        "themes": ["heritage", "culture", "desert"],
        "suitable_for": ["family", "couples"],
        "highlights": ["Amber Fort tour", "Camel safari in Thar", "Udaipur boat cruise"],
        "itinerary": [
            {"day": 1, "title": "Arrival in Jaipur", "description": "Check in at heritage hotel and relax"},
            {"day": 2, "title": "Jaipur Forts", "description": "Amber Fort and Hawa Mahal"},
            {"day": 3, "title": "Jodhpur", "description": "Mehrangarh Fort exploration"},
            {"day": 4, "title": "Jaisalmer Dunes", "description": "Camel safari at Sam sand dunes"},
            {"day": 5, "title": "Udaipur", "description": "City Palace and Lake Pichola"},
            {"day": 6, "title": "Departure", "description": "Transfer to airport with memories"}
        ],
        "inclusions": ["5-star hotel accommodation", "Daily breakfast & dinner", "Private AC chauffeur"],
        "exclusions": ["Airfare", "Personal expenses"],
        "departure_cities": ["Delhi", "Mumbai", "Chennai"],
        "rating": 4.9,
        "status": "DRAFT",
        "is_trending": True,
        "is_viral": False,
        "is_premium_group": False
    }
    code, res = api_request("/packages", method="POST", data=test_pkg_payload, token=token)
    assert code == 201, f"POST /packages failed: {code} {res}"
    pkg_id = res["id"]
    print(f"2. POST /packages: Created package ID={pkg_id}, slug='{res['slug']}', status='{res['status']}' (HTTP 201)")

    # 3. Duplicate slug check
    code, res = api_request("/packages", method="POST", data=test_pkg_payload, token=token)
    assert code == 409, f"Duplicate package slug check failed: expected 409, got {code}"
    print(f"3. POST /packages (Duplicate Slug): Correctly rejected with HTTP 409 Conflict: {get_err_msg(res)}")

    # 4. GET /packages/{id} (numeric & slug)
    code, res_num = api_request(f"/packages/{pkg_id}", token=token)
    assert code == 200 and res_num["id"] == pkg_id, f"GET /packages/{pkg_id} failed"
    code, res_slug = api_request("/packages/phase3-exotic-royal-rajasthan-voyage", token=token)
    assert code == 200 and res_slug["id"] == pkg_id, f"GET /packages/slug failed"
    print(f"4. GET /packages/{{id}}: Retrieved by numeric ID and by slug (HTTP 200)")

    # 5. PUT /packages/{id} (Update package)
    update_pkg_payload = dict(test_pkg_payload)
    update_pkg_payload["title"] = "Phase3 Exotic Royal Rajasthan Luxury Voyage"
    update_pkg_payload["base_price"] = 4800000
    update_pkg_payload["duration_days"] = 7
    update_pkg_payload["duration_nights"] = 6
    code, res = api_request(f"/packages/{pkg_id}", method="PUT", data=update_pkg_payload, token=token)
    assert code == 200 and res["base_price"] == 4800000, f"PUT /packages/{pkg_id} failed: {code}"
    print(f"5. PUT /packages/{{id}}: Updated title='{res['title']}', price={res['base_price']} (HTTP 200)")

    # 6. Publish / Unpublish functionality
    # POST /packages/{id}/publish
    code, res = api_request(f"/packages/{pkg_id}/publish", method="POST", token=token)
    assert code == 200 and res["status"] == "PUBLISHED", f"Publish failed: {code} {res}"
    print(f"6. POST /packages/{{id}}/publish: Status changed to '{res['status']}' (HTTP 200)")

    # Public visibility check: should now appear in public listing
    code, res = api_request(f"/packages/{pkg_id}")
    assert code == 200, f"Public GET /packages/{pkg_id} failed after publish"
    print(f"   - Verified public visibility: Package is accessible without auth (HTTP 200)")

    # POST /packages/{id}/unpublish
    code, res = api_request(f"/packages/{pkg_id}/unpublish", method="POST", token=token)
    assert code == 200 and res["status"] == "UNPUBLISHED", f"Unpublish failed: {code} {res}"
    print(f"7. POST /packages/{{id}}/unpublish: Status changed to '{res['status']}' (HTTP 200)")

    # Public visibility check: should NOT be accessible to public when unpublished
    code, res = api_request(f"/packages/{pkg_id}")
    assert code == 404, f"Public GET /packages/{pkg_id} should return 404 when unpublished, got {code}"
    print(f"   - Verified public protection: Public request returned HTTP 404 as expected")

    # PATCH /packages/{id}/status?status=DRAFT
    code, res = api_request(f"/packages/{pkg_id}/status?status=DRAFT", method="PATCH", token=token)
    assert code == 200 and res["status"] == "DRAFT", f"PATCH status failed: {code}"
    print(f"8. PATCH /packages/{{id}}/status: Status updated to '{res['status']}' via quick toggle (HTTP 200)")

    # 7. DELETE /packages/{id}
    code, res = api_request(f"/packages/{pkg_id}", method="DELETE", token=token)
    assert code == 204, f"DELETE /packages/{pkg_id} failed: {code}"
    print(f"9. DELETE /packages/{{id}}: Test package {pkg_id} deleted successfully (HTTP 204)")

    # Verification of original packages preservation
    code, res = api_request("/packages?page_size=30")
    print(f"10. Final check: {res['total']} published packages safely preserved in database")

    print("\n" + "=" * 60)
    print("ALL PHASE 3 BACKEND CRUD TESTS PASSED SUCCESSFULLY!")
    print("=" * 60)

if __name__ == "__main__":
    run_tests()
