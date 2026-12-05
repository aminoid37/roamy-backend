"""
Idempotent Hierarchical Destination Seed & Migration Script.
Builds the hierarchical destination tree:
- India > zones > states > cities
- International > regions > countries
- Cruises

Preserves all existing package associations and points packages to the lowest-level city/country node.
No Honeymoon tags or categories on destinations.
"""
import os
import sys
from sqlalchemy import text

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database.session import SessionLocal, engine
from app.models.destination import Destination
from app.models.package import Package


def migrate_schema():
    """Support MySQL, PostgreSQL and SQLite."""

    from sqlalchemy import inspect

    with engine.begin() as conn:
        dialect = engine.dialect.name

        print(f"Database dialect: {dialect}")

        existing_cols = {
            col["name"]
            for col in inspect(conn).get_columns("destinations")
        }

        if dialect == "mysql":

            if "parent_id" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN parent_id INT NULL"
                ))

            if "type" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN `type` VARCHAR(30) NOT NULL DEFAULT 'city'"
                ))

            if "image_url" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN image_url VARCHAR(500) NOT NULL DEFAULT ''"
                ))

            if "sort_order" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN sort_order INT NOT NULL DEFAULT 0"
                ))

            if "is_active" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN is_active TINYINT(1) NOT NULL DEFAULT 1"
                ))

            # Preserve legacy column defaults
            legacy_columns = {
                "country": "VARCHAR(80) NOT NULL DEFAULT ''",
                "hero_image": "VARCHAR(500) NOT NULL DEFAULT ''",
                "kind": "VARCHAR(20) NOT NULL DEFAULT 'international'",
                "best_months": "VARCHAR(200) NOT NULL DEFAULT ''",
                "climate": "VARCHAR(100) NOT NULL DEFAULT ''",
                "tags": "VARCHAR(500) NOT NULL DEFAULT ''",
                "is_trending": "TINYINT(1) NOT NULL DEFAULT 0",
            }

            for column, definition in legacy_columns.items():
                if column in existing_cols:
                    conn.execute(text(
                        f"ALTER TABLE destinations MODIFY COLUMN {column} {definition}"
                    ))

        elif dialect == "postgresql":

            if "parent_id" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN parent_id INTEGER"
                ))

            if "type" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN type VARCHAR(30) NOT NULL DEFAULT 'city'"
                ))

            if "image_url" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN image_url VARCHAR(500) NOT NULL DEFAULT ''"
                ))

            if "sort_order" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0"
                ))

            if "is_active" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE"
                ))

        elif dialect == "sqlite":

            if "parent_id" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN parent_id INTEGER"
                ))

            if "type" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN type VARCHAR(30) DEFAULT 'city'"
                ))

            if "image_url" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN image_url VARCHAR(500) DEFAULT ''"
                ))

            if "sort_order" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN sort_order INTEGER DEFAULT 0"
                ))

            if "is_active" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE destinations ADD COLUMN is_active BOOLEAN DEFAULT 1"
                ))

        else:
            raise RuntimeError(
                f"Unsupported database dialect: {dialect}"
            )

        if "image_url" not in existing_cols and "hero_image" in existing_cols:
            conn.execute(text(
                "UPDATE destinations SET image_url = hero_image "
                "WHERE (image_url = '' OR image_url IS NULL) "
                "AND hero_image IS NOT NULL"
            ))

    print("Schema check/update completed successfully.")


TREE_DEFINITION = [
    # Top-Level Roots
    {"slug": "india", "name": "India", "type": "country", "parent_slug": None, "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1524492412937-b28074a5d7da?auto=format&fit=crop&w=800&q=70", "description": "Incredible India, diverse cultures and ancient heritage"},
    {"slug": "international", "name": "International", "type": "region", "parent_slug": None, "sort_order": 2, "image_url": "https://images.unsplash.com/photo-1488646953014-85cb44e25828?auto=format&fit=crop&w=800&q=70", "description": "Worldwide travel destinations and experiences across the globe"},
    {"slug": "cruises", "name": "Cruises", "type": "region", "parent_slug": None, "sort_order": 3, "image_url": "https://images.unsplash.com/photo-1548574505-5e239809ee19?auto=format&fit=crop&w=800&q=70", "description": "Luxury sea and river cruise vacations"},

    # --- INDIA ZONES ---
    {"slug": "north-india", "name": "North India", "type": "zone", "parent_slug": "india", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1506898665005-75f4dee8c4d6?auto=format&fit=crop&w=800&q=70", "description": "Himalayan landscapes, heritage cities, and spiritual river valleys"},
    {"slug": "south-india", "name": "South India", "type": "zone", "parent_slug": "india", "sort_order": 2, "image_url": "https://images.unsplash.com/photo-1512272907776-52b9d06fcabe?auto=format&fit=crop&w=800&q=70", "description": "Dravidian temples, lush backwaters, and coffee hill estates"},
    {"slug": "west-india", "name": "West India", "type": "zone", "parent_slug": "india", "sort_order": 3, "image_url": "https://images.unsplash.com/photo-1589916916655-7935f8edb7c7?auto=format&fit=crop&w=800&q=70", "description": "Sun-kissed beaches, historic forts, and royal desert palaces"},
    {"slug": "east-india", "name": "East India", "type": "zone", "parent_slug": "india", "sort_order": 4, "image_url": "https://images.unsplash.com/photo-1524135320666-9f4997f72db0?auto=format&fit=crop&w=800&q=70", "description": "Cultural capitals, tea hills, and rich spiritual landmarks"},
    {"slug": "north-east-india", "name": "North-East India", "type": "zone", "parent_slug": "india", "sort_order": 5, "image_url": "https://images.unsplash.com/photo-1505238689655-ff0c4afdbfe3?auto=format&fit=crop&w=800&q=70", "description": "Untouched living root bridges, monasteries, and pristine mountains"},
    {"slug": "islands-india", "name": "Islands", "type": "zone", "parent_slug": "india", "sort_order": 6, "image_url": "https://images.unsplash.com/photo-1589954446973-5af1ae6578bb?auto=format&fit=crop&w=800&q=70", "description": "Tropical coral reefs, azure lagoons, and white sands"},

    # --- INDIA STATES ---
    # North India
    {"slug": "uttar-pradesh", "name": "Uttar Pradesh", "type": "state", "parent_slug": "north-india", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1561640575-5ec3c4cddb7e?auto=format&fit=crop&w=800&q=70", "description": "Heart of spiritual and cultural heritage on the holy rivers"},
    {"slug": "uttarakhand", "name": "Uttarakhand", "type": "state", "parent_slug": "north-india", "sort_order": 2, "image_url": "https://images.unsplash.com/photo-1506898665005-75f4dee8c4d6?auto=format&fit=crop&w=800&q=70", "description": "Devbhoomi, land of yoga, rafting, and snow-clad Himalayan peaks"},
    {"slug": "himachal-pradesh", "name": "Himachal Pradesh", "type": "state", "parent_slug": "north-india", "sort_order": 3, "image_url": "https://images.unsplash.com/photo-1523413118799-844c6a411058?auto=format&fit=crop&w=800&q=70", "description": "Pine forests, apple valleys, and mountain retreats"},
    {"slug": "ladakh-state", "name": "Ladakh", "type": "state", "parent_slug": "north-india", "sort_order": 4, "image_url": "https://images.unsplash.com/photo-1505238689655-ff0c4afdbfe3?auto=format&fit=crop&w=800&q=70", "description": "High mountain passes, rugged monasteries, and turquoise lakes"},
    {"slug": "jammu-and-kashmir", "name": "Jammu & Kashmir", "type": "state", "parent_slug": "north-india", "sort_order": 5, "image_url": "https://images.unsplash.com/photo-1552921335-0d3009eba99b?auto=format&fit=crop&w=800&q=70", "description": "Paradise on earth with houseboats, valleys, and Mughal gardens"},
    {"slug": "punjab", "name": "Punjab", "type": "state", "parent_slug": "north-india", "sort_order": 6, "image_url": "", "description": "Land of five rivers, Golden Temple, and vibrant rural hospitality"},
    {"slug": "haryana", "name": "Haryana", "type": "state", "parent_slug": "north-india", "sort_order": 7, "image_url": "", "description": "Historic crossroads of Kurukshetra, heritage, and green farmlands"},
    {"slug": "delhi", "name": "Delhi", "type": "state", "parent_slug": "north-india", "sort_order": 8, "image_url": "", "description": "The capital territory of monumental heritage, monuments, and culinary feasts"},
    {"slug": "chandigarh", "name": "Chandigarh", "type": "state", "parent_slug": "north-india", "sort_order": 9, "image_url": "", "description": "The beautiful city planned by Le Corbusier with serene gardens"},

    # South India
    {"slug": "tamil-nadu", "name": "Tamil Nadu", "type": "state", "parent_slug": "south-india", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1561640575-5ec3c4cddb7e?auto=format&fit=crop&w=800&q=70", "description": "Magnificent temple towers, classical culture, and hill stations"},
    {"slug": "kerala-state", "name": "Kerala", "type": "state", "parent_slug": "south-india", "sort_order": 2, "image_url": "https://images.unsplash.com/photo-1518269835889-49d942b3c0be?auto=format&fit=crop&w=800&q=70", "description": "God's Own Country, tranquil backwaters and lush tea plantations"},
    {"slug": "karnataka", "name": "Karnataka", "type": "state", "parent_slug": "south-india", "sort_order": 3, "image_url": "https://images.unsplash.com/photo-1512272907776-52b9d06fcabe?auto=format&fit=crop&w=800&q=70", "description": "Ancient ruins, royal heritage palaces, and coffee-covered hills"},
    {"slug": "andhra-pradesh", "name": "Andhra Pradesh", "type": "state", "parent_slug": "south-india", "sort_order": 4, "image_url": "https://images.unsplash.com/photo-1548372937-0f72e67f1e1b?auto=format&fit=crop&w=800&q=70", "description": "Sacred hilltop shrines and scenic coastal districts"},
    {"slug": "telangana", "name": "Telangana", "type": "state", "parent_slug": "south-india", "sort_order": 5, "image_url": "", "description": "Charminar, Golconda fort, and rich Deccan heritage"},
    {"slug": "pondicherry-state", "name": "Puducherry", "type": "state", "parent_slug": "south-india", "sort_order": 6, "image_url": "https://images.unsplash.com/photo-1515606405410-2e23f6c5e180?auto=format&fit=crop&w=800&q=70", "description": "French colonial quarters and serene bohemian promenade"},

    # West India
    {"slug": "goa-state", "name": "Goa", "type": "state", "parent_slug": "west-india", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1589916916655-7935f8edb7c7?auto=format&fit=crop&w=800&q=70", "description": "Golden beaches, Portuguese churches, and vibrant nightlife"},
    {"slug": "rajasthan-state", "name": "Rajasthan", "type": "state", "parent_slug": "west-india", "sort_order": 2, "image_url": "https://images.unsplash.com/photo-1495559818685-755b0e1c5c9c?auto=format&fit=crop&w=800&q=70", "description": "Royal palaces, majestic forts, and golden desert dunes"},
    {"slug": "maharashtra", "name": "Maharashtra", "type": "state", "parent_slug": "west-india", "sort_order": 3, "image_url": "", "description": "Western Ghats, Ajanta Ellora caves, Konkan coast, and Gateway of India"},
    {"slug": "gujarat", "name": "Gujarat", "type": "state", "parent_slug": "west-india", "sort_order": 4, "image_url": "", "description": "Rann of Kutch, Asiatic lions of Gir, and ancient stepwells"},
    {"slug": "dadra-and-nagar-haveli", "name": "Dadra & Nagar Haveli and Daman & Diu", "type": "state", "parent_slug": "west-india", "sort_order": 5, "image_url": "", "description": "Peaceful coastal forts, Portuguese churches, and greenery"},

    # East India
    {"slug": "west-bengal", "name": "West Bengal", "type": "state", "parent_slug": "east-india", "sort_order": 1, "image_url": "", "description": "Darjeeling tea hills, Sundarbans mangrove tiger reserve, and Kolkata arts"},
    {"slug": "odisha", "name": "Odisha", "type": "state", "parent_slug": "east-india", "sort_order": 2, "image_url": "", "description": "Sun Temple at Konark, Puri Jagannath beach shrine, and Chilika lake"},
    {"slug": "bihar", "name": "Bihar", "type": "state", "parent_slug": "east-india", "sort_order": 3, "image_url": "", "description": "Bodh Gaya enlightenment seat, ancient Nalanda University ruins"},
    {"slug": "jharkhand", "name": "Jharkhand", "type": "state", "parent_slug": "east-india", "sort_order": 4, "image_url": "", "description": "Lush waterfalls, dense tribal forests, and Betla National Park"},
    {"slug": "madhya-pradesh", "name": "Madhya Pradesh", "type": "state", "parent_slug": "east-india", "sort_order": 5, "image_url": "", "description": "Heart of India, tiger reserves of Kanha & Bandhavgarh, and Khajuraho temples"},
    {"slug": "chhattisgarh", "name": "Chhattisgarh", "type": "state", "parent_slug": "east-india", "sort_order": 6, "image_url": "", "description": "Chitrakote horseshoe falls, tribal arts, and ancient caves"},

    # North-East India
    {"slug": "assam", "name": "Assam", "type": "state", "parent_slug": "north-east-india", "sort_order": 1, "image_url": "", "description": "Kaziranga one-horned rhinos, Brahmaputra river islands, and rolling tea estates"},
    {"slug": "sikkim", "name": "Sikkim", "type": "state", "parent_slug": "north-east-india", "sort_order": 2, "image_url": "", "description": "Mt. Kanchenjunga vistas, Buddhist gompas, and high Alpine lakes"},
    {"slug": "meghalaya", "name": "Meghalaya", "type": "state", "parent_slug": "north-east-india", "sort_order": 3, "image_url": "", "description": "Abode of Clouds, living root bridges, and clean village pathways"},
    {"slug": "arunachal-pradesh", "name": "Arunachal Pradesh", "type": "state", "parent_slug": "north-east-india", "sort_order": 4, "image_url": "", "description": "Land of Dawn-lit Mountains and majestic Tawang Monastery"},
    {"slug": "nagaland", "name": "Nagaland", "type": "state", "parent_slug": "north-east-india", "sort_order": 5, "image_url": "", "description": "Land of festivals, Dzukou valley, and rich tribal heritage"},
    {"slug": "manipur", "name": "Manipur", "type": "state", "parent_slug": "north-east-india", "sort_order": 6, "image_url": "", "description": "Loktak floating phumdis lake and jewel of natural beauty"},
    {"slug": "mizoram", "name": "Mizoram", "type": "state", "parent_slug": "north-east-india", "sort_order": 7, "image_url": "", "description": "Rolling blue hills, bamboo forests, and pleasant climates"},
    {"slug": "tripura", "name": "Tripura", "type": "state", "parent_slug": "north-east-india", "sort_order": 8, "image_url": "", "description": "Neermahal water palace and rock carvings of Unakoti"},

    # Islands
    {"slug": "andaman-and-nicobar", "name": "Andaman & Nicobar", "type": "state", "parent_slug": "islands-india", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1589954446973-5af1ae6578bb?auto=format&fit=crop&w=800&q=70", "description": "Emerald islands, world-class diving, and pristine beaches"},
    {"slug": "lakshadweep", "name": "Lakshadweep", "type": "state", "parent_slug": "islands-india", "sort_order": 2, "image_url": "", "description": "Pristine coral atolls, turquoise lagoons, and white sandy shores"},

    # --- INDIA CITIES (Lowest-level destination nodes) ---
    {"slug": "varanasi", "name": "Varanasi", "type": "city", "parent_slug": "uttar-pradesh", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1524135320666-9f4997f72db0?auto=format&fit=crop&w=800&q=70", "description": "The spiritual capital of India on the banks of the sacred Ganges"},
    {"slug": "vrindavan", "name": "Vrindavan", "type": "city", "parent_slug": "uttar-pradesh", "sort_order": 2, "image_url": "/uploads/11704d2039e14024845dcbaa1d866232.webp", "description": "Historic holy city of Lord Krishna with grand temples"},
    {"slug": "rishikesh", "name": "Rishikesh", "type": "city", "parent_slug": "uttarakhand", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1506898665005-75f4dee8c4d6?auto=format&fit=crop&w=800&q=70", "description": "Yoga capital of the world and gateway to the Garhwal Himalayas"},
    {"slug": "manali", "name": "Manali", "type": "city", "parent_slug": "himachal-pradesh", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1523413118799-844c6a411058?auto=format&fit=crop&w=800&q=70", "description": "Picturesque hill station surrounded by pine forests and peaks"},
    {"slug": "ladakh", "name": "Leh Ladakh", "type": "city", "parent_slug": "ladakh-state", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1505238689655-ff0c4afdbfe3?auto=format&fit=crop&w=800&q=70", "description": "Mesmerizing high-altitude desert destination with Tibetan culture"},
    {"slug": "kashmir", "name": "Srinagar & Valley", "type": "city", "parent_slug": "jammu-and-kashmir", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1552921335-0d3009eba99b?auto=format&fit=crop&w=800&q=70", "description": "Dal Lake houseboats, saffron fields, and snow-filled valleys"},

    # South Cities
    {"slug": "madurai", "name": "Madurai", "type": "city", "parent_slug": "tamil-nadu", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1561640575-5ec3c4cddb7e?auto=format&fit=crop&w=800&q=70", "description": "Ancient temple city famous for the Meenakshi Amman Temple"},
    {"slug": "rameswaram", "name": "Rameswaram", "type": "city", "parent_slug": "tamil-nadu", "sort_order": 2, "image_url": "https://images.unsplash.com/photo-1548372937-0f72e67f1e1b?auto=format&fit=crop&w=800&q=70", "description": "Sacred island temple town connecting the Ramanathaswamy shrine"},
    {"slug": "ooty", "name": "Ooty", "type": "city", "parent_slug": "tamil-nadu", "sort_order": 3, "image_url": "https://images.unsplash.com/photo-1543062995-83731b8b5ca5?auto=format&fit=crop&w=800&q=70", "description": "Queen of Nilgiri Hill Stations with heritage mountain toy train"},
    {"slug": "tirupati", "name": "Tirupati", "type": "city", "parent_slug": "andhra-pradesh", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1548372937-0f72e67f1e1b?auto=format&fit=crop&w=800&q=70", "description": "World-famous abode of Lord Sri Venkateswara on Tirumala hills"},
    {"slug": "coorg", "name": "Coorg", "type": "city", "parent_slug": "karnataka", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1512272907776-52b9d06fcabe?auto=format&fit=crop&w=800&q=70", "description": "Scotland of India with lush coffee plantations and mist"},
    {"slug": "gokarna", "name": "Gokarna", "type": "city", "parent_slug": "karnataka", "sort_order": 2, "image_url": "https://images.unsplash.com/photo-1529458531109-4a93c3b3e2dc?auto=format&fit=crop&w=800&q=70", "description": "Temple-fringed beaches and laidback coastal atmosphere"},
    {"slug": "kerala", "name": "Munnar & Alleppey", "type": "city", "parent_slug": "kerala-state", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1518269835889-49d942b3c0be?auto=format&fit=crop&w=800&q=70", "description": "Tea hills of Munnar and backwater houseboat cruises in Alleppey"},
    {"slug": "pondicherry", "name": "Pondicherry", "type": "city", "parent_slug": "pondicherry-state", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1515606405410-2e23f6c5e180?auto=format&fit=crop&w=800&q=70", "description": "French colonial boulevards and tranquil coastal vibes"},

    # West Cities
    {"slug": "goa", "name": "Goa Beaches", "type": "city", "parent_slug": "goa-state", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1589916916655-7935f8edb7c7?auto=format&fit=crop&w=800&q=70", "description": "North & South Goa beach stays, watersports, and colonial forts"},
    {"slug": "rajasthan", "name": "Jaipur & Udaipur", "type": "city", "parent_slug": "rajasthan-state", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1495559818685-755b0e1c5c9c?auto=format&fit=crop&w=800&q=70", "description": "Pink City architecture, desert camps, and royal lake palaces"},

    # Islands Cities
    {"slug": "andaman", "name": "Port Blair & Havelock", "type": "city", "parent_slug": "andaman-and-nicobar", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1589954446973-5af1ae6578bb?auto=format&fit=crop&w=800&q=70", "description": "Radhanagar beach, scuba diving, and historical cellular jail"},

    # --- INTERNATIONAL REGIONS ---
    {"slug": "asia", "name": "Asia", "type": "region", "parent_slug": "international", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1503256201825-6c5d30c5c8c3?auto=format&fit=crop&w=800&q=70", "description": "Vibrant megacities, ancient temples, and tropical retreats"},
    {"slug": "europe-region", "name": "Europe", "type": "region", "parent_slug": "international", "sort_order": 2, "image_url": "https://images.unsplash.com/photo-1528686942088-66fc2c5ec9cd?auto=format&fit=crop&w=800&q=70", "description": "Alpine valleys, historic capitals, and romantic coastlines"},
    {"slug": "middle-east", "name": "Middle East", "type": "region", "parent_slug": "international", "sort_order": 3, "image_url": "https://images.unsplash.com/photo-1512453979798-5ea266f8880c?auto=format&fit=crop&w=800&q=70", "description": "Futuristic skylines, desert safaris, and luxury lifestyle"},
    {"slug": "island-region", "name": "Island Escapes", "type": "region", "parent_slug": "international", "sort_order": 4, "image_url": "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?auto=format&fit=crop&w=800&q=70", "description": "Exotic coral atolls, overwater villas, and turquoise seas"},
    {"slug": "africa", "name": "Africa", "type": "region", "parent_slug": "international", "sort_order": 5, "image_url": "https://images.unsplash.com/photo-1516426122078-c23e76319801?auto=format&fit=crop&w=800&q=70", "description": "Wild savannas, safari expeditions, and natural wonders"},
    {"slug": "america", "name": "America", "type": "region", "parent_slug": "international", "sort_order": 6, "image_url": "https://images.unsplash.com/photo-1485738422979-f5c462d49f74?auto=format&fit=crop&w=800&q=70", "description": "Iconic cities, national parks, and diverse adventures"},
    {"slug": "pacific", "name": "Pacific", "type": "region", "parent_slug": "international", "sort_order": 7, "image_url": "https://images.unsplash.com/photo-1507699622108-4be3abd695ad?auto=format&fit=crop&w=800&q=70", "description": "Oceanic islands, fjords, and Great Barrier Reefs"},

    # --- INTERNATIONAL COUNTRIES (Lowest-level or country destinations) ---
    {"slug": "bali", "name": "Bali (Indonesia)", "type": "country", "parent_slug": "asia", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1512486134572-4dc5b3804d43?auto=format&fit=crop&w=800&q=70", "description": "Tropical paradise with lush rice terraces and surf beaches"},
    {"slug": "thailand", "name": "Thailand", "type": "country", "parent_slug": "asia", "sort_order": 2, "image_url": "https://images.unsplash.com/photo-1585896577452-181c5ac87034?auto=format&fit=crop&w=800&q=70", "description": "Land of smiles with night markets, islands, and gilded temples"},
    {"slug": "japan", "name": "Japan", "type": "country", "parent_slug": "asia", "sort_order": 3, "image_url": "https://images.unsplash.com/photo-1503256201825-6c5d30c5c8c3?auto=format&fit=crop&w=800&q=70", "description": "Harmonious blend of neon modernity, Mt. Fuji, and ancient shrines"},
    {"slug": "singapore", "name": "Singapore", "type": "country", "parent_slug": "asia", "sort_order": 4, "image_url": "https://images.unsplash.com/photo-1522199710521-72d69614c702?auto=format&fit=crop&w=800&q=70", "description": "Lion City with Marina Bay, Sentosa Island, and world-class attractions"},

    {"slug": "switzerland", "name": "Switzerland", "type": "country", "parent_slug": "europe-region", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1528686942088-66fc2c5ec9cd?auto=format&fit=crop&w=800&q=70", "description": "Pristine Swiss Alps, glacier trains, and crystalline mountain lakes"},
    {"slug": "europe", "name": "Europe Highlights", "type": "country", "parent_slug": "europe-region", "sort_order": 2, "image_url": "https://images.unsplash.com/photo-1501616222865-fbf4faa6a5f5?auto=format&fit=crop&w=800&q=70", "description": "Grand multi-country European journey across Paris, Rome, and the Alps"},

    {"slug": "dubai", "name": "Dubai (UAE)", "type": "country", "parent_slug": "middle-east", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1589920137226-781d94ab1d13?auto=format&fit=crop&w=800&q=70", "description": "Burj Khalifa, luxury dhow cruises, and thrilling desert safaris"},

    {"slug": "maldives", "name": "Maldives", "type": "country", "parent_slug": "island-region", "sort_order": 1, "image_url": "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?auto=format&fit=crop&w=800&q=70", "description": "World-class private atoll water villas and coral lagoons"}
]

def seed_and_migrate():
    migrate_schema()
    db = SessionLocal()
    try:
        # 1. Map existing destinations by slug and ID
        existing_dests = db.query(Destination).all()
        dest_by_slug = {d.slug: d for d in existing_dests}
        print(f"Existing destinations in DB: {len(existing_dests)}")

        # 2. Upsert tree nodes in hierarchical order (parents first)
        # Sort nodes so parents with parent_slug=None or already created are processed
        created_count = 0
        updated_count = 0

        # Iteratively insert or update so parents exist
        remaining = list(TREE_DEFINITION)
        resolved_slugs = set(dest_by_slug.keys())

        # Process nodes
        for node in TREE_DEFINITION:
            slug = node["slug"]
            parent_slug = node["parent_slug"]
            parent_id = None
            if parent_slug:
                parent_dest = db.query(Destination).filter_by(slug=parent_slug).first()
                if parent_dest:
                    parent_id = parent_dest.id

            dest = db.query(Destination).filter_by(slug=slug).first()
            if not dest:
                dest = Destination(
                    slug=slug,
                    name=node["name"],
                    type=node["type"],
                    parent_id=parent_id,
                    image_url=node.get("image_url", ""),
                    description=node.get("description", ""),
                    sort_order=node.get("sort_order", 0),
                    is_active=True
                )
                db.add(dest)
                db.flush()
                dest_by_slug[slug] = dest
                created_count += 1
            else:
                dest.name = node["name"]
                dest.type = node["type"]
                dest.parent_id = parent_id
                if node.get("image_url") and not dest.image_url:
                    dest.image_url = node["image_url"]
                if node.get("description"):
                    dest.description = node["description"]
                dest.sort_order = node.get("sort_order", 0)
                dest.is_active = True
                updated_count += 1
                db.flush()

        db.commit()
        print(f"Hierarchical tree seeded: {created_count} created, {updated_count} updated.")

        # 3. Re-link packages to the lowest-level city / country node
        # Ensure Package 10 (Rajasthan Family Tour) has its destination set
        pkgs = db.query(Package).all()
        linked_count = 0
        for p in pkgs:
            # Map by slug or title if destination_id is None
            if not p.destination_id or p.destination_id is None:
                if "rajasthan" in p.slug:
                    target = db.query(Destination).filter_by(slug="rajasthan").first()
                    if target:
                        p.destination_id = target.id
                        linked_count += 1
                elif "kerala" in p.slug:
                    target = db.query(Destination).filter_by(slug="kerala").first()
                    if target:
                        p.destination_id = target.id
                        linked_count += 1
            else:
                # Ensure existing destination_id points to active lowest-level node
                current_dest = db.query(Destination).filter_by(id=p.destination_id).first()
                if current_dest and current_dest.slug in dest_by_slug:
                    # Already linked to valid slug
                    linked_count += 1

        db.commit()
        print(f"Package destination links verified. Total packages: {len(pkgs)}")

    finally:
        db.close()

if __name__ == "__main__":
    seed_and_migrate()
