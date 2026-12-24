import os
import sys
import json
import urllib.request
import urllib.error

BACKEND_URL = "http://127.0.0.1:8010"

sys.path.insert(0, os.path.dirname(__file__))
from app.database.session import SessionLocal
from app.models import Destination, Region, PackageCategory, Package, User
from app.utils.security import create_access_token, hash_password

results = {}

def log_test(test_name, passed, message=""):
    results[test_name] = (passed, message)
    mark = "PASS" if passed else "FAIL"
    print(f"[{mark}] {test_name}: {message}")

def api_request(method, endpoint, data=None, token=None, files=None, headers=None):
    url = f"{BACKEND_URL}{endpoint}"
    req_headers = headers or {}
    if token:
        req_headers["Authorization"] = f"Bearer {token}"
    req_headers["Origin"] = "http://localhost:5173"

    body = None
    if files:
        boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
        req_headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        parts = []
        for field_name, (filename, file_bytes, content_type) in files.items():
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field_name}\"; filename=\"{filename}\"\r\nContent-Type: {content_type}\r\n\r\n".encode("utf-8") + file_bytes + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(parts)
    elif data is not None:
        req_headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode("utf-8")

    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            content = resp.read().decode("utf-8")
            parsed = json.loads(content) if content.strip().startswith(("{", "[")) else content
            return resp.status, parsed, dict(resp.headers)
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8")
        try:
            parsed_err = json.loads(err_body)
        except Exception:
            parsed_err = err_body
        return e.code, parsed_err, dict(e.headers)
    except Exception as e:
        return 0, str(e), {}

def run_tests():
    print("=" * 65)
    print("PHASE 8 - END-TO-END AUTOMATED VERIFICATION SUITE")
    print("=" * 65)

    db = SessionLocal()
    admin = db.query(User).filter(User.role == "SUPER_ADMIN").first()
    if not admin:
        admin = User(
            email="admin@roamyvibes.com",
            full_name="Super Admin",
            password_hash=hash_password("ChangeMe@12345"),
            role="SUPER_ADMIN",
            is_active=True
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)

    cust = db.query(User).filter(User.role == "CUSTOMER").first()
    if not cust:
        cust = User(
            email="test_cust@roamyvibes.com",
            full_name="Test Customer",
            password_hash=hash_password("Password123!"),
            role="CUSTOMER",
            is_active=True
        )
        db.add(cust)
        db.commit()
        db.refresh(cust)

    admin_token = create_access_token(admin.id, admin.role)
    cust_token = create_access_token(cust.id, cust.role)

    # Initial counts
    init_dest_count = db.query(Destination).count()
    init_reg_count = db.query(Region).count()
    init_cat_count = db.query(PackageCategory).count()
    init_pkg_count = db.query(Package).count()
    db.close()

    print(f"Baseline Counts -> Destinations: {init_dest_count}, Regions: {init_reg_count}, Categories: {init_cat_count}, Packages: {init_pkg_count}\n")

    # ----------------------------------------------------
    # TEST 1 – DESTINATION CRUD
    # ----------------------------------------------------
    print(">>> RUNNING TEST 1: DESTINATION CRUD")
    dest_payload = {
        "name": "Phase 8 Test Country",
        "slug": "phase8-test-country",
        "description": "A wonderful destination for Phase 8 testing.",
        "type": "country",
        "sort_order": 99,
        "status": "ACTIVE",
        "is_active": True,
        "image_url": "https://images.unsplash.com/photo-test-dest"
    }
    status, body, _ = api_request("POST", "/api/v1/destinations", data=dest_payload, token=admin_token)
    dest_id = body.get("id") if status == 201 else None
    log_test("1.1 Destination Create", status == 201 and dest_id is not None, f"Status: {status}, ID: {dest_id}")

    # Edit Details
    dest_payload["name"] = "Phase 8 Test Country Updated"
    dest_payload["description"] = "Updated description for Phase 8."
    status, body, _ = api_request("PUT", f"/api/v1/destinations/{dest_id}", data=dest_payload, token=admin_token)
    log_test("1.2 Destination Edit Details", status == 200 and body.get("name") == "Phase 8 Test Country Updated", f"Status: {status}")

    # Replace Image
    dest_payload["image_url"] = "https://images.unsplash.com/photo-replaced-cover"
    status, body, _ = api_request("PUT", f"/api/v1/destinations/{dest_id}", data=dest_payload, token=admin_token)
    log_test("1.3 Destination Replace Image", status == 200 and body.get("image_url") == "https://images.unsplash.com/photo-replaced-cover", f"Status: {status}")

    # Change Display Order
    dest_payload["sort_order"] = 77
    status, body, _ = api_request("PUT", f"/api/v1/destinations/{dest_id}", data=dest_payload, token=admin_token)
    log_test("1.4 Destination Change Display Order", status == 200 and body.get("sort_order") == 77, f"Status: {status}")

    # Deactivate and Reactivate
    dest_payload["status"] = "INACTIVE"
    dest_payload["is_active"] = False
    status, body, _ = api_request("PUT", f"/api/v1/destinations/{dest_id}", data=dest_payload, token=admin_token)
    deactivated = status == 200 and body.get("status") == "INACTIVE"
    dest_payload["status"] = "ACTIVE"
    dest_payload["is_active"] = True
    status, body, _ = api_request("PUT", f"/api/v1/destinations/{dest_id}", data=dest_payload, token=admin_token)
    reactivated = status == 200 and body.get("status") == "ACTIVE"
    log_test("1.5 Destination Deactivate/Reactivate", deactivated and reactivated, f"Deactivated: {deactivated}, Reactivated: {reactivated}")

    # Safe Deletion: Create a child region attached to destination
    child_reg_payload = {
        "name": "Phase 8 Child Region",
        "slug": "phase8-child-region",
        "destination_id": dest_id,
        "status": "ACTIVE"
    }
    status, child_reg, _ = api_request("POST", "/api/v1/regions", data=child_reg_payload, token=admin_token)
    child_reg_id = child_reg.get("id") if isinstance(child_reg, dict) else None

    # Try deleting parent destination with linked child region -> must fail with 400
    status, err_body, _ = api_request("DELETE", f"/api/v1/destinations/{dest_id}", token=admin_token)
    log_test("1.6 Destination Safe Deletion (Blocked when has children)", status == 400, f"Status: {status}")

    # Delete the child region first
    if child_reg_id:
        api_request("DELETE", f"/api/v1/regions/{child_reg_id}", token=admin_token)
    # Now delete parent destination -> must succeed
    status, _, _ = api_request("DELETE", f"/api/v1/destinations/{dest_id}", token=admin_token)
    log_test("1.7 Destination Clean Safe Deletion", status == 204, f"Status: {status}")

    # ----------------------------------------------------
    # TEST 2 – REGION CRUD
    # ----------------------------------------------------
    print("\n>>> RUNNING TEST 2: REGION CRUD")
    reg_north_payload = {
        "name": "Phase 8 North India Hills",
        "slug": "phase8-north-india-hills",
        "destination_id": 1, # India
        "description": "Scenic hills of North India.",
        "display_order": 90,
        "status": "ACTIVE",
        "cover_image": "https://images.unsplash.com/north-india-hills"
    }
    status, reg_north, _ = api_request("POST", "/api/v1/regions", data=reg_north_payload, token=admin_token)
    reg_north_id = reg_north.get("id") if status == 201 else None
    log_test("2.1 Region Create (North India)", status == 201 and reg_north_id is not None, f"Status: {status}, ID: {reg_north_id}")

    reg_south_payload = {
        "name": "Phase 8 South India Coast",
        "slug": "phase8-south-india-coast",
        "destination_id": 1, # India
        "description": "Tropical coasts of South India.",
        "display_order": 91,
        "status": "ACTIVE",
        "cover_image": "https://images.unsplash.com/south-india-coast"
    }
    status, reg_south, _ = api_request("POST", "/api/v1/regions", data=reg_south_payload, token=admin_token)
    reg_south_id = reg_south.get("id") if status == 201 else None
    log_test("2.2 Region Create (South India)", status == 201 and reg_south_id is not None, f"Status: {status}, ID: {reg_south_id}")

    # Upload Real Region Image
    dummy_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    status, upload_body, _ = api_request("POST", "/api/v1/uploads/image", files={"file": ("test_region.png", dummy_png, "image/png")}, token=admin_token)
    uploaded_url = upload_body.get("url") if status == 200 else None
    log_test("2.3 Region Real Image Upload", status == 200 and uploaded_url is not None, f"Uploaded URL: {uploaded_url}")

    # Edit Details & Image
    reg_north_payload["name"] = "Phase 8 North India Luxury Hills"
    reg_north_payload["cover_image"] = uploaded_url or "https://images.unsplash.com/upgraded-hills"
    reg_north_payload["display_order"] = 95
    status, updated_reg, _ = api_request("PUT", f"/api/v1/regions/{reg_north_id}", data=reg_north_payload, token=admin_token)
    log_test("2.4 Region Edit Details & Image", status == 200 and updated_reg.get("name") == "Phase 8 North India Luxury Hills", f"Status: {status}")

    # Change Parent Destination Validation
    bad_parent_payload = dict(reg_north_payload)
    bad_parent_payload["destination_id"] = 999999
    status, _, _ = api_request("PUT", f"/api/v1/regions/{reg_north_id}", data=bad_parent_payload, token=admin_token)
    invalid_dest_blocked = status == 400
    valid_parent_payload = dict(reg_north_payload)
    valid_parent_payload["destination_id"] = 1
    status, _, _ = api_request("PUT", f"/api/v1/regions/{reg_north_id}", data=valid_parent_payload, token=admin_token)
    valid_dest_ok = status == 200
    log_test("2.5 Region Parent Destination Validation", invalid_dest_blocked and valid_dest_ok, f"Invalid blocked: {invalid_dest_blocked}, Valid updated: {valid_dest_ok}")

    # Deactivate and Reactivate
    reg_north_payload["status"] = "INACTIVE"
    status, body, _ = api_request("PUT", f"/api/v1/regions/{reg_north_id}", data=reg_north_payload, token=admin_token)
    reg_deactivated = status == 200 and body.get("status") == "INACTIVE"
    reg_north_payload["status"] = "ACTIVE"
    status, body, _ = api_request("PUT", f"/api/v1/regions/{reg_north_id}", data=reg_north_payload, token=admin_token)
    reg_reactivated = status == 200 and body.get("status") == "ACTIVE"
    log_test("2.6 Region Deactivate/Reactivate", reg_deactivated and reg_reactivated, f"Deactivated: {reg_deactivated}, Reactivated: {reg_reactivated}")

    # Safe Deletion with linked package
    test_pkg_payload = {
        "title": "Phase 8 Region Lock Package",
        "slug": "phase8-region-lock-pkg",
        "destination_id": 1,
        "region_id": reg_north_id,
        "category_id": 13,
        "duration_days": 4,
        "duration_nights": 3,
        "base_price": 1499900,
        "status": "DRAFT",
        "cover_image": "https://images.unsplash.com/pkg-test"
    }
    status, locked_pkg, _ = api_request("POST", "/api/v1/packages", data=test_pkg_payload, token=admin_token)
    locked_pkg_id = locked_pkg.get("id") if isinstance(locked_pkg, dict) else None

    status, _, _ = api_request("DELETE", f"/api/v1/regions/{reg_north_id}", token=admin_token)
    log_test("2.7 Region Safe Deletion (Blocked when has packages)", status == 400, f"Status: {status}")

    # Clean up test package and regions
    if locked_pkg_id:
        api_request("DELETE", f"/api/v1/packages/{locked_pkg_id}", token=admin_token)
    status_del_north, _, _ = api_request("DELETE", f"/api/v1/regions/{reg_north_id}", token=admin_token)
    status_del_south, _, _ = api_request("DELETE", f"/api/v1/regions/{reg_south_id}", token=admin_token)
    log_test("2.8 Regions Clean Safe Deletion", status_del_north == 204 and status_del_south == 204, f"North Del: {status_del_north}, South Del: {status_del_south}")

    # ----------------------------------------------------
    # TEST 3 – CATEGORY CRUD
    # ----------------------------------------------------
    print("\n>>> RUNNING TEST 3: CATEGORY CRUD")
    cat_payload = {
        "name": "Phase 8 Eco Wildlife",
        "slug": "phase8-eco-wildlife",
        "description": "Jungle safaris and eco wildlife tours.",
        "display_order": 50,
        "status": "ACTIVE"
    }
    status, cat_body, _ = api_request("POST", "/api/v1/package-categories", data=cat_payload, token=admin_token)
    cat_id = cat_body.get("id") if status == 201 else None
    log_test("3.1 Category Create", status == 201 and cat_id is not None, f"Status: {status}, ID: {cat_id}")

    # Edit Category
    cat_payload["name"] = "Phase 8 Luxury Wildlife Safaris"
    status, cat_edited, _ = api_request("PUT", f"/api/v1/package-categories/{cat_id}", data=cat_payload, token=admin_token)
    log_test("3.2 Category Edit", status == 200 and cat_edited.get("name") == "Phase 8 Luxury Wildlife Safaris", f"Status: {status}")

    # Change Display Order
    cat_payload["display_order"] = 99
    status, cat_order, _ = api_request("PUT", f"/api/v1/package-categories/{cat_id}", data=cat_payload, token=admin_token)
    log_test("3.3 Category Change Display Order", status == 200 and cat_order.get("display_order") == 99, f"Status: {status}")

    # Activate / Deactivate
    cat_payload["status"] = "INACTIVE"
    status, body, _ = api_request("PUT", f"/api/v1/package-categories/{cat_id}", data=cat_payload, token=admin_token)
    cat_deactivated = status == 200 and body.get("status") == "INACTIVE"
    cat_payload["status"] = "ACTIVE"
    status, body, _ = api_request("PUT", f"/api/v1/package-categories/{cat_id}", data=cat_payload, token=admin_token)
    cat_reactivated = status == 200 and body.get("status") == "ACTIVE"
    log_test("3.4 Category Activate/Deactivate", cat_deactivated and cat_reactivated, f"Deactivated: {cat_deactivated}, Reactivated: {cat_reactivated}")

    # Safe deletion with linked package
    cat_lock_pkg_payload = {
        "title": "Phase 8 Cat Lock Package",
        "slug": "phase8-cat-lock-pkg",
        "destination_id": 1,
        "region_id": 14,
        "category_id": cat_id,
        "duration_days": 3,
        "duration_nights": 2,
        "base_price": 999900,
        "status": "DRAFT"
    }
    status, cat_lock_pkg, _ = api_request("POST", "/api/v1/packages", data=cat_lock_pkg_payload, token=admin_token)
    cat_pkg_id = cat_lock_pkg.get("id") if isinstance(cat_lock_pkg, dict) else None

    status, _, _ = api_request("DELETE", f"/api/v1/package-categories/{cat_id}", token=admin_token)
    log_test("3.5 Category Safe Deletion (Blocked when has packages)", status == 400, f"Status: {status}")

    # Clean up package, then delete category
    if cat_pkg_id:
        api_request("DELETE", f"/api/v1/packages/{cat_pkg_id}", token=admin_token)
    status_del_cat, _, _ = api_request("DELETE", f"/api/v1/package-categories/{cat_id}", token=admin_token)
    log_test("3.6 Category Clean Safe Deletion", status_del_cat == 204, f"Status: {status_del_cat}")

    # ----------------------------------------------------
    # TEST 4 – PACKAGE CRUD
    # ----------------------------------------------------
    print("\n>>> RUNNING TEST 4: PACKAGE CRUD")
    pkg_payload = {
        "title": "Phase 8 Golden Triangle Deluxe",
        "slug": "phase8-golden-triangle-deluxe",
        "destination_id": 1,
        "region_id": 14, # North India
        "category_id": 13, # Spiritual
        "duration_days": 6,
        "duration_nights": 5,
        "base_price": 2999900, # 29,999 INR in paise
        "summary": "Spectacular luxury tour of Delhi, Agra, and Jaipur.",
        "description": "Experience India's historic heart with private guide, 5-star heritage hotels, and premium transport.",
        "cover_image": "https://images.unsplash.com/photo-golden-triangle",
        "status": "DRAFT"
    }
    status, pkg_body, _ = api_request("POST", "/api/v1/packages", data=pkg_payload, token=admin_token)
    pkg_id = pkg_body.get("id") if status == 201 else None
    price_saved_in_paise = pkg_body.get("base_price") == 2999900
    log_test("4.1 Package Create with Paise Convention", status == 201 and price_saved_in_paise, f"Status: {status}, Saved base_price: {pkg_body.get('base_price')} paise (Rs {pkg_body.get('base_price', 0)/100})")

    # Edit Package
    pkg_payload["title"] = "Phase 8 Golden Triangle Premium Royal"
    pkg_payload["duration_days"] = 7
    pkg_payload["duration_nights"] = 6
    pkg_payload["base_price"] = 3499900 # Rs. 34,999 in paise
    status, pkg_edited, _ = api_request("PUT", f"/api/v1/packages/{pkg_id}", data=pkg_payload, token=admin_token)
    log_test("4.2 Package Edit Details & Price", status == 200 and pkg_edited.get("base_price") == 3499900, f"Status: {status}, Price: {pkg_edited.get('base_price')}")

    # Replace Cover Image
    pkg_payload["cover_image"] = "https://images.unsplash.com/photo-golden-triangle-replaced"
    status, pkg_img_edited, _ = api_request("PUT", f"/api/v1/packages/{pkg_id}", data=pkg_payload, token=admin_token)
    log_test("4.3 Package Replace Cover Image", status == 200 and pkg_img_edited.get("cover_image") == "https://images.unsplash.com/photo-golden-triangle-replaced", f"Status: {status}")

    # Publish Package
    status, pkg_pub, _ = api_request("POST", f"/api/v1/packages/{pkg_id}/publish", token=admin_token)
    published_ok = status == 200 and pkg_pub.get("status") == "PUBLISHED"
    # Verify public visitor can see it
    status_public, pub_pkg_data, _ = api_request("GET", f"/api/v1/packages/{pkg_body.get('slug')}")
    log_test("4.4 Package Publish and Public Visibility", published_ok and status_public == 200, f"Publish Status: {status}, Public Status: {status_public}")

    # Unpublish Package
    status, pkg_unpub, _ = api_request("POST", f"/api/v1/packages/{pkg_id}/unpublish", token=admin_token)
    unpublished_ok = status == 200 and pkg_unpub.get("status") in ["UNPUBLISHED", "DRAFT"]
    # Verify public visitor gets 404
    status_public_unpub, _, _ = api_request("GET", f"/api/v1/packages/{pkg_body.get('slug')}")
    log_test("4.5 Package Unpublish and Public Hidden State", unpublished_ok and status_public_unpub == 404, f"Unpublish Status: {status}, Public Status: {status_public_unpub} (Correct 404)")

    # Delete Package Safely
    status_del_pkg, _, _ = api_request("DELETE", f"/api/v1/packages/{pkg_id}", token=admin_token)
    log_test("4.6 Package Safe Deletion", status_del_pkg == 204, f"Status: {status_del_pkg}")

    # ----------------------------------------------------
    # TEST 5 – FRONTEND INTEGRATION
    # ----------------------------------------------------
    print("\n>>> RUNNING TEST 5: FRONTEND INTEGRATION")
    # Main Destination Cards
    status, dests, _ = api_request("GET", "/api/v1/destinations")
    dest_list = dests if isinstance(dests, list) else dests.get("items", [])
    dest_names = [d["name"] for d in dest_list]
    has_india = any("India" in n for n in dest_names)
    has_intl = any("International" in n for n in dest_names)
    log_test("5.1 Main Destination Cards Data", status == 200 and has_india and has_intl, f"Found {len(dest_list)} destinations: {dest_names[:3]}")

    # Region Cards under India
    status, regions, _ = api_request("GET", "/api/v1/regions?destination_id=1")
    has_pkg_counts = all("package_count" in r for r in regions)
    has_min_price = all("min_price" in r for r in regions)
    log_test("5.2 Region Cards under India with Stats", status == 200 and len(regions) > 0 and has_pkg_counts and has_min_price, f"Found {len(regions)} regions. Counts & min price keys present: {has_pkg_counts}")

    # Package Cards with dynamic fields
    status, pkgs, _ = api_request("GET", "/api/v1/packages?page_size=10")
    pkg_items = pkgs.get("items", [])
    pkg_fields_valid = len(pkg_items) > 0 and all(
        "title" in p and "base_price" in p and "cover_image" in p and "slug" in p
        for p in pkg_items
    )
    log_test("5.3 Package Cards API Payload Integrity", status == 200 and pkg_fields_valid, f"Verified {len(pkg_items)} package cards with cover_image, base_price, duration, slug.")

    # Category Filters
    status_filter, filtered_pkgs, _ = api_request("GET", "/api/v1/packages?category_slug=spiritual")
    log_test("5.4 Category Filtering API", status_filter == 200 and len(filtered_pkgs.get("items", [])) > 0, f"Filtered spiritual packages: {len(filtered_pkgs.get('items', []))}")

    # Region Filters
    status_reg_filter, reg_pkgs, _ = api_request("GET", "/api/v1/packages?region_slug=north-india")
    log_test("5.5 Region Filtering API", status_reg_filter == 200 and len(reg_pkgs.get("items", [])) > 0, f"Filtered north-india packages: {len(reg_pkgs.get('items', []))}")

    # Package Detail Page API
    first_slug = pkg_items[0]["slug"]
    status_detail, detail_body, _ = api_request("GET", f"/api/v1/packages/{first_slug}")
    log_test("5.6 Package Detail Page API", status_detail == 200 and detail_body.get("slug") == first_slug, f"Package: {detail_body.get('title')}, Price: Rs. {detail_body.get('base_price', 0)/100}")

    # Enquiry Flow API (Book Now)
    enquiry_payload = {
        "name": "Phase 8 Tester",
        "email": "tester@roamyvibes.com",
        "mobile": "+919876543210",
        "travel_date": "2026-12-25",
        "people_count": 2,
        "message": "Interested in booking this package via Phase 8 test.",
        "destination": detail_body.get("title"),
        "consent": True
    }
    status_enquiry, enquiry_resp, _ = api_request("POST", "/api/v1/leads", data=enquiry_payload)
    log_test("5.7 Book Now & Enquiry Flow API", status_enquiry in [200, 201], f"Status: {status_enquiry}, Lead ID: {enquiry_resp.get('id') if isinstance(enquiry_resp, dict) else 'OK'}")

    # ----------------------------------------------------
    # TEST 6 – SECURITY
    # ----------------------------------------------------
    print("\n>>> RUNNING TEST 6: SECURITY & VALIDATION")
    # Unauthenticated Access (401)
    status, _, _ = api_request("POST", "/api/v1/destinations", data={"name": "No Auth"})
    unauth_dest = status == 401
    status, _, _ = api_request("POST", "/api/v1/regions", data={"name": "No Auth"})
    unauth_reg = status == 401
    status, _, _ = api_request("POST", "/api/v1/package-categories", data={"name": "No Auth"})
    unauth_cat = status == 401
    status, _, _ = api_request("POST", "/api/v1/packages", data={"title": "No Auth"})
    unauth_pkg = status == 401
    log_test("6.1 Unauthenticated Access Blocked (401)", unauth_dest and unauth_reg and unauth_cat and unauth_pkg, f"Dest: {unauth_dest}, Reg: {unauth_reg}, Cat: {unauth_cat}, Pkg: {unauth_pkg}")

    # Customer Role Access (403)
    status, _, _ = api_request("POST", "/api/v1/destinations", data={"name": "Cust Hack"}, token=cust_token)
    cust_dest = status == 403
    status, _, _ = api_request("POST", "/api/v1/regions", data={"name": "Cust Hack"}, token=cust_token)
    cust_reg = status == 403
    status, _, _ = api_request("POST", "/api/v1/package-categories", data={"name": "Cust Hack"}, token=cust_token)
    cust_cat = status == 403
    status, _, _ = api_request("POST", "/api/v1/packages", data={"title": "Cust Hack"}, token=cust_token)
    cust_pkg = status == 403
    log_test("6.2 Customer Role Access Blocked (403)", cust_dest and cust_reg and cust_cat and cust_pkg, f"Dest: {cust_dest}, Reg: {cust_reg}, Cat: {cust_cat}, Pkg: {cust_pkg}")

    # Invalid Data Validation (422 / 400)
    status, _, _ = api_request("POST", "/api/v1/packages", data={"title": "", "base_price": -500}, token=admin_token)
    log_test("6.3 Invalid Data Validation", status in [400, 422], f"Status: {status} on negative price/empty title")

    # Duplicate Slugs Rejected (409)
    status, _, _ = api_request("POST", "/api/v1/destinations", data={"name": "India Clone", "slug": "india"}, token=admin_token)
    dup_dest = status == 409
    status, _, _ = api_request("POST", "/api/v1/regions", data={"name": "North India Clone", "slug": "north-india", "destination_id": 1}, token=admin_token)
    dup_reg = status == 409
    status, _, _ = api_request("POST", "/api/v1/package-categories", data={"name": "Spiritual Clone", "slug": "spiritual"}, token=admin_token)
    dup_cat = status == 409
    log_test("6.4 Duplicate Slugs Rejected (409 Conflict)", dup_dest and dup_reg and dup_cat, f"Dest: {dup_dest}, Reg: {dup_reg}, Cat: {dup_cat}")

    # Invalid Image Uploads & Traversal Blocked
    exe_bytes = b"MZ\x90\x00\x03\x00\x00\x00"
    status, _, _ = api_request("POST", "/api/v1/uploads/image", files={"file": ("malware.exe", exe_bytes, "application/octet-stream")}, token=admin_token)
    invalid_ext = status == 400
    status, _, _ = api_request("DELETE", "/api/v1/uploads/image?filename=../../../../Windows/System32/cmd.exe", token=admin_token)
    traversal_blocked = status in [400, 404]
    log_test("6.5 Unsafe File Uploads & Path Traversal Blocked", invalid_ext and traversal_blocked, f"Exe blocked: {invalid_ext}, Traversal blocked: {traversal_blocked}")

    # ----------------------------------------------------
    # TEST 7 – REGRESSION VERIFICATION
    # ----------------------------------------------------
    print("\n>>> RUNNING TEST 7: REGRESSION & CORE FUNCTIONALITY")
    db = SessionLocal()
    final_dest_count = db.query(Destination).count()
    final_reg_count = db.query(Region).count()
    final_cat_count = db.query(PackageCategory).count()
    final_pkg_count = db.query(Package).count()
    db.close()

    counts_preserved = (
        final_dest_count == init_dest_count and
        final_reg_count == init_reg_count and
        final_cat_count == init_cat_count and
        final_pkg_count == init_pkg_count
    )
    log_test("7.1 Database Zero-Data-Loss Verification", counts_preserved, f"Destinations: {final_dest_count}/{init_dest_count}, Regions: {final_reg_count}/{init_reg_count}, Categories: {final_cat_count}/{init_cat_count}, Packages: {final_pkg_count}/{init_pkg_count}")

    # South India 6 states check
    status, south_states, _ = api_request("GET", "/api/v1/destinations?parent=south-india")
    south_state_items = south_states if isinstance(south_states, list) else south_states.get("items", [])
    log_test("7.2 South India States Layout Preserved", status == 200 and len(south_state_items) == 6, f"Found {len(south_state_items)} states: {[s['name'] for s in south_state_items]}")

    # North India 9 states check
    status, north_states, _ = api_request("GET", "/api/v1/destinations?parent=north-india")
    north_state_items = north_states if isinstance(north_states, list) else north_states.get("items", [])
    log_test("7.3 North India States Layout Preserved", status == 200 and len(north_state_items) == 9, f"Found {len(north_state_items)} states: {[s['name'] for s in north_state_items]}")

    # State -> Cities check (e.g. Tamil Nadu)
    status, tn_cities, _ = api_request("GET", "/api/v1/destinations?parent=tamil-nadu")
    tn_items = tn_cities if isinstance(tn_cities, list) else tn_cities.get("items", [])
    log_test("7.4 State to City Navigation Preserved", status == 200 and len(tn_items) > 0, f"Found {len(tn_items)} cities in Tamil Nadu: {[c['name'] for c in tn_items]}")

    # Summary
    print("\n" + "=" * 65)
    total_tests = len(results)
    passed_tests = sum(1 for p, _ in results.values() if p)
    print(f"PHASE 8 E2E TEST SUMMARY: {passed_tests}/{total_tests} PASSED ({(passed_tests/total_tests)*100:.1f}%)")
    print("=" * 65)
    if passed_tests < total_tests:
        print("FAILED TESTS:")
        for name, (p, msg) in results.items():
            if not p:
                print(f"  - {name}: {msg}")
    return passed_tests == total_tests

if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
