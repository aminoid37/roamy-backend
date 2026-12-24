# GROUP DEPARTURES – LOCAL VS PRODUCTION DATA SYNC AUDIT

**Audit Mode**: `READ-ONLY` (No Local or Production MySQL writes, no migrations, no seed scripts, no Cloudinary modifications, no code changes).  
**Local MySQL Inspected**: `127.0.0.1:3306/roamy_vibes` (via `roamy-vibes/backend/.env` `DATABASE_URL`)  
**Local API Inspected**: `http://127.0.0.1:8010/api/v1`  
**Production API Inspected**: `https://roamy-backend-production.up.railway.app/api/v1`  
**Direct Production MySQL (`PROD_DATABASE_URL`)**: Not configured in local environment (production state verified via live Railway Production API `GET /health`, `GET /departures`, `GET /packages`, and `GET /group-tours/config`).

---

## 1. Executive Summary & Root Cause

| Metric | Local (`roamy_vibes`) | Production (`roamy-backend-production.up.railway.app`) |
| :--- | :---: | :---: |
| **Total Departures (`GET /departures`)** | **17** | **0** |
| **Total Packages (`GET /packages`)** | **18** (`id=1..18`) | **12** (`id=1..12`) |
| **Packages Referenced by Local Departures** | `id=1..8` (8 packages) | All **8** exist in Prod (`id=1..8`, exact slug & ID match, `PUBLISHED`) |
| **Active `departure_cities`** | `Coimbatore` | `Chennai` |
| **Active `tour_tags`** | 7 (`women_only`, `family`, `seniors`, `students`, `premium`, `honeymoon`, `adventure`) | 7 (same slugs) |
| **Tour Leader `languages_in_use`** | `ta`, `te` | `[]` (empty) |
| **Duplicate Local Departures** | **0** (17 unique `(package_slug, start_date, departure_city)`) | N/A |

### Exact Root Cause
1. **Isolated Local vs. Production Databases**: Local (`127.0.0.1:3306/roamy_vibes`) and Production (Railway MySQL behind `https://roamy-backend-production.up.railway.app`) are **two separate MySQL databases**.
2. **Missing Departure Records in Production**: The 17 existing departures (`id=2..18`) exist **only in Local MySQL** and were never synced/migrated to Production MySQL. Production `GET /api/v1/departures?page=1&page_size=100` returns `HTTP 200` with `total: 0, items: []`.
3. **Why Newly Created Production Departures Appear Immediately**: Creating a departure on the production Admin panel writes directly into **Production MySQL**, so `GET /api/v1/departures` on production immediately returns those newly created records while existing local departures remain absent.
4. **Not an API Filtering or Status Bug**: In [PublicDeparturesService._get_active_future_departures_query](file:///c:/Users/User/OneDrive/Desktop/roamy-vibes/roamy-vibes/backend/app/services/public_departures_service.py#L65-L95), the public endpoint filters for:
   - `Package.status == PackageStatus.PUBLISHED`
   - `Departure.is_active == True`
   - `Departure.hidden == False`
   - `Departure.status != 'CANCELLED'`
   - `Departure.start_date >= today`
   All 17 local departures satisfy every condition (`is_active=1`, `hidden=0`, `status IN ('OPEN', 'GUARANTEED')`, `start_date` between `2026-12-22` and `2027-02-20`, and parent packages `1..8` all `PUBLISHED`).

---

## 2. Schema & Foreign-Key Relationship Audit

From [Departure](file:///c:/Users/User/OneDrive/Desktop/roamy-vibes/roamy-vibes/backend/app/models/package.py#L43-L90) and [group_tour.py](file:///c:/Users/User/OneDrive/Desktop/roamy-vibes/roamy-vibes/backend/app/models/group_tour.py):

- `departures.package_id` → `packages.id` (**NOT NULL FK**):
  - All 17 local departures reference `package_id` `1..8`.
  - Production API confirms all 8 packages exist in Production with **matching `id` (`1..8`), matching `slug`, and `status = 'PUBLISHED'`**.
- `departures.city_id` → `departure_cities.id` (`ON DELETE SET NULL`, nullable):
  - All 17 local departures have `city_id = NULL` and store the city string in `departure_city` (`Chennai`, `Bangalore`, `Mumbai`, `Delhi`). No `city_id` FK conflict.
- `departures.tour_leader_id` → `tour_leaders.id` (`ON DELETE SET NULL`, nullable):
  - All 17 local departures reference `tour_leader_id = 1` (`Vikram Sethi`).
  - **Important Risk**: Production `/group-tours/config` returns `languages_in_use: []` (compared to `['ta', 'te']` locally), which indicates `tour_leader_languages` — and potentially `tour_leaders` (`id=1`) — is not populated in Production. Because `PROD_DATABASE_URL` is unavailable, `tour_leaders` in Production could not be queried directly. A sync script **must** verify or upsert `tour_leaders` (`id=1`) before inserting `departures`, or set `tour_leader_id` after matching by name/ID.
- `departure_tags` join table (`departure_id`, `tag_id` → `tour_tags.id`):
  - Both Local and Production have the same 7 `tour_tags` slugs in `/group-tours/config`.

---

## 3. Complete Inventory of Missing Production Departures (17 Local Records)

All 17 local departures are unique on `(package_slug, start_date, departure_city)` and safe for migration once `tour_leader_id` is verified in Production:

| Local `dep_id` | `package_id` (Local = Prod) | `package_slug` | `start_date` | `end_date` | `departure_city` | `tour_leader_id` | `capacity` / `booked` | `status` | `is_active` / `hidden` |
| :---: | :---: | :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: |
| 2 | 1 | `kashi-spiritual-journey` | 2026-12-22 | 2026-12-27 | Chennai | 1 | 30 / 21 | `OPEN` | `1` / `0` |
| 3 | 1 | `kashi-spiritual-journey` | 2027-01-16 | 2027-01-21 | Bangalore | 1 | 30 / 5 | `OPEN` | `1` / `0` |
| 4 | 2 | `rishikesh-divine-escape` | 2026-12-27 | 2026-12-31 | Bangalore | 1 | 30 / 7 | `OPEN` | `1` / `0` |
| 5 | 2 | `rishikesh-divine-escape` | 2027-01-21 | 2027-01-25 | Mumbai | 1 | 30 / 7 | `OPEN` | `1` / `0` |
| 6 | 3 | `ladakh-adventure` | 2027-01-01 | 2027-01-08 | Mumbai | 1 | 30 / 9 | `OPEN` | `1` / `0` |
| 7 | 3 | `ladakh-adventure` | 2027-01-26 | 2027-02-02 | Delhi | 1 | 30 / 9 | `OPEN` | `1` / `0` |
| 8 | 4 | `manali-mountain-escape` | 2027-01-06 | 2027-01-11 | Delhi | 1 | 30 / 11 | `GUARANTEED` | `1` / `0` |
| 9 | 4 | `manali-mountain-escape` | 2027-01-31 | 2027-02-05 | Chennai | 1 | 30 / 11 | `OPEN` | `1` / `0` |
| 10 | 5 | `goa-friends-special` | 2027-01-11 | 2027-01-15 | Chennai | 1 | 30 / 13 | `OPEN` | `1` / `0` |
| 11 | 5 | `goa-friends-special` | 2027-02-05 | 2027-02-09 | Bangalore | 1 | 30 / 13 | `OPEN` | `1` / `0` |
| 12 | 6 | `bali-squad-adventure` | 2027-01-16 | 2027-01-22 | Bangalore | 1 | 30 / 15 | `OPEN` | `1` / `0` |
| 13 | 6 | `bali-squad-adventure` | 2027-02-10 | 2027-02-16 | Mumbai | 1 | 30 / 15 | `OPEN` | `1` / `0` |
| 14 | 7 | `maldives-romance` | 2027-01-21 | 2027-01-26 | Mumbai | 1 | 30 / 17 | `OPEN` | `1` / `0` |
| 15 | 7 | `maldives-romance` | 2027-02-15 | 2027-02-20 | Delhi | 1 | 30 / 17 | `OPEN` | `1` / `0` |
| 16 | 8 | `kerala-honeymoon-escape` | 2027-01-26 | 2027-01-31 | Delhi | 1 | 30 / 19 | `OPEN` | `1` / `0` |
| 17 | 8 | `kerala-honeymoon-escape` | 2027-02-20 | 2027-02-25 | Chennai | 1 | 30 / 19 | `GUARANTEED` | `1` / `0` |
| 18 | 1 | `kashi-spiritual-journey` | 2026-12-29 | 2027-01-03 | Chennai | 1 | 30 / 0 | `OPEN` | `1` / `0` |

---

## 4. Image URL Status

- `departures` has no image column; Group Tours UI renders the parent `package.cover_image` and `tour_leader.photo`.
- **Parent Packages (`id=1..8`)**:
  - Local MySQL has verified `HTTP 200` Cloudinary URLs (`https://res.cloudinary.com/...`) for all 8 packages.
  - Production API (`GET /packages`) currently still returns legacy Unsplash URLs for `id=1..8` (and `/uploads/...` for `id=12`), indicating the Phase 5A Cloudinary URL update is not currently reflected on the live Railway MySQL instance.
- **Tour Leader (`id=1`, `Vikram Sethi`)**:
  - Uses external Unsplash URL `https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=400&q=70`.

---

## 5. Safe Migration Plan (Not Executed — Awaiting Approval)

1. **Supply `PROD_DATABASE_URL`** in the execution environment (never commit to Git or `.env`).
2. **Pre-Flight Backup & Snapshot**:
   - Export current Production `departures`, `tour_leaders`, and `departure_tags` rows to a timestamped JSON/SQL backup.
3. **Verify / Sync Foreign Keys First**:
   - Resolve `package_id` in Production by verified `packages.slug` (do not assume numeric IDs if any new packages were added).
   - Check `tour_leaders` in Production; if `Vikram Sethi` is missing, insert/match `tour_leaders` first and map `tour_leader_id` to the resolved Production ID.
   - Ensure `departure_tags` references match Production `tour_tags.id` by `slug`.
4. **Idempotent Natural-Key Upsert (Single Transaction)**:
   - Match existing Production departures by `(package_id, start_date, departure_city)` so any departures already created directly in Production are **preserved and never overwritten or duplicated**.
   - Insert only missing departures (`17` records if none overlap), setting `booked=0` (or preserving local `booked` only if intended — recommended `booked=0` for clean live inventory unless local bookings are real!).
5. **Post-Sync Verification**:
   - Verify `GET https://roamy-backend-production.up.railway.app/api/v1/departures` returns the synced departures with valid package titles, prices, dates, and tour leader info.
