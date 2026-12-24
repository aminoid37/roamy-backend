"""
OBSOLETE / DEPRECATED SCRIPT — DO NOT USE.

This legacy script contains outdated Unsplash URLs, references non-existent
Destination columns, and only defines 12 draft packages.

Use the idempotent Cloudinary-verified catalog seeder instead:
  - Fixture: backend/app/seeds/catalog_fixture.json
  - Seeder:  backend/app/seeds/catalog_seeder.py (runs automatically on startup when AUTO_SEED_CATALOG=true)
"""
import sys

raise SystemExit(
    "OBSOLETE: scripts/seed_packages.py is deprecated and disabled. "
    "Catalog seeding now runs idempotently from app/seeds/catalog_fixture.json via app/seeds/catalog_seeder.py."
)
from sqlalchemy.exc import IntegrityError

# Ensure the backend uses the correct settings (SQLite by default after .env edit)
from app.database.session import init_db, SessionLocal
from app.models import Package, Destination
from app.models.enums import PackageStatus

# Initialize DB (creates tables if missing)
init_db()

session = SessionLocal()

# Helper to get or create destination
def get_or_create_destination(name, country, slug, hero_image=''):
    dest = session.query(Destination).filter_by(slug=slug).first()
    if not dest:
        dest = Destination(name=name, country=country, slug=slug, hero_image=hero_image)
        session.add(dest)
        session.commit()
    return dest

# Destination data (minimal, images can be empty or placeholder URLs)
Destinations = [
    {"name": "Varanasi", "country": "India", "slug": "varanasi", "hero_image": "https://images.unsplash.com/photo-1524135320666-9f4997f72db0?auto=format&fit=crop&w=800&q=60"},
    {"name": "Rishikesh", "country": "India", "slug": "rishikesh", "hero_image": "https://images.unsplash.com/photo-1506898665005-75f4dee8c4d6?auto=format&fit=crop&w=800&q=60"},
    {"name": "Ladakh", "country": "India", "slug": "ladakh", "hero_image": "https://images.unsplash.com/photo-1505238689655-ff0c4afdbfe3?auto=format&fit=crop&w=800&q=60"},
    {"name": "Manali", "country": "India", "slug": "manali", "hero_image": "https://images.unsplash.com/photo-1523413118799-844c6a411058?auto=format&fit=crop&w=800&q=60"},
    {"name": "Goa", "country": "India", "slug": "goa", "hero_image": "https://images.unsplash.com/photo-1589916916655-7935f8edb7c7?auto=format&fit=crop&w=800&q=60"},
    {"name": "Bali", "country": "Indonesia", "slug": "bali", "hero_image": "https://images.unsplash.com/photo-1512486134572-4dc5b3804d43?auto=format&fit=crop&w=800&q=60"},
    {"name": "Maldives", "country": "Maldives", "slug": "maldives", "hero_image": "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?auto=format&fit=crop&w=800&q=60"},
    {"name": "Switzerland", "country": "Switzerland", "slug": "switzerland", "hero_image": "https://images.unsplash.com/photo-1528686942088-66fc2c5ec9cd?auto=format&fit=crop&w=800&q=60"},
    {"name": "Japan", "country": "Japan", "slug": "japan", "hero_image": "https://images.unsplash.com/photo-1503256201825-6c5d30c5c8c3?auto=format&fit=crop&w=800&q=60"},
    {"name": "Thailand", "country": "Thailand", "slug": "thailand", "hero_image": "https://images.unsplash.com/photo-1585896577452-181c5ac87034?auto=format&fit=crop&w=800&q=60"},
    {"name": "Dubai", "country": "UAE", "slug": "dubai", "hero_image": "https://images.unsplash.com/photo-1589920137226-781d94ab1d13?auto=format&fit=crop&w=800&q=60"},
    {"name": "Rajasthan", "country": "India", "slug": "rajasthan", "hero_image": "https://images.unsplash.com/photo-1495559818685-755b0e1c5c9c?auto=format&fit=crop&w=800&q=60"},
    {"name": "Rameswaram", "country": "India", "slug": "rameswaram", "hero_image": "https://images.unsplash.com/photo-1548372937-0f72e67f1e1b?auto=format&fit=crop&w=800&q=60"},
    {"name": "Madurai", "country": "India", "slug": "madurai", "hero_image": "https://images.unsplash.com/photo-1561640575-5ec3c4cddb7e?auto=format&fit=crop&w=800&q=60"},
    {"name": "Coorg", "country": "India", "slug": "coorg", "hero_image": "https://images.unsplash.com/photo-1512272907776-52b9d06fcabe?auto=format&fit=crop&w=800&q=60"},
    {"name": "Kashmir", "country": "India", "slug": "kashmir", "hero_image": "https://images.unsplash.com/photo-1552921335-0d3009eba99b?auto=format&fit=crop&w=800&q=60"},
    {"name": "Pondicherry", "country": "India", "slug": "pondicherry", "hero_image": "https://images.unsplash.com/photo-1515606405410-2e23f6c5e180?auto=format&fit=crop&w=800&q=60"},
    {"name": "Gokarna", "country": "India", "slug": "gokarna", "hero_image": "https://images.unsplash.com/photo-1529458531109-4a93c3b3e2dc?auto=format&fit=crop&w=800&q=60"},
    {"name": "Andaman", "country": "India", "slug": "andaman", "hero_image": "https://images.unsplash.com/photo-1589954446973-5af1ae6578bb?auto=format&fit=crop&w=800&q=60"},
    {"name": "Singapore", "country": "Singapore", "slug": "singapore", "hero_image": "https://images.unsplash.com/photo-1522199710521-72d69614c702?auto=format&fit=crop&w=800&q=60"},
    {"name": "Ooty", "country": "India", "slug": "ooty", "hero_image": "https://images.unsplash.com/photo-1543062995-83731b8b5ca5?auto=format&fit=crop&w=800&q=60"},
    {"name": "Europe", "country": "Various", "slug": "europe", "hero_image": "https://images.unsplash.com/photo-1501616222865-fbf4faa6a5f5?auto=format&fit=crop&w=800&q=60"},
]

# Create destinations
for d in Destinations:
    get_or_create_destination(**d)

# Helper to fetch destination by slug
def get_dest(slug):
    return session.query(Destination).filter_by(slug=slug).first()

# Package data
Packages = [
    # Spiritual
    {"title": "Kashi Spiritual Journey", "slug": "kashi-spiritual-journey", "category": "spiritual", "destination": "varanasi", "duration_days": 5, "duration_nights": 4, "price_inr": 8999, "summary": "Explore the holy city of Varanasi.", "cover_image": "https://images.unsplash.com/photo-1495277069062-9c6dcf488336?auto=format&fit=crop&w=800&q=60"},
    {"title": "Rishikesh Divine Escape", "slug": "rishikesh-divine-escape", "category": "spiritual", "destination": "rishikesh", "duration_days": 4, "duration_nights": 3, "price_inr": 11999, "summary": "Yoga and meditation by the Ganges.", "cover_image": "https://images.unsplash.com/photo-1554277203-9ff8495e2260?auto=format&fit=crop&w=800&q=60"},
    # Domestic
    {"title": "Ladakh Adventure", "slug": "ladakh-adventure", "category": "domestic", "destination": "ladakh", "duration_days": 7, "duration_nights": 6, "price_inr": 24999, "summary": "High‑altitude trekking in the Himalayas.", "cover_image": "https://images.unsplash.com/photo-1509343256512-d2a7d7fec134?auto=format&fit=crop&w=800&q=60"},
    {"title": "Manali Mountain Escape", "slug": "manali-mountain-escape", "category": "domestic", "destination": "manali", "duration_days": 5, "duration_nights": 4, "price_inr": 12999, "summary": "Snow‑capped peaks and adventure sports.", "cover_image": "https://images.unsplash.com/photo-1520852181905-4efc5bd2e0d1?auto=format&fit=crop&w=800&q=60"},
    # Friends
    {"title": "Goa Friends Special", "slug": "goa-friends-special", "category": "friends", "destination": "goa", "duration_days": 4, "duration_nights": 3, "price_inr": 9999, "summary": "Beach parties and nightlife.", "cover_image": "https://images.unsplash.com/photo-1509021436665-8f07dbf5bf1d?auto=format&fit=crop&w=800&q=60"},
    {"title": "Bali Squad Adventure", "slug": "bali-squad-adventure", "category": "friends", "destination": "bali", "duration_days": 6, "duration_nights": 5, "price_inr": 39999, "summary": "Surf, temples and nightlife.", "cover_image": "https://images.unsplash.com/photo-1528656816064-711f22b0d1ed?auto=format&fit=crop&w=800&q=60"},
    # Couple & Honeymoon
    {"title": "Maldives Romance", "slug": "maldives-romance", "category": "couple", "destination": "maldives", "duration_days": 5, "duration_nights": 4, "price_inr": 48999, "summary": "Overwater bungalows and sunsets.", "cover_image": "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?auto=format&fit=crop&w=800&q=60"},
    {"title": "Kerala Honeymoon Escape", "slug": "kerala-honeymoon-escape", "category": "couple", "destination": "kerala", "duration_days": 5, "duration_nights": 4, "price_inr": 19999, "summary": "Backwaters, spice plantations.", "cover_image": "https://images.unsplash.com/photo-1518269835889-49d942b3c0be?auto=format&fit=crop&w=800&q=60"},
    # Family
    {"title": "Kerala Family Holiday", "slug": "kerala-family-holiday", "category": "family", "destination": "kerala", "duration_days": 6, "duration_nights": 5, "price_inr": 16999, "summary": "Family‑friendly resorts and culture.", "cover_image": "https://images.unsplash.com/photo-1522695281389-a1c0a8b2d1f5?auto=format&fit=crop&w=800&q=60"},
    {"title": "Rajasthan Family Tour", "slug": "rajasthan-family-tour", "category": "family", "destination": "rajasthan", "duration_days": 7, "duration_nights": 6, "price_inr": 14999, "summary": "Palaces, forts and desert safaris.", "cover_image": "https://images.unsplash.com/photo-15084411980dff4a2f0c8c4e3?auto=format&fit=crop&w=800&q=60"},
    # International
    {"title": "Dubai Explorer", "slug": "dubai-explorer", "category": "international", "destination": "dubai", "duration_days": 5, "duration_nights": 4, "price_inr": 34999, "summary": "Modern marvels and desert adventure.", "cover_image": "https://images.unsplash.com/photo-1519817650390-64a93db511d6?auto=format&fit=crop&w=800&q=60"},
    {"title": "Swiss Alpine Escape", "slug": "swiss-alpine-escape", "category": "international", "destination": "switzerland", "duration_days": 8, "duration_nights": 7, "price_inr": 88999, "summary": "Alpine scenery and luxury chalets.", "cover_image": "https://images.unsplash.com/photo-1504849877765-af2502b6a248?auto=format&fit=crop&w=800&q=60"},
]

for pkg in Packages:
    if session.query(Package).filter_by(slug=pkg["slug"]).first():
        continue  # skip existing
    dest = get_dest(pkg["destination"]) if "destination" in pkg else None
    package = Package(
        title=pkg["title"],
        slug=pkg["slug"],
        category=pkg["category"],
        destination_id=dest.id if dest else None,
        duration_days=pkg.get("duration_days", 5),
        duration_nights=pkg.get("duration_nights", 4),
        base_price=int(pkg["price_inr"] * 100),  # convert to paise
        cover_image=pkg.get("cover_image", ""),
        summary=pkg.get("summary", ""),
        status=PackageStatus.PUBLISHED,
    )
    session.add(package)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()

print("Seeding complete. Packages count:", session.query(Package).count())
