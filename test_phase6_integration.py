import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_phase6():
    print("=== 1. MAIN DESTINATIONS ===")
    res = client.get("/api/v1/destinations")
    assert res.status_code == 200, f"Expected 200 got {res.status_code}"
    dests = res.json()
    print(f"Total roots: {len(dests)}")
    for d in dests:
        print(f"  - {d['name']} (slug: {d['slug']}, pkgs: {d['package_count']}, min_price: {d['min_price']})")
    assert any(d['slug'] == 'india' for d in dests), "India root missing"
    assert any(d['slug'] == 'international' for d in dests), "International root missing"
    assert any(d['slug'] == 'cruises' for d in dests), "Cruises root missing"

    print("\n=== 2. INDIA REGIONS ===")
    res = client.get("/api/v1/regions?destination_slug=india")
    assert res.status_code == 200
    india_regs = res.json()
    print(f"Total India regions: {len(india_regs)}")
    for r in india_regs:
        print(f"  - {r['name']} (slug: {r['slug']}, pkgs: {r['package_count']}, min_price: {r['min_price']})")
    assert any(r['slug'] == 'north-india' for r in india_regs), "North India missing"
    assert any(r['slug'] == 'south-india' for r in india_regs), "South India missing"
    assert any(r['slug'] == 'west-india' for r in india_regs), "West India missing"
    assert any(r['slug'] == 'east-india' for r in india_regs), "East India missing"

    print("\n=== 3. INTERNATIONAL REGIONS ===")
    res = client.get("/api/v1/regions?destination_slug=international")
    assert res.status_code == 200
    intl_regs = res.json()
    print(f"Total International regions: {len(intl_regs)}")
    for r in intl_regs:
        print(f"  - {r['name']} (slug: {r['slug']}, pkgs: {r['package_count']})")
    assert any(r['slug'] == 'asia' for r in intl_regs), "Asia missing"
    assert any(r['slug'] == 'europe-region' for r in intl_regs), "Europe missing"

    print("\n=== 4. REGION PACKAGES (North India) ===")
    res = client.get("/api/v1/packages?region=north-india")
    assert res.status_code == 200
    north_pkgs = res.json()
    print(f"North India packages total: {north_pkgs['total']}")
    for p in north_pkgs['items']:
        cat_name = p.get('package_category', {}).get('name') if p.get('package_category') else p.get('category')
        print(f"  - {p['title']} | Days: {p['duration_days']} | Rs: {p['base_price']/100:.0f} | Cat: {cat_name}")
    assert north_pkgs['total'] >= 7, "Expected at least 7 North India packages"

    print("\n=== 5. POPULAR PACKAGES CATEGORIES ===")
    res = client.get("/api/v1/package-categories")
    assert res.status_code == 200
    cats = res.json()
    print(f"Total categories: {len(cats)}")
    for c in cats:
        print(f"  - {c['name']} (slug: {c['slug']})")

    print("\n=== 6. POPULAR PACKAGES BY CATEGORY (Spiritual) ===")
    res = client.get("/api/v1/packages?category=spiritual")
    assert res.status_code == 200
    spirit_pkgs = res.json()
    print(f"Spiritual packages total: {spirit_pkgs['total']}")
    assert spirit_pkgs['total'] >= 8, "Expected 8 spiritual packages"

    print("\n=== 7. ALL PACKAGES ===")
    res = client.get("/api/v1/packages")
    assert res.status_code == 200
    all_pkgs = res.json()
    print(f"All packages total: {all_pkgs['total']}")
    assert all_pkgs['total'] == 18, f"Expected 18 packages got {all_pkgs['total']}"

    print("\n=== 8. ENQUIRY / BOOKING FLOW PRESERVATION ===")
    payload = {
        "name": "Priya Sharma",
        "mobile": "9876543210",
        "email": "priya.sharma@example.com",
        "destination": "Kashi Spiritual Journey",
        "message": "Interested in the 5-day spiritual tour for family.",
        "source": "DESTINATION_PAGE"
    }
    res = client.post("/api/v1/leads", json=payload)
    print(f"Lead / enquiry submit status: {res.status_code}")
    assert res.status_code in [200, 201], f"Enquiry failed: {res.text}"

    print("\n>>> ALL PHASE 6 INTEGRATION CHECKS PASSED SUCCESSFULLY! <<<")

if __name__ == "__main__":
    test_phase6()
