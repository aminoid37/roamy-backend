"""Image upload & management endpoint – stores files locally under backend/uploads/"""
import os
import uuid
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.api.dependencies import require_permission
from app.database.session import get_db
from app.models import Destination, Package, Region, User

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
MAX_SIZE_MB = 5
MAX_SIZE_BYTES = MAX_SIZE_MB * 1024 * 1024

router = APIRouter(prefix="/uploads", tags=["Uploads"])


@router.get("/images", summary="List uploaded images")
def list_uploaded_images(
    _: User = Depends(require_permission("package.create", "package.edit", "destination.manage")),
):
    """List all persistently stored upload files with size and timestamp."""
    files = []
    if os.path.exists(UPLOAD_DIR):
        for f in os.listdir(UPLOAD_DIR):
            fpath = os.path.join(UPLOAD_DIR, f)
            if os.path.isfile(fpath) and f.rsplit(".", 1)[-1].lower() in ALLOWED_EXTENSIONS:
                stat = os.stat(fpath)
                files.append({
                    "filename": f,
                    "url": f"/uploads/{f}",
                    "size_bytes": stat.st_size,
                    "created_at": stat.st_mtime,
                })
    files.sort(key=lambda x: x["created_at"], reverse=True)
    return files


@router.post("/image", summary="Upload an image for Destination, Region, or Package")
async def upload_image(
    file: UploadFile = File(...),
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

    # Generate unique persistent filename
    filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(UPLOAD_DIR, filename)

    with open(filepath, "wb") as f:
        f.write(contents)

    return {"url": f"/uploads/{filename}", "filename": filename}


def _perform_safe_image_delete(filename: str, db: Session):
    # Prevent arbitrary file path traversal
    clean_name = os.path.basename(filename.strip().replace("\\", "/"))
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
