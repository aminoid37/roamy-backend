import os, sys
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.database.session import SessionLocal, init_db
from app.models import Package, Destination
from app.models.enums import PackageStatus

init_db()
session = SessionLocal()

def get_or_create_destination(name, country, slug, hero_image=''):
    dest = session.query(Destination).filter_by(slug=slug).first()
    if not dest:
        dest = Destination(name=name, country=country, slug=slug, hero_image=hero_image)
        session.add(dest)
        session.commit()
    return dest

# Destination data (add missing ones)
Destinations = [
    {"name": "Vrindavan", "country": "India", "slug": "vrindavan", "hero_image": "/images/vrindavan_temple.jpg"},
    {"name": "Varanasi", "country": "India", "slug": "varanasi", "hero_image": "https://images.unsplash.com/photo-1524135320666-9f4997f72db0?auto=format&fit=crop&w=800&q=60"},
    {"name": "Tirupati", "country": "India", "slug": "tirupati", "hero_image": "https://images.unsplash.com/photo-1554277203-9ff8495e2260?auto=format&fit=crop&w=800&q=60"},
    {"name": "Rameswaram", "country": "India", "slug": "rameswaram", "hero_image": "https://images.unsplash.com/photo-1548372937-0f72e67f1e1b?auto=format&fit=crop&w=800&q=60"},
    {"name": "Madurai", "country": "India", "slug": "madurai", "hero_image": "https://images.unsplash.com/photo-1561640575-5ec3c4cddb7e?auto=format&fit=crop&w=800&q=60"},
    {"name": "Rishikesh", "country": "India", "slug": "rishikesh", "hero_image": "https://images.unsplash.com/photo-1506898665005-75f4dee8c4d6?auto=format&fit=crop&w=800&q=60"},
]
for d in Destinations:
    get_or_create_destination(**d)

def get_destination(slug):
    return session.query(Destination).filter_by(slug=slug).first()

# Spiritual packages data
SpiritualPackages = [
    {"title": "Vrindavan Spiritual Journey", "slug": "vrindavan-spiritual-journey", "destination": "vrindavan", "duration_days": 3, "duration_nights": 2, "price_inr": 7999, "summary": "Experience the sacred town of Krishna.", "cover_image": "/images/vrindavan_temple.jpg"},
    {"title": "Varanasi Divine Experience", "slug": "varanasi-divine-experience", "destination": "varanasi", "duration_days": 3, "duration_nights": 2, "price_inr": 8999, "summary": "Ghats, temples and spiritual rituals.", "cover_image": "https://images.unsplash.com/photo-1524135320666-9f4997f72db0?auto=format&fit=crop&w=800&q=60"},
    {"title": "Tirupati Temple Tour", "slug": "tirupati-temple-tour", "destination": "tirupati", "duration_days": 2, "duration_nights": 1, "price_inr": 11999, "summary": "Visit the sacred Venkateswara shrine.", "cover_image": "https://images.unsplash.com/photo-1554277203-9ff8495e2260?auto=format&fit=crop&w=800&q=60"},
    {"title": "Rameswaram Spiritual Tour", "slug": "rameswaram-spiritual-tour", "destination": "rameswaram", "duration_days": 3, "duration_nights": 2, "price_inr": 7999, "summary": "Pilgrimage to the bridge of Lord Rama.", "cover_image": "https://images.unsplash.com/photo-1548372937-0f72e67f1e1b?auto=format&fit=crop&w=800&q=60"},
    {"title": "Madurai Temple Heritage Tour", "slug": "madurai-temple-heritage-tour", "destination": "madurai", "duration_days": 2, "duration_nights": 1, "price_inr": 8499, "summary": "Explore the Meenakshi Amman Temple.", "cover_image": "https://images.unsplash.com/photo-1561640575-5ec3c4cddb7e?auto=format&fit=crop&w=800&q=60"},
    {"title": "Rishikesh Spiritual Retreat", "slug": "rishikesh-spiritual-retreat", "destination": "rishikesh", "duration_days": 4, "duration_nights": 3, "price_inr": 11999, "summary": "Yoga, meditation and Ganga vistas.", "cover_image": "https://images.unsplash.com/photo-1506898665005-75f4dee8c4d6?auto=format&fit=crop&w=800&q=60"},
]

for pkg in SpiritualPackages:
    existing = session.query(Package).filter_by(slug=pkg["slug"]).first()
    dest = get_destination(pkg["destination"]) if "destination" in pkg else None
    if existing:
        # update missing fields (image, price, duration, summary)
        existing.title = pkg["title"]
        existing.destination_id = dest.id if dest else None
        existing.duration_days = pkg["duration_days"]
        existing.duration_nights = pkg["duration_nights"]
        existing.base_price = int(pkg["price_inr"] * 100)
        existing.cover_image = pkg["cover_image"]
        existing.summary = pkg["summary"]
        existing.category = "spiritual"
        existing.status = PackageStatus.PUBLISHED
    else:
        new_pkg = Package(
            title=pkg["title"],
            slug=pkg["slug"],
            category="spiritual",
            destination_id=dest.id if dest else None,
            duration_days=pkg["duration_days"],
            duration_nights=pkg["duration_nights"],
            base_price=int(pkg["price_inr"] * 100),
            cover_image=pkg["cover_image"],
            summary=pkg["summary"],
            status=PackageStatus.PUBLISHED,
        )
        session.add(new_pkg)
    session.commit()

print("Spiritual packages upsert complete. Count:", session.query(Package).filter_by(category='spiritual').count())
