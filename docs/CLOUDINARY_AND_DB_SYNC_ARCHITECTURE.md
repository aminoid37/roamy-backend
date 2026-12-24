# Roamy Vibes – Centralized Cloudinary & Local–Production Database Sync Architecture

## 1. Key Architectural Principle
**Cloudinary synchronizes image binaries globally via HTTPS (`https://res.cloudinary.com/...`), NOT MySQL rows.**
Because local development (`127.0.0.1:3306/roamy_vibes`) and Railway production currently run **separate MySQL databases**, an image uploaded locally writes its Cloudinary `secure_url` and `media_assets` metadata row only to the local MySQL database unless database records are shared or published.

---

## 2. Architecture Comparison

| Approach | How It Works | Pros | Risks |
| :--- | :--- | :--- | :--- |
| **Option A: Shared Authoritative DB / API** | Local dev points directly to the production MySQL database (or production Super Admin edits are done directly on production). | Immediate 1:1 visibility between environments without sync scripts. | **High Risk** if used during dev/testing: accidental test edits, schema experiments, or QA deletions directly corrupt live customer data, bookings, and users. |
| **Option B: Controlled Staging-to-Production Publishing Workflow (Recommended)** | Local dev uses local MySQL + Cloudinary. Production uses Railway MySQL + the **same Cloudinary account** (`wmra6iks`). Verified catalog/image updates are promoted via idempotent export/sync scripts or Super Admin publishing. | **Zero risk to live bookings/users** during local dev; both environments serve identical global Cloudinary HTTPS URLs; local and prod `media_assets` stay clean and auditable. | Requires an explicit publish/sync step when promoting locally authored catalog items (`destinations`, `packages`, `departures`, `media_assets`) to production. |

---

## 3. Recommended Safe Workflow for Roamy Vibes
1. **Production Super Admin Edits (Live Content)**:
   - Upload/manage production images directly via `https://tour.aminoid.in/admin/...` → Railway FastAPI → Cloudinary → Railway MySQL.
   - To inspect live images locally without risking production data, pull a **read-only MySQL catalog snapshot** into local MySQL (never push local dev test data blindly to prod).
2. **Local Content Authoring → Production Promotion**:
   - Upload images locally → Cloudinary (`roamy-vibes/<folder>`) → local MySQL (`media_assets` + `destinations`/`packages`/`regions`/`tour_leaders`).
   - Because the `secure_url` is already hosted globally on Cloudinary, promoting the verified catalog rows (`INSERT ... ON DUPLICATE KEY UPDATE` / controlled sync script for catalog tables only, excluding `users`/`bookings`/`leads`) makes production immediately render the exact same Cloudinary images.
3. **Never** connect local `backend/.env` `DATABASE_URL` directly to production MySQL during development.
