"""
Phase 6 – Roamy Vibes Group Departures Production Data Synchronization.

Safely synchronizes upcoming active Group Departures from Local MySQL (roamy_vibes)
to Production MySQL (Railway) using natural-key matching:
    (package_slug, start_date, departure_city)

Usage:
    # Read-only Dry Run (default, no DB writes):
    set PROD_DATABASE_URL=mysql+pymysql://USER:PASS@HOST:PORT/DB
    python scripts/sync_group_departures_to_production.py --dry-run

    # Controlled Production Execution (requires confirmed backup):
    set PROD_DATABASE_URL=mysql+pymysql://USER:PASS@HOST:PORT/DB
    python scripts/sync_group_departures_to_production.py --execute --confirm-backup
"""
import argparse
import json
import os
import sys
from datetime import date, datetime, timezone
from urllib.parse import urlparse

from sqlalchemy import create_engine, text

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DOCS_DIR = os.path.join(BACKEND_DIR, "docs")
sys.path.insert(0, BACKEND_DIR)
os.chdir(BACKEND_DIR)

from app.config.settings import get_settings


def _json_default(obj):
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    return str(obj)


def _validate_mysql_url(url: str, label: str) -> str:
    clean = (url or "").strip()
    if not clean:
        raise ValueError(f"{label} is not set.")
    parsed = urlparse(clean)
    if not parsed.scheme.startswith("mysql"):
        raise ValueError(f"{label} must be a MySQL connection URL (got scheme '{parsed.scheme}').")
    return clean


def _mask_url(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or "unknown-host"
    port = f":{parsed.port}" if parsed.port else ""
    db = parsed.path.lstrip("/") or "unknown-db"
    return f"{parsed.scheme}://***:***@{host}{port}/{db}"


def _parse_json_field(val, default):
    if val is None:
        return default
    if isinstance(val, (dict, list)):
        return val
    try:
        return json.loads(val)
    except Exception:
        return default


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 6 Group Departures Sync (Local -> Production MySQL)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True, help="Read-only dry run (default).")
    mode.add_argument("--execute", action="store_true", help="Execute controlled production migration.")
    parser.add_argument(
        "--confirm-backup",
        action="store_true",
        help="Required with --execute to confirm production backup readiness.",
    )
    args = parser.parse_args()
    is_execute = bool(args.execute)

    if is_execute and not args.confirm_backup:
        print("ABORTED: --execute requires --confirm-backup.")
        return 2

    settings = get_settings()
    try:
        local_url = _validate_mysql_url(settings.database_url, "DATABASE_URL (Local)")
    except ValueError as e:
        print(f"BLOCKED: {e}")
        return 2

    prod_url_raw = (os.environ.get("PROD_DATABASE_URL") or "").strip()
    if not prod_url_raw:
        print("BLOCKED: PROD_DATABASE_URL environment variable is not set. Aborting safely (no changes made).")
        return 2
    try:
        prod_url = _validate_mysql_url(prod_url_raw, "PROD_DATABASE_URL (Production)")
    except ValueError as e:
        print(f"BLOCKED: {e}")
        return 2

    print(f"Mode: {'EXECUTE (TRANSACTIONAL)' if is_execute else 'READ-ONLY DRY RUN'}")
    print(f"Local DB: {_mask_url(local_url)}")
    print(f"Prod  DB: {_mask_url(prod_url)}")

    local_engine = create_engine(local_url)
    prod_engine = create_engine(prod_url)

    # 1. Validate connections & fetch local approved departures
    with local_engine.connect() as lconn:
        lconn.execute(text("SELECT 1"))
        local_deps = [
            dict(r._mapping)
            for r in lconn.execute(text("""
                SELECT d.*, p.slug AS package_slug, p.title AS package_title, p.status AS package_status,
                       tl.name AS leader_name, tl.photo AS leader_photo, tl.phone AS leader_phone,
                       tl.email AS leader_email, tl.bio AS leader_bio,
                       tl.experience_years AS leader_exp, tl.rating AS leader_rating,
                       tl.active AS leader_active, tl.languages AS leader_languages
                FROM departures d
                JOIN packages p ON d.package_id = p.id
                LEFT JOIN tour_leaders tl ON d.tour_leader_id = tl.id
                WHERE d.is_active = 1
                  AND d.hidden = 0
                  AND d.status != 'CANCELLED'
                  AND d.start_date >= CURDATE()
                ORDER BY d.id ASC
            """))
        ]

    # 2. Validate production connection & inspect existing production state
    with prod_engine.connect() as pconn:
        pconn.execute(text("SELECT 1"))
        prod_pkgs = {
            r.slug: dict(r._mapping)
            for r in pconn.execute(text("SELECT id, slug, title, status FROM packages"))
        }
        prod_leaders_by_name = {
            r.name: dict(r._mapping)
            for r in pconn.execute(text("SELECT id, name, active, photo FROM tour_leaders"))
        }
        prod_deps = [
            dict(r._mapping)
            for r in pconn.execute(text("""
                SELECT d.*, p.slug AS package_slug
                FROM departures d
                JOIN packages p ON d.package_id = p.id
                ORDER BY d.id ASC
            """))
        ]

    # 3. Natural-key analysis: (package_slug, start_date_iso, departure_city)
    local_seen = {}
    local_duplicates = []
    for row in local_deps:
        nk = (row["package_slug"], row["start_date"].isoformat(), row["departure_city"])
        if nk in local_seen:
            local_duplicates.append({"natural_key": nk, "local_ids": [local_seen[nk], row["id"]]})
        else:
            local_seen[nk] = row["id"]

    prod_by_nk = {}
    prod_duplicates = []
    for row in prod_deps:
        nk = (row["package_slug"], row["start_date"].isoformat(), row["departure_city"])
        if nk in prod_by_nk:
            prod_duplicates.append({"natural_key": nk, "prod_ids": [prod_by_nk[nk]["id"], row["id"]]})
        else:
            prod_by_nk[nk] = row

    missing_to_insert = []
    already_in_prod = []
    conflicts = []
    missing_leaders = {}

    for row in local_deps:
        nk = (row["package_slug"], row["start_date"].isoformat(), row["departure_city"])
        prod_pkg = prod_pkgs.get(row["package_slug"])
        if not prod_pkg:
            conflicts.append({"local_id": row["id"], "natural_key": nk, "reason": "MISSING_PROD_PACKAGE"})
            continue
        if str(prod_pkg["status"]).upper() != "PUBLISHED":
            conflicts.append({"local_id": row["id"], "natural_key": nk, "reason": f"PROD_PKG_NOT_PUBLISHED:{prod_pkg['status']}"})
            continue

        leader_name = row.get("leader_name")
        prod_leader = prod_leaders_by_name.get(leader_name) if leader_name else None
        if leader_name and not prod_leader:
            missing_leaders[leader_name] = {
                "name": leader_name,
                "photo": row.get("leader_photo"),
                "phone": row.get("leader_phone"),
                "email": row.get("leader_email"),
                "bio": row.get("leader_bio"),
                "experience_years": row.get("leader_exp") or 1,
                "rating": row.get("leader_rating") or 5.0,
                "active": bool(row.get("leader_active", True)),
                "languages": _parse_json_field(row.get("leader_languages"), []),
            }

        if nk in prod_by_nk:
            already_in_prod.append({
                "local_id": row["id"],
                "prod_id": prod_by_nk[nk]["id"],
                "natural_key": nk,
            })
        else:
            missing_to_insert.append({
                "local_id": row["id"],
                "prod_package_id": prod_pkg["id"],
                "package_slug": row["package_slug"],
                "start_date": row["start_date"],
                "end_date": row["end_date"],
                "departure_city": row["departure_city"],
                "leader_name": leader_name,
                "prod_leader_id": prod_leader["id"] if prod_leader else None,
                "row": row,
            })

    summary = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "EXECUTE" if is_execute else "DRY_RUN",
        "local_departures_count": len(local_deps),
        "prod_departures_existing_count": len(prod_deps),
        "missing_in_prod_count": len(missing_to_insert),
        "already_in_prod_count": len(already_in_prod),
        "local_duplicates": local_duplicates,
        "prod_duplicates": prod_duplicates,
        "conflicts": conflicts,
        "missing_tour_leaders": list(missing_leaders.keys()),
        "proposed_insertions": [
            {
                "local_id": m["local_id"],
                "prod_package_id": m["prod_package_id"],
                "package_slug": m["package_slug"],
                "start_date": m["start_date"].isoformat(),
                "end_date": m["end_date"].isoformat() if m["end_date"] else None,
                "departure_city": m["departure_city"],
                "leader_name": m["leader_name"],
                "resolved_prod_leader_id": m["prod_leader_id"] or "WILL_INSERT_LEADER",
                "capacity": m["row"]["capacity"],
                "booked": m["row"]["booked"],
                "status": m["row"]["status"],
            }
            for m in missing_to_insert
        ],
    }

    dry_run_json = os.path.join(DOCS_DIR, "group_departures_phase6_dry_run_results.json")
    with open(dry_run_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, default=_json_default)

    print(json.dumps({k: v for k, v in summary.items() if k != "proposed_insertions"}, indent=2))
    print(f"Dry-run manifest saved to: {dry_run_json}")

    if local_duplicates or prod_duplicates or conflicts:
        print("ABORTED: Validation detected duplicates or conflicts.")
        return 1

    if not is_execute:
        print("DRY RUN COMPLETE: Zero database writes performed.")
        return 0

    if not missing_to_insert:
        print("NO-OP: All approved local departures already exist in Production.")
        return 0

    # 4. Pre-deployment JSON snapshot of Production state
    snapshot_path = os.path.join(DOCS_DIR, "group_departures_phase6_pre_deployment_snapshot.json")
    with open(snapshot_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "captured_at_utc": datetime.now(timezone.utc).isoformat(),
                "prod_departures": prod_deps,
                "prod_tour_leaders": list(prod_leaders_by_name.values()),
            },
            f,
            indent=2,
            default=_json_default,
        )
    print(f"Pre-deployment snapshot saved: {snapshot_path}")

    # 5. Transactional Production Insert
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    inserted_dep_ids = []
    inserted_leader_ids = []

    with prod_engine.begin() as conn:
        leader_id_map = {name: info["id"] for name, info in prod_leaders_by_name.items()}
        for lname, linfo in missing_leaders.items():
            res = conn.execute(
                text("""
                    INSERT INTO tour_leaders
                    (name, photo, phone, email, bio, experience_years, rating, active, languages, created_at, updated_at)
                    VALUES (:name, :photo, :phone, :email, :bio, :experience_years, :rating, :active, :languages, :created_at, :updated_at)
                """),
                {
                    "name": linfo["name"],
                    "photo": linfo["photo"],
                    "phone": linfo["phone"],
                    "email": linfo["email"],
                    "bio": linfo["bio"],
                    "experience_years": linfo["experience_years"],
                    "rating": linfo["rating"],
                    "active": int(bool(linfo["active"])),
                    "languages": json.dumps(linfo["languages"]),
                    "created_at": now_utc,
                    "updated_at": now_utc,
                },
            )
            leader_id_map[lname] = res.lastrowid
            inserted_leader_ids.append(res.lastrowid)

        for item in missing_to_insert:
            r = item["row"]
            resolved_leader_id = leader_id_map.get(item["leader_name"]) if item["leader_name"] else None
            res = conn.execute(
                text("""
                    INSERT INTO departures (
                        package_id, start_date, end_date, city_id, departure_city,
                        capacity, booked, blocked_seats, blocked_reason, min_group_size,
                        price, price_override, early_bird_price, early_bird_until, price_by_room,
                        tags, transport_mode, flight_included, pickup_point, pickup_time,
                        tour_leader_id, internal_notes, featured, hidden, sales_closed,
                        notes, is_active, status, created_at, updated_at
                    ) VALUES (
                        :package_id, :start_date, :end_date, NULL, :departure_city,
                        :capacity, :booked, :blocked_seats, :blocked_reason, :min_group_size,
                        :price, :price_override, :early_bird_price, :early_bird_until, :price_by_room,
                        :tags, :transport_mode, :flight_included, :pickup_point, :pickup_time,
                        :tour_leader_id, :internal_notes, :featured, :hidden, :sales_closed,
                        :notes, :is_active, :status, :created_at, :updated_at
                    )
                """),
                {
                    "package_id": item["prod_package_id"],
                    "start_date": item["start_date"],
                    "end_date": item["end_date"],
                    "departure_city": item["departure_city"],
                    "capacity": r["capacity"],
                    "booked": r["booked"],
                    "blocked_seats": r["blocked_seats"],
                    "blocked_reason": r["blocked_reason"],
                    "min_group_size": r["min_group_size"],
                    "price": r["price"],
                    "price_override": r["price_override"],
                    "early_bird_price": r["early_bird_price"],
                    "early_bird_until": r["early_bird_until"],
                    "price_by_room": json.dumps(_parse_json_field(r["price_by_room"], {})) if r["price_by_room"] is not None else None,
                    "tags": json.dumps(_parse_json_field(r["tags"], [])),
                    "transport_mode": r["transport_mode"],
                    "flight_included": int(bool(r["flight_included"])),
                    "pickup_point": r["pickup_point"],
                    "pickup_time": r["pickup_time"],
                    "tour_leader_id": resolved_leader_id,
                    "internal_notes": r["internal_notes"],
                    "featured": int(bool(r["featured"])),
                    "hidden": int(bool(r["hidden"])),
                    "sales_closed": int(bool(r["sales_closed"])),
                    "notes": r["notes"],
                    "is_active": int(bool(r["is_active"])),
                    "status": r["status"],
                    "created_at": now_utc,
                    "updated_at": now_utc,
                },
            )
            inserted_dep_ids.append(res.lastrowid)

        assert len(inserted_dep_ids) == len(missing_to_insert), "Inserted count mismatch!"

    rollback_sql_path = os.path.join(DOCS_DIR, "group_departures_phase6_rollback.sql")
    with open(rollback_sql_path, "w", encoding="utf-8") as f:
        f.write("-- Phase 6 Rollback Script\nSTART TRANSACTION;\n")
        if inserted_dep_ids:
            f.write(f"DELETE FROM departures WHERE id IN ({', '.join(map(str, inserted_dep_ids))});\n")
        if inserted_leader_ids:
            f.write(f"DELETE FROM tour_leaders WHERE id IN ({', '.join(map(str, inserted_leader_ids))});\n")
        f.write("COMMIT;\n")

    print(f"SUCCESS: Inserted {len(inserted_dep_ids)} departures and {len(inserted_leader_ids)} tour leaders.")
    print(f"Rollback SQL written to: {rollback_sql_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
