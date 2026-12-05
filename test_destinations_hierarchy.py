import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_hierarchy():
    print("=== 1. ROOT DESTINATIONS ===")
    r = client.get("/api/v1/destinations").json()
    print("Roots:", [d["name"] for d in r])
    assert len(r) == 3

    print("\n=== 2. INDIA CHILDREN (ZONES) ===")
    india = client.get("/api/v1/destinations/india").json()
    zones = india.get("children", [])
    print("Zones:", [z["name"] for z in zones])
    assert len(zones) >= 6

    print("\n=== 3. SOUTH INDIA CHILDREN (STATES) ===")
    si = client.get("/api/v1/destinations/south-india").json()
    si_states = si.get("children", [])
    print(f"South India has {len(si_states)} states:")
    for s in si_states:
        has_img = bool(s.get("image_url"))
        print(f"  - {s['name']} (slug: {s['slug']}, type: {s['type']}, pkgs: {s['package_count']}, img: {has_img})")
    assert len(si_states) == 6
    assert any(s["name"] == "Tamil Nadu" for s in si_states)
    assert any(s["name"] == "Kerala" for s in si_states)
    assert any(s["name"] == "Karnataka" for s in si_states)

    print("\n=== 4. NORTH INDIA CHILDREN (STATES) ===")
    ni = client.get("/api/v1/destinations/north-india").json()
    ni_states = ni.get("children", [])
    print(f"North India has {len(ni_states)} states:")
    for s in ni_states:
        has_img = bool(s.get("image_url"))
        print(f"  - {s['name']} (slug: {s['slug']}, type: {s['type']}, pkgs: {s['package_count']}, img: {has_img})")
    assert len(ni_states) == 9
    assert any(s["name"] == "Himachal Pradesh" for s in ni_states)
    assert any(s["name"] == "Uttarakhand" for s in ni_states)
    assert any(s["name"] == "Uttar Pradesh" for s in ni_states)
    assert any(s["name"] == "Ladakh" for s in ni_states)

    print("\n=== 5. TAMIL NADU CHILDREN (CITIES) ===")
    tn = client.get("/api/v1/destinations/tamil-nadu").json()
    tn_cities = tn.get("children", [])
    print(f"Tamil Nadu has {len(tn_cities)} cities/destinations:")
    for c in tn_cities:
        print(f"  - {c['name']} (type: {c['type']})")
    assert len(tn_cities) >= 3

    print("\n=== 6. CRUISES STATUS ===")
    cr = client.get("/api/v1/destinations/cruises").json()
    print("Cruises:", cr["name"], "pkgs:", cr["package_count"], "is_coming_soon:", cr["is_coming_soon"])
    assert cr["package_count"] == 0

    print("\n=== 7. INTERNATIONAL CHILDREN ===")
    intl = client.get("/api/v1/destinations/international").json()
    intl_kids = intl.get("children", [])
    print("International regions:", [k["name"] for k in intl_kids])
    assert len(intl_kids) >= 6

    print("\n>>> ALL HIERARCHICAL DESTINATION TESTS PASSED 100%! <<<")

if __name__ == "__main__":
    test_hierarchy()
