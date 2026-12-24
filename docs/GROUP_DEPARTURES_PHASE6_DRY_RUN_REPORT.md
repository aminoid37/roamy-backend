# GROUP DEPARTURES – PHASE 6 DRY-RUN REPORT

**Status**: `BLOCKED_ON_PROD_DATABASE_URL` (Safety guard triggered; zero database writes performed).  
**Script**: `roamy-vibes/backend/scripts/sync_group_departures_to_production.py`

---

## 1. Dry-Run Execution Output
Command executed:
```powershell
python scripts/sync_group_departures_to_production.py --dry-run
```
Actual output:
```text
BLOCKED: PROD_DATABASE_URL environment variable is not set. Aborting safely (no changes made).
```
- Local MySQL and Production MySQL were **not** modified.

---

## 2. Verified Pre-Flight Counts (From Read-Only Audit)
- **Local departure count**: `17` (`id=2..18`, all `is_active=1`, `hidden=0`, `status IN ('OPEN', 'GUARANTEED')`, `start_date >= 2026-12-22`).
- **Existing production departure count (via Production API `GET /api/v1/departures`)**: `0`.
- **Missing departure count**: `17` (pending live `PROD_DATABASE_URL` verification to confirm whether any hidden/draft/past departures exist in Production `departures`).
- **Duplicate records in Local**: `0` (`17` unique `(package_slug, start_date, departure_city)` keys).
- **Conflicting records**: Cannot be checked against Production `departures` table directly until `PROD_DATABASE_URL` is provided.
- **Related package validation**: All `8` referenced packages (`id=1..8`, `kashi-spiritual-journey` through `kerala-honeymoon-escape`) are confirmed present and `PUBLISHED` in Production via `GET /api/v1/packages`.
- **Tour Leader validation**: All `17` local departures reference `tour_leader_id = 1` (`Vikram Sethi`). Live `PROD_DATABASE_URL` is required to confirm whether `Vikram Sethi` already exists in Production `tour_leaders` or will be inserted inside the migration transaction.

---

## 3. Next Steps (Awaiting `PROD_DATABASE_URL` & Approval)
1. Set `PROD_DATABASE_URL` in your terminal session (do not commit to `.env` or Git):
   ```powershell
   $env:PROD_DATABASE_URL="mysql+pymysql://<USER>:<PASS>@<HOST>:<PORT>/<DB>"
   ```
2. Run the read-only dry run to inspect the exact live Production comparison:
   ```powershell
   python scripts/sync_group_departures_to_production.py --dry-run
   ```
3. After reviewing `docs/group_departures_phase6_dry_run_results.json` and confirming a Production MySQL backup, execute the single-transaction sync only when explicitly approved:
   ```powershell
   python scripts/sync_group_departures_to_production.py --execute --confirm-backup
   ```
