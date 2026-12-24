"""Secure Cloudinary integration service for Roamy Vibes centralized media storage."""
import io
import logging
import re
import uuid
import cloudinary
import cloudinary.api
import cloudinary.uploader

from app.config.settings import Settings, get_settings

logger = logging.getLogger("roamy_vibes.cloudinary")

CLOUDINARY_FOLDER_MAP = {
    "destinations": "roamy-vibes/destinations",
    "packages": "roamy-vibes/packages",
    "regions": "roamy-vibes/regions",
    "group-tours": "roamy-vibes/group-tours",
    "tour-leaders": "roamy-vibes/tour-leaders",
    "company": "roamy-vibes/company",
    "testimonials": "roamy-vibes/testimonials",
    "general": "roamy-vibes/general",
    "other": "roamy-vibes/general",
}


def resolve_cloudinary_folder(folder_key: str | None) -> str:
    cleaned = (folder_key or "packages").strip().lower()
    if cleaned.startswith("roamy-vibes/"):
        cleaned = cleaned.split("/", 1)[1]
    return CLOUDINARY_FOLDER_MAP.get(cleaned, "roamy-vibes/general")


def validate_image_magic_bytes(contents: bytes, ext: str) -> bool:
    """Verify actual image file header matches an allowed image format."""
    if not contents or len(contents) < 12:
        return False
    e = (ext or "").lower()
    if e in ("jpg", "jpeg"):
        return contents[:3] == b"\xff\xd8\xff"
    if e == "png":
        return contents[:8] == b"\x89PNG\r\n\x1a\n"
    if e == "webp":
        return contents[:4] == b"RIFF" and contents[8:12] == b"WEBP"
    return False


def extract_public_id_from_ref(ref: str) -> str:
    raw = (ref or "").strip().replace("\\", "/")
    if "res.cloudinary.com" in raw and "/upload/" in raw:
        after = raw.split("/upload/", 1)[1]
        after = re.sub(r"^v\d+/", "", after)
        return re.sub(r"\.[a-zA-Z0-9]+$", "", after)
    return raw


def _configure_cloudinary(settings: Settings | None = None) -> Settings:
    cfg = settings or get_settings()
    if cfg.has_cloudinary_config:
        cloudinary.config(
            cloud_name=cfg.cloudinary_cloud_name.strip(),
            api_key=cfg.cloudinary_api_key.strip(),
            api_secret=cfg.cloudinary_api_secret.strip(),
            secure=True,
        )
    return cfg


def verify_cloudinary_connection(settings: Settings | None = None) -> dict:
    """Safely verify Cloudinary connectivity without exposing credentials."""
    cfg = _configure_cloudinary(settings)
    cloud_name = (cfg.cloudinary_cloud_name or "").strip() or None
    if not cfg.has_cloudinary_config:
        return {
            "configured": False,
            "connected": False,
            "cloud_name": cloud_name,
            "message": "Cloudinary credentials are not configured in backend environment.",
        }
    try:
        res = cloudinary.api.ping()
        ok = str(res.get("status", "")).lower() == "ok"
        return {
            "configured": True,
            "connected": ok,
            "cloud_name": cloud_name,
            "message": "Cloudinary connection verified." if ok else "Cloudinary ping returned non-ok status.",
        }
    except Exception as exc:
        logger.warning("Cloudinary ping failed for cloud_name=%s: %s", cloud_name, type(exc).__name__)
        return {
            "configured": True,
            "connected": False,
            "cloud_name": cloud_name,
            "message": "Cloudinary authentication or connectivity check failed.",
        }


def upload_image_to_cloudinary(
    contents: bytes,
    *,
    folder: str = "roamy-vibes/packages",
    public_id: str | None = None,
    original_filename: str | None = None,
    overwrite: bool = False,
    settings: Settings | None = None,
) -> dict:
    """Upload validated image bytes to Cloudinary and return canonical metadata."""
    cfg = _configure_cloudinary(settings)
    if not cfg.has_cloudinary_config:
        raise RuntimeError("Cloudinary credentials are not configured.")

    target_folder = resolve_cloudinary_folder(folder)
    effective_public_id = public_id or uuid.uuid4().hex
    result = cloudinary.uploader.upload(
        io.BytesIO(contents),
        folder=target_folder,
        resource_type="image",
        public_id=effective_public_id,
        overwrite=overwrite,
        unique_filename=False,
        timeout=60,
    )
    secure_url = result.get("secure_url")
    returned_public_id = result.get("public_id") or f"{target_folder}/{effective_public_id}"
    if not secure_url:
        raise RuntimeError("Cloudinary upload did not return a secure_url.")

    return {
        "url": secure_url,
        "secure_url": secure_url,
        "public_id": returned_public_id,
        "filename": returned_public_id,
        "folder": target_folder,
        "resource_type": result.get("resource_type") or "image",
        "format": result.get("format"),
        "width": result.get("width"),
        "height": result.get("height"),
        "bytes": result.get("bytes") if result.get("bytes") is not None else len(contents),
        "original_filename": original_filename,
        "storage": "cloudinary",
    }


def delete_image_from_cloudinary(
    public_id: str,
    *,
    settings: Settings | None = None,
) -> dict:
    """Delete an image from Cloudinary by public_id or Cloudinary URL."""
    cfg = _configure_cloudinary(settings)
    if not cfg.has_cloudinary_config:
        raise RuntimeError("Cloudinary credentials are not configured.")
    cleaned = extract_public_id_from_ref(public_id)
    if not cleaned:
        raise ValueError("public_id is required.")
    res = cloudinary.uploader.destroy(cleaned, resource_type="image", invalidate=True, timeout=15)
    return {"deleted": cleaned, "result": res.get("result", "unknown")}


def replace_image_in_cloudinary(
    contents: bytes,
    *,
    old_public_id: str | None = None,
    folder: str = "roamy-vibes/packages",
    public_id: str | None = None,
    original_filename: str | None = None,
    settings: Settings | None = None,
) -> dict:
    """Upload replacement image first, then safely delete old_public_id if provided."""
    uploaded = upload_image_to_cloudinary(
        contents,
        folder=folder,
        public_id=public_id,
        original_filename=original_filename,
        overwrite=False,
        settings=settings,
    )
    if old_public_id and old_public_id != uploaded.get("public_id"):
        try:
            delete_image_from_cloudinary(old_public_id, settings=settings)
        except Exception as exc:
            logger.warning("Failed to delete replaced Cloudinary asset %s: %s", old_public_id, type(exc).__name__)
    return uploaded
