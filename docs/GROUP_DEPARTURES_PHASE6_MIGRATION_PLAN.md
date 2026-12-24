# GROUP DEPARTURES – PHASE 6 MIGRATION PLAN

## 1. Objective
Safely synchronize the **17** approved upcoming active Group Departures from Local MySQL (`127.0.0.1:3306/roamy_vibes`) into Production MySQL (Railway) without overwriting existing production records, altering schemas, or modifying unrelated modules.

## 2. Script & Execution Controls
- **Migration Script**: `roamy-vibes/backend/scripts/sync_group_departures_to_production.py`
- **Database Engine**: MySQL only (rejects SQLite or non-MySQL URLs).
- **Natural Key Matching**: `(package_slug, start_date, departure_city)`
  - Preserves any departures already created directly in Production.
  - Inserts only genuinely missing departures and lets Production MySQL generate primary keys (`id`) cleanly.

## 3. Pre-Migration Validation Gates
1. Both `DATABASE_URL` (Local) and `PROD_DATABASE_URL` (Production) must be set and pass `SELECT 1`.
2. Zero duplicate `(package_slug, start_date, departure_city)` tuples in Local or Production.
3. Every referenced `package_slug` (`id=1..8`) must exist in Production `packages` with `status = 'PUBLISHED'`.
4. `tour_leaders` (`Vikram Sethi`) must be resolved by `name` in Production (or created inside the same transaction if absent, preserving FK `departures.tour_leader_id -> tour_leaders.id`).
5. Mandatory `--dry-run` review before running `--execute --confirm-backup`.

## 4. Transactional Execution & Rollback Strategy
- `--execute` requires `--confirm-backup` and writes a timestamped pre-deployment JSON snapshot (`docs/group_departures_phase6_pre_deployment_snapshot.json`) before opening the write transaction.
- All inserts (`tour_leaders` if needed + `departures`) execute in a single SQLAlchemy transaction (`prod_engine.begin()`). Any validation mismatch rolls back the entire transaction.
- After commit, the script writes `docs/group_departures_phase6_rollback.sql` containing exact `DELETE FROM departures WHERE id IN (...)` statements for immediate rollback if required.
