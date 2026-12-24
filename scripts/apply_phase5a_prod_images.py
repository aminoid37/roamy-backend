"""
Phase 5A – Safe, single-transaction Production Cloudinary Image-Only Deployment.

Usage:
  set PROD_DATABASE_URL=mysql+pymysql://USER:PASS@HOST:PORT/DB
  python scripts/apply_phase5a_prod_images.py
"""
import json
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import unquote, urlparse
import pymysql

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MANIFEST_PATH = os.path.join(BACKEND_DIR, "docs", "production_image_sync_manifest.json")
RESULTS_PATH = os.path.join(BACKEND_DIR, "docs", "phase5a_deployment_results.json")
ROLLBACK_SQL_PATH = os.path.join(BACKEND_DIR, "docs", "phase5a_rollback.sql")
SNAPSHOT_PATH = os.path.join(BACKEND_DIR, "docs", "phase5a_pre_deployment_snapshot.json")


def verify_http_image(url: str) -> tuple[bool, str]:
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "RV-Phase5A/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            ctype = r.headers.get("Content-Type", "")
            return (r.status == 200 and ctype.startswith("image/")), f"HTTP {r.status} ({ctype})"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except Exception as ex:
        return False, f"ERR:{type(ex).__name__}"


def main() -> int:
    prod_db_url = (os.environ.get("PROD_DATABASE_URL") or "").strip()
    if not prod_db_url:
        print("BLOCKED: PROD_DATABASE_URL environment variable is not set. Aborting safely.")
        return 2

    with open(MANIFEST_PATH, encoding="utf-8") as f:
        data = json.load(f)

    targets = [r for r in data.get("manifest", []) if r.get("recommended_action") == "UPDATE_PROD_IMAGE_BY_SLUG"]
    dest_targets = [r for r in targets if r["entity_type"] == "destination"]
    pkg_targets = [r for r in targets if r["entity_type"] == "package"]
    assert len(dest_targets) == 11 and len(pkg_targets) == 12 and len(targets) == 23, (
        f"Manifest mismatch: dest={len(dest_targets)}, pkg={len(pkg_targets)}"
    )

    # 1. Verify all 23 proposed Cloudinary URLs return HTTP 200 image/*
    http_checks = {}
    for row in targets:
        ok, detail = verify_http_image(row["proposed_cloudinary_url"])
        http_checks[row["local_slug"]] = detail
        if not ok:
            print(f"ABORT: Proposed Cloudinary URL failed for {row['local_slug']}: {detail}")
            return 1

    u = urlparse(prod_db_url.replace("mysql+pymysql://", "mysql://"))
    conn = pymysql.connect(
        host=u.hostname,
        port=u.port or 3306,
        user=unquote(u.username or ""),
        password=unquote(u.password or ""),
        database=u.path.lstrip("/"),
        autocommit=False,
    )

    snapshot = []
    rollback_lines = [
        "-- Phase 5A Rollback SQL (restores pre-deployment production image URLs by slug)",
        "START TRANSACTION;",
    ]
    results = {"updated_destinations": 0, "updated_packages": 0, "http_checks": http_checks, "rows": []}

    try:
        with conn.cursor() as cur:
            # 2. Pre-deployment state verification (each slug exists once & matches audited URL)
            for row in targets:
                tbl = "destinations" if row["entity_type"] == "destination" else "packages"
                col = "image_url" if row["entity_type"] == "destination" else "cover_image"
                slug = row["prod_slug"]
                cur.execute(f"SELECT id, `{col}` FROM `{tbl}` WHERE slug = %s FOR UPDATE", (slug,))
                found = cur.fetchall()
                if len(found) != 1:
                    raise RuntimeError(f"Conflict: {tbl} slug='{slug}' matched {len(found)} rows (expected 1).")
                cur_id, cur_url = found[0][0], found[0][1] or ""
                if cur_url != (row["current_prod_url"] or ""):
                    raise RuntimeError(
                        f"Conflict: {tbl} slug='{slug}' current URL differs from audited state."
                    )
                snapshot.append({"table": tbl, "column": col, "id": cur_id, "slug": slug, "previous_url": cur_url})
                escaped_prev = cur_url.replace("'", "''")
                escaped_slug = slug.replace("'", "''")
                rollback_lines.append(f"UPDATE `{tbl}` SET `{col}` = '{escaped_prev}' WHERE `slug` = '{escaped_slug}';")

            rollback_lines.append("COMMIT;")
            with open(SNAPSHOT_PATH, "w", encoding="utf-8") as sf:
                json.dump(snapshot, sf, indent=2)
            with open(ROLLBACK_SQL_PATH, "w", encoding="utf-8") as rf:
                rf.write("\n".join(rollback_lines) + "\n")

            # 3. Execute single-transaction parameterized updates
            for row in targets:
                tbl = "destinations" if row["entity_type"] == "destination" else "packages"
                col = "image_url" if row["entity_type"] == "destination" else "cover_image"
                cur.execute(
                    f"UPDATE `{tbl}` SET `{col}` = %s WHERE slug = %s",
                    (row["proposed_cloudinary_url"], row["prod_slug"]),
                )
                if cur.rowcount != 1:
                    raise RuntimeError(f"Unexpected rowcount={cur.rowcount} for {tbl} slug='{row['prod_slug']}'")
                if row["entity_type"] == "destination":
                    results["updated_destinations"] += 1
                else:
                    results["updated_packages"] += 1
                results["rows"].append({
                    "entity_type": row["entity_type"],
                    "slug": row["prod_slug"],
                    "new_url": row["proposed_cloudinary_url"],
                    "public_id": row["cloudinary_public_id"],
                })

            assert results["updated_destinations"] == 11 and results["updated_packages"] == 12
            conn.commit()
            results["transaction_status"] = "COMMITTED"
    except Exception as exc:
        conn.rollback()
        results["transaction_status"] = f"ROLLED_BACK: {exc}"
        with open(RESULTS_PATH, "w", encoding="utf-8") as rf:
            json.dump(results, rf, indent=2)
        print("ROLLED_BACK:", exc)
        return 1
    finally:
        conn.close()

    with open(RESULTS_PATH, "w", encoding="utf-8") as rf:
        json.dump(results, rf, indent=2)
    print("PHASE_5A_COMMITTED:", results["updated_destinations"], "destinations,", results["updated_packages"], "packages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
