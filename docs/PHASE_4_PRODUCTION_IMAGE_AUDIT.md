# Phase 4 – Production Image Synchronization Audit & Dry-Run Report

**Mode**: `READ-ONLY` Audit & Dry-Run (No production MySQL writes, no new Cloudinary uploads, no local file deletions).
**Local Source**: `127.0.0.1:3306/roamy_vibes`
**Production Target Inspected**: `https://roamy-backend-production.up.railway.app/api/v1`
**Machine-Readable Manifest**: `roamy-vibes/backend/docs/production_image_sync_manifest.json` (`108` rows)

---

## 1. Executive Summary

| Entity | Local Count | Prod Count | Matched Identical | Safe Image Update by Slug | Missing in Prod | Broken Prod External (`404`) | ID Mismatches |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Destinations** | 77 | 77 | 44 | **11** | 0 | 44 (10 in update set + 34 both-broken) | 0 |
| **Packages** | 18 | 12 | 0 | **12** | **6** (`id=13..18`) | 10 | 0 |
| **Regions** | 13 | 0 | 0 | 0 | **13** (`id=14..26`) | 0 | 0 |
| **Departures** | 17 | 0 | — | — | 17 | — | — |

All **31** proposed Cloudinary URLs (`11` destinations + `12` slug-matched packages + `6` local-only packages + `2` local-only regions) were verified live and returned **`HTTP 200`** (`image/*`).

---

## 2. Exact Proposed Production Image Updates (23 Safe Image-Only Updates by Slug)

These **23** records exist in both local and production with matching `id` and `slug`, and have verified `HTTP 200` Cloudinary URLs:

### A. Destinations (11 updates — `UPDATE destinations SET image_url = ... WHERE slug = ...`)
1. `id=4` (`north-india`) — Prod `HTTP 404` -> `roamy-vibes/destinations/destination_4_north-india` (`HTTP 200`)
2. `id=5` (`south-india`) — Prod `HTTP 404` -> `roamy-vibes/destinations/destination_5_south-india` (`HTTP 200`)
3. `id=6` (`west-india`) — Prod `HTTP 404` -> `roamy-vibes/destinations/destination_6_west-india` (`HTTP 200`)
4. `id=7` (`east-india`) — Prod `HTTP 404` -> `roamy-vibes/destinations/destination_7_east-india` (`HTTP 200`)
5. `id=8` (`north-east-india`) — Prod `HTTP 404` -> `roamy-vibes/destinations/destination_8_north-east-india` (`HTTP 200`)
6. `id=9` (`islands-india`) — Prod `HTTP 404` -> `roamy-vibes/destinations/destination_9_islands-india` (`HTTP 200`)
7. `id=19` (`tamil-nadu`) — Prod `HTTP 404` -> `roamy-vibes/destinations/destination_19_tamil-nadu` (`HTTP 200`)
8. `id=34` (`madhya-pradesh`) — Prod `EMPTY` -> `roamy-vibes/destinations/destination_34_madhya-pradesh` (`HTTP 200`)
9. `id=44` (`andaman-and-nicobar`) — Prod `HTTP 404` -> `roamy-vibes/destinations/destination_44_andaman-and-nicobar` (`HTTP 200`)
10. `id=47` (`vrindavan`) — Prod `HTTP 404` -> `roamy-vibes/destinations/destination_47_vrindavan` (`HTTP 200`)
11. `id=52` (`madurai`) — Prod `HTTP 404` -> `roamy-vibes/destinations/destination_52_madurai` (`HTTP 200`)

### B. Packages (12 updates — `UPDATE packages SET cover_image = ... WHERE slug = ...`)
1. `id=1` (`kashi-spiritual-journey`) — Prod `HTTP 404` -> `roamy-vibes/packages/package_1_kashi-spiritual-journey` (`HTTP 200`)
2. `id=2` (`rishikesh-divine-escape`) — Prod `HTTP 404` -> `roamy-vibes/packages/package_2_rishikesh-divine-escape` (`HTTP 200`)
3. `id=3` (`ladakh-adventure`) — Prod `HTTP 404` -> `roamy-vibes/packages/package_3_ladakh-adventure` (`HTTP 200`)
4. `id=4` (`manali-mountain-escape`) — Prod `HTTP 404` -> `roamy-vibes/packages/package_4_manali-mountain-escape` (`HTTP 200`)
5. `id=5` (`goa-friends-special`) — Prod `HTTP 200` (Unsplash) -> `roamy-vibes/packages/package_5_goa-friends-special` (`HTTP 200`)
6. `id=6` (`bali-squad-adventure`) — Prod `HTTP 404` -> `roamy-vibes/packages/package_6_bali-squad-adventure` (`HTTP 200`)
7. `id=7` (`maldives-romance`) — Prod `HTTP 200` (Unsplash) -> `roamy-vibes/packages/package_7_maldives-romance` (`HTTP 200`)
8. `id=8` (`kerala-honeymoon-escape`) — Prod `HTTP 404` -> `roamy-vibes/packages/package_8_kerala-honeymoon-escape` (`HTTP 200`)
9. `id=9` (`kerala-family-holiday`) — Prod `HTTP 404` -> `roamy-vibes/packages/package_9_kerala-family-holiday` (`HTTP 200`)
10. `id=10` (`rajasthan-family-tour`) — Prod `HTTP 404` -> `roamy-vibes/packages/package_10_rajasthan-family-tour` (`HTTP 200`)
11. `id=11` (`dubai-explorer`) — Prod `HTTP 404` -> `roamy-vibes/packages/package_11_dubai-explorer` (`HTTP 200`)
12. `id=12` (`swiss-alpine-escape`) — Prod `HTTP 404` -> `roamy-vibes/packages/package_12_swiss-alpine-escape` (`HTTP 200`)

---

## 3. Conflict & Missing-Record Report

1. **6 Packages Missing in Production (`LOCAL_ONLY_MISSING_IN_PROD`)**:
   - `id=13` (`vrindavan-spiritual-journey`), `id=14` (`varanasi-divine-experience`), `id=15` (`tirupati-temple-tour`), `id=16` (`rameswaram-spiritual-tour`), `id=17` (`madurai-temple-heritage-tour`), `id=18` (`rishikesh-spiritual-retreat`).
   - Their Cloudinary images are already live (`HTTP 200`), **but** image-only `UPDATE` cannot apply until those package records are created/synced in production.
2. **13 Regions Missing in Production (`LOCAL_ONLY_MISSING_IN_PROD`)**:
   - `id=14..26` (`north-india` through `pacific`). `GET /api/v1/regions` on production returned `0` rows. `region#14` (`north-india`) and `region#15` (`south-india`) have `HTTP 200` Cloudinary URLs ready.
3. **34 Destinations with Broken External Unsplash URLs in Both Environments**:
   - `44` destinations total on production returned `HTTP 404` Unsplash URLs (`10` are fixed by the `11` Cloudinary updates above; `34` others also have `HTTP 404` Unsplash URLs locally and in production and were left untouched).
4. **22 Destinations with Empty `image_url` in Both Environments**:
   - Preserved as `EMPTY` (`NO_CHANGE`).
5. **Group Departures (`0` in Production vs `17` Local)**:
   - Production `/api/v1/departures` has `0` active upcoming rows; separate from image-only updates.

---

## 4. Production Backup & Rollback Strategy

1. **Pre-Sync Backup (Mandatory Before Any Write)**:
   ```bash
   mysqldump -h <PROD_HOST> -u <PROD_USER> -p <PROD_DB> destinations packages regions media_assets > prod_pre_phase4_backup.sql
   ```
   Also export a JSON snapshot of `(id, slug, image_url/cover_image)` for the 23 target rows before updating.
2. **Safe Execution Rules**:
   - Match strictly by `WHERE slug = %s` (verified `1:1` slug + ID match), inside a single transaction.
   - Insert/upsert corresponding `media_assets` metadata rows (`public_id`, `secure_url`, `folder`, `entity_type`, `entity_id`).
   - Never touch `bookings`, `users`, `leads`, `payments`, or `ai_receptionist_*` tables.
3. **Rollback**:
   - Restore from `prod_pre_phase4_backup.sql` or execute `UPDATE ... SET image_url/cover_image = <prior_url> WHERE slug = <slug>` from the pre-sync JSON snapshot.

---

**Stopped after Phase 4A/4B Audit & Dry-Run.** No production changes have been made. Awaiting your explicit approval before executing any production synchronization.
