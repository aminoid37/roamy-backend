import sys
sys.path.insert(0, 'C:/Users/User/OneDrive/Desktop/roamy-vibes/roamy-vibes/backend')
from sqlalchemy import create_engine, text
from app.config.settings import get_settings

engine = create_engine(get_settings().database_url)

def run_migration():
    with engine.begin() as conn:
        print("Starting safe migration for Phase 2...")

        # 1. Inspect destinations columns
        dest_cols = {r[0] for r in conn.execute(text("DESCRIBE destinations")).fetchall()}
        
        # Add is_coming_soon if not present
        if "is_coming_soon" not in dest_cols:
            print("Adding 'is_coming_soon' to destinations...")
            conn.execute(text("ALTER TABLE destinations ADD COLUMN is_coming_soon TINYINT(1) NOT NULL DEFAULT 0, ADD INDEX ix_destinations_is_coming_soon (is_coming_soon)"))
        
        if "status" not in dest_cols:
            print("Adding 'status' to destinations...")
            conn.execute(text("ALTER TABLE destinations ADD COLUMN `status` VARCHAR(20) NOT NULL DEFAULT 'ACTIVE', ADD INDEX ix_destinations_status (`status`)"))
            conn.execute(text("UPDATE destinations SET `status` = IF(is_active = 1, 'ACTIVE', 'INACTIVE')"))

        # 2. Create package_categories table with exact collation utf8mb4_0900_ai_ci
        print("Creating 'package_categories' table if not exists...")
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS package_categories (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                slug VARCHAR(120) NOT NULL UNIQUE,
                description TEXT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
                display_order INT NOT NULL DEFAULT 0,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX ix_package_categories_slug (slug),
                INDEX ix_package_categories_status (status),
                INDEX ix_package_categories_display_order (display_order)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
        """))
        # Ensure collation matches if table was created in earlier attempt
        conn.execute(text("ALTER TABLE package_categories CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;"))

        # 3. Create regions table if not exists
        print("Creating 'regions' table if not exists...")
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS regions (
                id INT AUTO_INCREMENT PRIMARY KEY,
                destination_id INT NOT NULL,
                name VARCHAR(120) NOT NULL,
                slug VARCHAR(160) NOT NULL UNIQUE,
                description TEXT NULL,
                cover_image VARCHAR(500) NOT NULL DEFAULT '',
                status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
                display_order INT NOT NULL DEFAULT 0,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                FOREIGN KEY (destination_id) REFERENCES destinations (id) ON DELETE CASCADE,
                INDEX ix_regions_destination_id (destination_id),
                INDEX ix_regions_slug (slug),
                INDEX ix_regions_status (status),
                INDEX ix_regions_display_order (display_order)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
        """))
        conn.execute(text("ALTER TABLE regions CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;"))

        # 4. Inspect packages table and add region_id, category_id if not present
        pkg_cols = {r[0] for r in conn.execute(text("DESCRIBE packages")).fetchall()}

        if "region_id" not in pkg_cols:
            print("Adding 'region_id' to packages...")
            conn.execute(text("""
                ALTER TABLE packages 
                ADD COLUMN region_id INT NULL,
                ADD CONSTRAINT fk_packages_region FOREIGN KEY (region_id) REFERENCES regions (id) ON DELETE SET NULL,
                ADD INDEX ix_packages_region_id (region_id)
            """))

        if "category_id" not in pkg_cols:
            print("Adding 'category_id' to packages...")
            conn.execute(text("""
                ALTER TABLE packages 
                ADD COLUMN category_id INT NULL,
                ADD CONSTRAINT fk_packages_category FOREIGN KEY (category_id) REFERENCES package_categories (id) ON DELETE SET NULL,
                ADD INDEX ix_packages_category_id (category_id)
            """))

        # 5. Seed initial Package Categories idempotently
        initial_categories = [
            {"name": "Spiritual", "slug": "spiritual", "description": "Sacred pilgrimages, holy ghats, temple architectures, and divine retreats across India.", "display_order": 1},
            {"name": "Domestic Adventure", "slug": "domestic", "description": "High mountain treks, thrilling valleys, river rafting, and expedition tours across India.", "display_order": 2},
            {"name": "Friends Holiday", "slug": "friends", "description": "Beach getaways, clubbing, group adventures, and scenic road trips with friends.", "display_order": 3},
            {"name": "Couple & Honeymoon", "slug": "couple", "description": "Romantic island resorts, private beach villas, misty tea hill retreats, and candlelit escapes.", "display_order": 4},
            {"name": "Family Holiday", "slug": "family", "description": "Heritage royal palaces, serene backwaters, cultural tours, and all-inclusive family journeys.", "display_order": 5},
            {"name": "International", "slug": "international", "description": "Globetrotting wonders across Asia, Europe, Middle East, and beyond.", "display_order": 6},
        ]

        print("Seeding initial package categories...")
        for cat in initial_categories:
            existing = conn.execute(text("SELECT id FROM package_categories WHERE slug = :slug"), {"slug": cat["slug"]}).fetchone()
            if not existing:
                conn.execute(text("""
                    INSERT INTO package_categories (name, slug, description, status, display_order)
                    VALUES (:name, :slug, :description, 'ACTIVE', :display_order)
                """), cat)
            else:
                conn.execute(text("""
                    UPDATE package_categories 
                    SET name = :name, description = :description, display_order = :display_order
                    WHERE slug = :slug
                """), cat)

        # 6. Map existing packages.category (string) to package_categories.id (category_id)
        print("Backfilling packages.category_id based on category slug...")
        cats = conn.execute(text("SELECT id, slug FROM package_categories")).fetchall()
        for cat_id, cat_slug in cats:
            conn.execute(text("UPDATE packages SET category_id = :cat_id WHERE category = :cat_slug AND (category_id IS NULL OR category_id = 0)"), {
                "cat_id": cat_id,
                "cat_slug": cat_slug
            })

        # 7. Seed initial Regions from existing zone/region nodes under India / International
        print("Syncing initial regions into 'regions' table...")
        child_regions = conn.execute(text("""
            SELECT id, parent_id, name, slug, description, image_url, sort_order, is_active
            FROM destinations
            WHERE parent_id IN (SELECT id FROM destinations WHERE parent_id IS NULL)
        """)).fetchall()

        for reg in child_regions:
            existing_reg = conn.execute(text("SELECT id FROM regions WHERE slug = :slug"), {"slug": reg[3]}).fetchone()
            reg_status = 'ACTIVE' if reg[7] == 1 else 'INACTIVE'
            if not existing_reg:
                conn.execute(text("""
                    INSERT INTO regions (destination_id, name, slug, description, cover_image, status, display_order)
                    VALUES (:destination_id, :name, :slug, :description, :cover_image, :status, :display_order)
                """), {
                    "destination_id": reg[1],
                    "name": reg[2],
                    "slug": reg[3],
                    "description": reg[4] or "",
                    "cover_image": reg[5] or "",
                    "status": reg_status,
                    "display_order": reg[6]
                })

        # 8. Backfill region_id on packages by resolving the package destination's parent region
        print("Backfilling region_id on packages...")
        # Load regions map slug -> id
        reg_map = {r[1]: r[0] for r in conn.execute(text("SELECT id, slug FROM regions")).fetchall()}
        dest_parent_map = {r[0]: (r[1], r[2]) for r in conn.execute(text("SELECT id, slug, parent_id FROM destinations")).fetchall()}

        all_pkgs = conn.execute(text("SELECT id, destination_id FROM packages WHERE destination_id IS NOT NULL")).fetchall()
        for pkg_id, dest_id in all_pkgs:
            curr = dest_id
            found_region_id = None
            visited = set()
            while curr and curr not in visited:
                visited.add(curr)
                node_info = dest_parent_map.get(curr)
                if not node_info:
                    break
                slug, parent_id = node_info
                if slug in reg_map:
                    found_region_id = reg_map[slug]
                    break
                curr = parent_id

            if found_region_id:
                conn.execute(text("UPDATE packages SET region_id = :region_id WHERE id = :pkg_id"), {
                    "region_id": found_region_id,
                    "pkg_id": pkg_id
                })

        print("Phase 2 database migration completed successfully!")

if __name__ == "__main__":
    run_migration()
