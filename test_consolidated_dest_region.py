import requests
import sys

BASE_URL = "http://127.0.0.1:8010/api/v1"

def run_tests():
    print("=== Testing Consolidated Destination & Region Management ===")
    
    # 1. Login as Super Admin
    login_resp = requests.post(f"{BASE_URL}/auth/login", json={
        "email": "admin@roamyvibes.com",
        "password": "ChangeMe@12345"
    })
    assert login_resp.status_code == 200, f"Login failed: {login_resp.text}"
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    print("[PASS] 1. Super Admin authentication successful")

    # 2. Check existing destinations list
    dests_resp = requests.get(f"{BASE_URL}/destinations?all=true")
    assert dests_resp.status_code == 200
    all_dests = dests_resp.json()
    reg_zones = [d for d in all_dests if d["type"] in ("region", "zone")]
    print(f"[PASS] 2. Found {len(all_dests)} destinations, including {len(reg_zones)} regions/zones")

    # 3. Create a new REGION through Destinations API
    new_reg_payload = {
        "name": "Central Plains Test Region",
        "slug": "central-plains-test",
        "type": "region",
        "parent_id": 1, # India
        "description": "Testing centralized region creation under India",
        "image_url": "https://images.unsplash.com/photo-1524492412937-b28074a5d7da",
        "sort_order": 99,
        "is_active": True,
        "is_coming_soon": False
    }
    create_resp = requests.post(f"{BASE_URL}/destinations", json=new_reg_payload, headers=headers)
    assert create_resp.status_code == 201, f"Create destination region failed: {create_resp.text}"
    created_dest = create_resp.json()
    dest_id = created_dest["id"]
    print(f"[PASS] 3. Created region via Destination Management: ID={dest_id}, name='{created_dest['name']}'")

    # Verify matching record in regions table was synced
    regions_resp = requests.get(f"{BASE_URL}/regions")
    assert regions_resp.status_code == 200
    synced_region = next((r for r in regions_resp.json() if r["slug"] == "central-plains-test"), None)
    assert synced_region is not None, "Region was not auto-synced into regions table!"
    print(f"[PASS] 4. Auto-synced matching Region record: ID={synced_region['id']}, slug='{synced_region['slug']}'")

    # 5. Edit the REGION through Destinations API
    update_payload = {
        "name": "Central Plains Updated",
        "slug": "central-plains-updated",
        "type": "region",
        "parent_id": 2, # Changed parent to International
        "description": "Updated region description",
        "image_url": "https://images.unsplash.com/photo-1503256201825-6c5d30c5c8c3",
        "sort_order": 98,
        "is_active": True,
        "is_coming_soon": False
    }
    update_resp = requests.put(f"{BASE_URL}/destinations/{dest_id}", json=update_payload, headers=headers)
    assert update_resp.status_code == 200, f"Update failed: {update_resp.text}"
    updated_dest = update_resp.json()
    assert updated_dest["name"] == "Central Plains Updated"
    assert updated_dest["parent_id"] == 2
    print("[PASS] 5. Updated region destination name, slug, and parent_id through Destination Management")

    # Verify region sync updated
    regions_resp2 = requests.get(f"{BASE_URL}/regions")
    synced_region_updated = next((r for r in regions_resp2.json() if r["slug"] == "central-plains-updated"), None)
    assert synced_region_updated is not None
    assert synced_region_updated["name"] == "Central Plains Updated"
    assert synced_region_updated["destination_id"] == 2
    print("[PASS] 6. Synced Region record reflects parent_id and name updates")

    # 7. Create a child city destination under this region
    child_payload = {
        "name": "Central City Test",
        "slug": "central-city-test",
        "type": "city",
        "parent_id": dest_id,
        "description": "Child city in test region",
        "sort_order": 1,
        "is_active": True
    }
    child_resp = requests.post(f"{BASE_URL}/destinations", json=child_payload, headers=headers)
    assert child_resp.status_code == 201
    child_id = child_resp.json()["id"]
    print(f"[PASS] 7. Added child destination under region: ID={child_id}")

    # 8. Test safe deletion protection (cannot delete region when child destinations exist)
    del_blocked_resp = requests.delete(f"{BASE_URL}/destinations/{dest_id}", headers=headers)
    assert del_blocked_resp.status_code == 400, f"Expected 400 blocked delete, got {del_blocked_resp.status_code}"
    print("[PASS] 8. Safe deletion prevented deleting region with active child destinations")

    # Clean up child
    del_child_resp = requests.delete(f"{BASE_URL}/destinations/{child_id}", headers=headers)
    assert del_child_resp.status_code == 204
    print("[PASS] 9. Cleaned up child destination")

    # 10. Delete the test region through Destinations API
    del_dest_resp = requests.delete(f"{BASE_URL}/destinations/{dest_id}", headers=headers)
    assert del_dest_resp.status_code == 204
    print("[PASS] 10. Successfully deleted test region via Destination Management")

    # Verify synced region also cleaned up
    regions_resp3 = requests.get(f"{BASE_URL}/regions")
    remaining_synced = next((r for r in regions_resp3.json() if r["slug"] == "central-plains-updated"), None)
    assert remaining_synced is None, "Synced region was not cleaned up!"
    print("[PASS] 11. Synced Region was cleanly deleted without leaving orphan records")

    # 12. Verify public frontend destination navigation hierarchy remains intact
    india_tree = requests.get(f"{BASE_URL}/destinations?parent=india").json()
    assert any(d["slug"] == "south-india" for d in india_tree), "South India zone missing from India tree!"
    assert any(d["slug"] == "north-india" for d in india_tree), "North India zone missing from India tree!"
    print("[PASS] 12. Public Destination Navigation: India -> South India / North India intact")

    south_india_tree = requests.get(f"{BASE_URL}/destinations?parent=south-india").json()
    assert len(south_india_tree) >= 4, f"Expected South India states, found {len(south_india_tree)}"
    print(f"[PASS] 13. Public Destination Navigation: South India -> {len(south_india_tree)} State cards intact")

    print("\n=== ALL 13 TEST CASES PASSED SUCCESSFULLY ===")

if __name__ == "__main__":
    run_tests()
