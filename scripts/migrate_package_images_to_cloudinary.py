"""
Safe, resumable, idempotent Phase 3 migration utility for local /uploads/ images
(destinations -> roamy-vibes/destinations, packages -> roamy-vibes/packages, regions -> roamy-vibes/regions).

Usage:
  python scripts/migrate_package_images_to_cloudinary.py --dry-run
  python scripts/migrate_package_images_to_cloudinary.py --apply --backup-file <path>

Defaults to --dry-run (strictly read-only; no uploads and no MySQL updates).
Never deletes or overwrites local files in backend/uploads/.
"""
import argparse
import hashlib
import json
import os
import sys
import urllib.request
import cloudinary.api

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from sqlalchemy import select
from app.config.settings import get_settings
from app.database.session import SessionLocal
from app.models.destination import Destination
from app.models.media_asset import MediaAsset
from app.models.package import Package
from app.models.region import Region
from app.services.cloudinary_service import (
    _configure_cloudinary,
    upload_image_to_cloudinary,
    validate_image_magic_bytes,
    verify_cloudinary_connection,
)

UPLOAD_DIR = os.path.join(BACKEND_DIR, "uploads")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_http_image(url: str) -> tuple[bool, str]:
    try:
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "RoamyVibes-Migration/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            ctype = resp.headers.get("Content-Type", "")
            ok = resp.status == 200 and ctype.startswith("image/")
            return ok, f"HTTP {resp.status} ({ctype})"
    except Exception as exc:
        return False, f"ERR:{type(exc).__name__}"


def _upsert_media_asset(db, meta: dict, *, category: str, entity_type: str, entity_id: int) -> None:
    existing = db.scalar(select(MediaAsset).where(MediaAsset.public_id == meta["public_id"]))
    if existing:
        existing.secure_url = meta["secure_url"]
        existing.folder = meta.get("folder") or existing.folder
        existing.category = category
        existing.format = meta.get("format") or existing.format
        existing.width = meta.get("width") or existing.width
        existing.height = meta.get("height") or existing.height
        existing.bytes = meta.get("bytes") or existing.bytes
        existing.original_filename = meta.get("original_filename") or existing.original_filename
        existing.entity_type = entity_type
        existing.entity_id = entity_id
        return
    db.add(
        MediaAsset(
            public_id=meta["public_id"],
            secure_url=meta["secure_url"],
            folder=meta.get("folder") or f"roamy-vibes/{category}",
            category=category,
            resource_type=meta.get("resource_type") or "image",
            format=meta.get("format"),
            width=meta.get("width"),
            height=meta.get("height"),
            bytes=meta.get("bytes"),
            original_filename=meta.get("original_filename"),
            entity_type=entity_type,
            entity_id=entity_id,
            storage="cloudinary",
        )
    )


def _fetch_existing_cloudinary_asset(full_public_id: str, settings) -> dict | None:
    _configure_cloudinary(settings)
    try:
        res = cloudinary.api.resource(full_public_id, resource_type="image")
        if res and res.get("secure_url"):
            return {
                "url": res["secure_url"],
                "secure_url": res["secure_url"],
                "public_id": res["public_id"],
                "filename": res["public_id"],
                "folder": full_public_id.rsplit("/", 1)[0],
                "resource_type": res.get("resource_type") or "image",
                "format": res.get("format"),
                "width": res.get("width"),
                "height": res.get("height"),
                "bytes": res.get("bytes"),
                "original_filename": None,
                "storage": "cloudinary",
            }
    except Exception:
        return None
    return None


def run_migration(apply: bool = False, backup_file: str | None = None) -> int:
    settings = get_settings()
    conn_status = verify_cloudinary_connection(settings)
    print(
        f"CLOUDINARY_STATUS: configured={conn_status['configured']} "
        f"connected={conn_status['connected']} cloud_name={conn_status['cloud_name']}"
    )
    if apply and not conn_status["connected"]:
        print("ABORT: Cloudinary credentials are not configured or connection failed.")
        return 1

    disk_files = set(os.listdir(UPLOAD_DIR)) if os.path.isdir(UPLOAD_DIR) else set()
    referenced_files = set()
    sha_to_refs: dict[str, list[str]] = {}
    manifest = []
    counts = {"total_local_refs": 0, "migrated": 0, "failed": 0, "skipped": 0, "duplicate_sha": 0, "already_cloudinary": 0, "external": 0, "empty": 0}

    with SessionLocal() as db:
        specs = [
            ("destination", "destinations", "image_url", "roamy-vibes/destinations", list(db.scalars(select(Destination).order_by(Destination.id.asc())).all()), lambda r: r.image_url, lambda r, u: setattr(r, "image_url", u)),
            ("package", "packages", "cover_image", "roamy-vibes/packages", list(db.scalars(select(Package).order_by(Package.id.asc())).all()), lambda r: r.cover_image, lambda r, u: setattr(r, "cover_image", u)),
            ("region", "regions", "cover_image", "roamy-vibes/regions", list(db.scalars(select(Region).order_by(Region.id.asc())).all()), lambda r: r.cover_image, lambda r, u: setattr(r, "cover_image", u)),
        ]

        if apply and backup_file:
            backup_payload = {}
            for etype, tbl, col, _, rows, get_u, _ in specs:
                backup_payload[tbl] = [{"id": r.id, "slug": r.slug, col: get_u(r)} for r in rows]
            with open(backup_file, "w", encoding="utf-8") as bf:
                json.dump(backup_payload, bf, indent=2)
            print(f"BACKUP_SAVED: {backup_file}")

        for etype, tbl, col, folder, rows, get_u, set_u in specs:
            for row in rows:
                orig = (get_u(row) or "").strip()
                if not orig:
                    counts["empty"] += 1
                    continue
                if orig.startswith("https://res.cloudinary.com/"):
                    counts["already_cloudinary"] += 1
                    continue
                if not orig.startswith("/uploads/"):
                    counts["external"] += 1
                    continue

                counts["total_local_refs"] += 1
                filename = orig.split("/uploads/", 1)[-1]
                referenced_files.add(filename)
                local_path = os.path.join(UPLOAD_DIR, filename)

                if not os.path.isfile(local_path):
                    counts["failed"] += 1
                    manifest.append((etype, row.id, tbl, col, orig, 0, "N/A", folder, "MISSING_FILE"))
                    continue

                with open(local_path, "rb") as fh:
                    content = fh.read()

                ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
                if not validate_image_magic_bytes(content, ext):
                    counts["failed"] += 1
                    manifest.append((etype, row.id, tbl, col, orig, len(content), "INVALID", folder, "INVALID_IMAGE_BYTES"))
                    continue

                digest = sha256_bytes(content)
                ref_label = f"{etype}:{row.id}"
                is_dup = digest in sha_to_refs
                sha_to_refs.setdefault(digest, []).append(ref_label)
                if is_dup:
                    counts["duplicate_sha"] += 1

                det_public_id = f"{etype}_{row.id}_{row.slug}"
                full_public_id = f"{folder}/{det_public_id}"

                if not apply:
                    manifest.append((etype, row.id, tbl, col, orig, len(content), digest[:12], folder, "READY_DRY_RUN" + (" (DUP_CONTENT)" if is_dup else "")))
                    continue

                try:
                    existing_meta = _fetch_existing_cloudinary_asset(full_public_id, settings)
                    if existing_meta:
                        meta = existing_meta
                        meta["original_filename"] = filename
                        action_tag = "REUSED_EXISTING_CLOUDINARY"
                    else:
                        meta = upload_image_to_cloudinary(
                            content,
                            folder=folder,
                            public_id=det_public_id,
                            original_filename=filename,
                            overwrite=False,
                            settings=settings,
                        )
                        action_tag = "UPLOADED"

                    ok, detail = verify_http_image(meta["secure_url"])
                    if not ok:
                        counts["failed"] += 1
                        manifest.append((etype, row.id, tbl, col, orig, len(content), digest[:12], folder, f"VERIFY_FAILED:{detail}"))
                        continue

                    _upsert_media_asset(db, meta, category=folder.split("/")[-1], entity_type=etype, entity_id=row.id)
                    set_u(row, meta["secure_url"])
                    db.commit()
                    counts["migrated"] += 1
                    manifest.append((etype, row.id, tbl, col, orig, len(content), digest[:12], folder, f"{action_tag} ({detail}) -> {meta['secure_url']}"))
                except Exception as exc:
                    db.rollback()
                    counts["failed"] += 1
                    manifest.append((etype, row.id, tbl, col, orig, len(content), digest[:12], folder, f"ERROR:{type(exc).__name__}"))

    orphans = sorted(disk_files - referenced_files)
    print(f"COUNTS: {counts}")
    print(f"ORPHAN_DISK_FILES ({len(orphans)}): {orphans}")
    print("\n=== MIGRATION MANIFEST ===")
    for item in manifest:
        print(f"{item[0]}#{item[1]} | {item[2]}.{item[3]} | {item[4]} | bytes={item[5]} | sha256={item[6]} | {item[7]} | {item[8]}")
    return 1 if counts["failed"] > 0 else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Phase 3 safe image migration to Cloudinary.")
    parser.add_argument("--apply", action="store_true", help="Upload images and update local MySQL.")
    parser.add_argument("--dry-run", action="store_true", help="Dry-run manifest only (default).")
    parser.add_argument("--backup-file", default=None, help="Path to save pre-migration MySQL JSON backup.")
    args = parser.parse_args()
    sys.exit(run_migration(apply=bool(args.apply and not args.dry_run), backup_file=args.backup_file))
