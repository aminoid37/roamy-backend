"""Image upload & management endpoint – stores files locally under backend/uploads/"""
import os
import uuid
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import require_permission
from app.config.settings import get_settings
from app.database.session import get_db
from app.models import Destination, MediaAsset, Package, Region, TourLeader, User
from app.services.cloudinary_service import (
    delete_image_from_cloudinary,
    extract_public_id_from_ref,
    resolve_cloudinary_folder,
    upload_image_to_cloudinary,
    validate_image_magic_bytes,
    verify_cloudinary_connection,
)

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
MAX_SIZE_MB = 5
MAX_SIZE_BYTES = MAX_SIZE_MB * 1024 * 1024

router = APIRouter(prefix="/uploads", tags=["Uploads"])


@router.get("/cloudinary/status", summary="Check Cloudinary storage connectivity")
def cloudinary_status(
    _: User = Depends(require_permission("package.create", "package.edit", "destination.manage")),
):
    """Verify Cloudinary connectivity without exposing credentials."""
    return verify_cloudinary_connection()


@router.get("/images", summary="List uploaded images")
def list_uploaded_images(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("package.create", "package.edit", "destination.manage")),
):
    """List all uploaded media assets (Cloudinary metadata + local uploads)."""
    files = []
    seen_urls = set()

    db_assets = list(db.scalars(select(MediaAsset).order_by(MediaAsset.created_at.desc())).all())
    for asset in db_assets:
        seen_urls.add(asset.secure_url)
        files.append({
            "filename": asset.public_id,
            "url": asset.secure_url,
            "public_id": asset.public_id,
            "folder": asset.folder,
            "category": asset.category,
            "format": asset.format,
            "width": asset.width,
            "height": asset.height,
            "size_bytes": asset.bytes or 0,
            "original_filename": asset.original_filename,
            "storage": asset.storage,
            "created_at": asset.created_at.timestamp() if asset.created_at else 0,
        })

    if os.path.exists(UPLOAD_DIR):
        for f in os.listdir(UPLOAD_DIR):
            fpath = os.path.join(UPLOAD_DIR, f)
            if os.path.isfile(fpath) and f.rsplit(".", 1)[-1].lower() in ALLOWED_EXTENSIONS:
                rel_url = f"/uploads/{f}"
                if rel_url in seen_urls:
                    continue
                stat = os.stat(fpath)
                files.append({
                    "filename": f,
                    "url": rel_url,
                    "size_bytes": stat.st_size,
                    "storage": "local",
                    "created_at": stat.st_mtime,
                })
    files.sort(key=lambda x: x["created_at"], reverse=True)
    return files


def _upsert_media_asset(
    db: Session,
    meta: dict,
    *,
    category: str,
    entity_type: str | None = None,
    entity_id: int | None = None,
) -> None:
    existing = db.scalar(select(MediaAsset).where(MediaAsset.public_id == meta["public_id"]))
    if existing:
        existing.secure_url = meta["secure_url"]
        existing.folder = meta.get("folder", existing.folder)
        existing.category = category or existing.category
        existing.format = meta.get("format") or existing.format
        existing.width = meta.get("width") or existing.width
        existing.height = meta.get("height") or existing.height
        existing.bytes = meta.get("bytes") or existing.bytes
        existing.original_filename = meta.get("original_filename") or existing.original_filename
        if entity_type:
            existing.entity_type = entity_type
        if entity_id is not None:
            existing.entity_id = entity_id
        db.commit()
        return

    asset = MediaAsset(
        public_id=meta["public_id"],
        secure_url=meta["secure_url"],
        folder=meta.get("folder") or "roamy-vibes/general",
        category=category or "general",
        resource_type=meta.get("resource_type") or "image",
        format=meta.get("format"),
        width=meta.get("width"),
        height=meta.get("height"),
        bytes=meta.get("bytes"),
        original_filename=meta.get("original_filename"),
        entity_type=entity_type,
        entity_id=entity_id,
        storage=meta.get("storage") or "cloudinary",
    )
    db.add(asset)
    db.commit()


@router.post("/image", summary="Upload an image for Destination, Region, Package, or Group Tour")
async def upload_image(
    file: UploadFile = File(...),
    folder: str = Query(
        "packages",
        description="Target folder: destinations | packages | regions | group-tours | tour-leaders | company | testimonials | general",
    ),
    entity_type: str | None = Query(None, description="Optional entity type"),
    entity_id: int | None = Query(None, description="Optional entity ID"),
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("package.create", "package.edit", "destination.manage")),
):
    """
    Upload an image (JPG, JPEG, PNG, WEBP) up to 5 MB.
    Returns the persistent relative URL and unique filename.
    """
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type: '{file.content_type}'. Allowed types are JPG, JPEG, PNG, and WEBP."
        )

    ext = (file.filename.rsplit(".", 1)[-1].lower() if file.filename and "." in file.filename else "").strip()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension: '.{ext}'. Allowed extensions are: {', '.join(sorted(ALLOWED_EXTENSIONS))}."
        )

    contents = await file.read()
    if len(contents) > MAX_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File too large ({len(contents) / (1024 * 1024):.2f} MB). Maximum allowed size is {MAX_SIZE_MB} MB."
        )

    if not validate_image_magic_bytes(contents, ext):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image file content. File bytes do not match JPG, PNG, or WEBP signature.",
        )

    orig_name = os.path.basename(file.filename) if file.filename else None
    category_clean = (folder or "general").strip().lower()
    settings = get_settings()
    if settings.has_cloudinary_config:
        try:
            meta = upload_image_to_cloudinary(
                contents,
                folder=resolve_cloudinary_folder(category_clean),
                original_filename=orig_name,
                overwrite=False,
                settings=settings,
            )
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Cloudinary image upload failed. Please verify Cloudinary configuration and try again.",
            )
        _upsert_media_asset(db, meta, category=category_clean, entity_type=entity_type, entity_id=entity_id)
        return meta

    # Local development fallback when Cloudinary credentials are not configured
    filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(UPLOAD_DIR, filename)

    with open(filepath, "wb") as f:
        f.write(contents)

    local_meta = {
        "url": f"/uploads/{filename}",
        "secure_url": f"/uploads/{filename}",
        "public_id": f"local/{filename}",
        "filename": filename,
        "folder": resolve_cloudinary_folder(category_clean),
        "resource_type": "image",
        "format": ext,
        "width": None,
        "height": None,
        "bytes": len(contents),
        "original_filename": orig_name,
        "storage": "local",
    }
    _upsert_media_asset(db, local_meta, category=category_clean, entity_type=entity_type, entity_id=entity_id)
    return local_meta


def _perform_safe_image_delete(filename: str, db: Session):
    raw_ref = filename.strip().replace("\\", "/")
    settings = get_settings()
    extracted_id = extract_public_id_from_ref(raw_ref)

    if (raw_ref.startswith("roamy-vibes/") or "res.cloudinary.com" in raw_ref) and settings.has_cloudinary_config:
        pattern = f"%{extracted_id}%"
        if (
            db.query(Destination).filter(Destination.image_url.like(pattern)).count() > 0
            or db.query(Region).filter(Region.cover_image.like(pattern)).count() > 0
            or db.query(Package).filter(Package.cover_image.like(pattern)).count() > 0
            or db.query(TourLeader).filter(TourLeader.photo.like(pattern)).count() > 0
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot delete Cloudinary image '{extracted_id}': it is currently referenced by an active record.",
            )
        delete_image_from_cloudinary(extracted_id, settings=settings)
        db.query(MediaAsset).filter(MediaAsset.public_id == extracted_id).delete()
        db.commit()
        return {"deleted": extracted_id, "storage": "cloudinary", "message": "Cloudinary image deleted safely."}

    # Prevent arbitrary file path traversal
    clean_name = os.path.basename(raw_ref)
    if not clean_name or clean_name in (".", "..") or "/" in clean_name or "\\" in clean_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename format.")

    filepath = os.path.join(UPLOAD_DIR, clean_name)
    if not os.path.isfile(filepath):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Image file '{clean_name}' not found.")

    # Safety check: Is this image referenced by any Destination, Region, or Package?
    pattern = f"%{clean_name}%"
    dest_count = db.query(Destination).filter(Destination.image_url.like(pattern)).count()
    if dest_count > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot delete image '{clean_name}': It is currently referenced by {dest_count} destination(s). Please replace or reassign first."
        )

    region_count = db.query(Region).filter(Region.cover_image.like(pattern)).count()
    if region_count > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot delete image '{clean_name}': It is currently referenced by {region_count} region(s). Please replace or reassign first."
        )

    pkg_count = db.query(Package).filter(Package.cover_image.like(pattern)).count()
    if pkg_count > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot delete image '{clean_name}': It is currently referenced by {pkg_count} package(s). Please replace or reassign first."
        )

    try:
        os.remove(filepath)
    except OSError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to remove file from server storage: {str(e)}"
        )

    return {"message": f"Image '{clean_name}' successfully deleted", "deleted": True, "filename": clean_name}


@router.delete("/image", summary="Delete an uploaded image if not referenced by any record")
def delete_image_query(
    filename: str = Query(..., description="Filename or path of image to delete (e.g. abc.jpg or /uploads/abc.jpg)"),
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("package.create", "package.edit", "destination.manage")),
):
    return _perform_safe_image_delete(filename, db)


@router.delete("/{filename}", summary="Delete an uploaded image by filename if not referenced")
def delete_image_path(
    filename: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("package.create", "package.edit", "destination.manage")),
):
    return _perform_safe_image_delete(filename, db)
