import os
import sys
import json
import urllib.request
import urllib.error

BACKEND_URL = "http://127.0.0.1:8010"
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")

sys.path.insert(0, os.path.dirname(__file__))
from app.database.session import SessionLocal
from app.models.destination import Destination
from app.models.user import User
from app.utils.security import create_access_token

def api_call(method, endpoint, data=None, token=None, files=None):
    url = f"{BACKEND_URL}{endpoint}"
    headers = {"Origin": "http://localhost:5173"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = None

    if files:
        boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        parts = []
        for field, (fname, fbytes, ctype) in files.items():
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{fname}\"\r\nContent-Type: {ctype}\r\n\r\n".encode("utf-8") + fbytes + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(parts)
    elif data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode("utf-8")

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            content_type = resp.headers.get("content-type", "")
            if "image" in content_type:
                return resp.status, resp.read(), dict(resp.headers)
            raw = resp.read().decode("utf-8")
            parsed = json.loads(raw) if raw.strip().startswith(("{", "[")) else raw
            return resp.status, parsed, dict(resp.headers)
    except urllib.error.HTTPError as e:
        raw_err = e.read().decode("utf-8")
        try:
            parsed = json.loads(raw_err)
        except Exception:
            parsed = raw_err
        return e.code, parsed, dict(e.headers)

def run():
    print("=" * 60)
    print("VERIFYING DESTINATION CREATION & IMAGE DATABASE STORAGE")
    print("=" * 60)

    db = SessionLocal()
    admin = db.query(User).filter(User.role == "SUPER_ADMIN").first()
    token = create_access_token(admin.id, admin.role)
    init_count = db.query(Destination).count()
    db.close()
    print(f"Starting destination count: {init_count}")

    # 1. Upload a new destination image
    img_data1 = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x02\x00\x00\x00\x02\x08\x02\x00\x00\x00\xfd\xd4\x9as\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    status, upload1, _ = api_call("POST", "/api/v1/uploads/image", files={"file": ("lake_tours.png", img_data1, "image/png")}, token=token)
    assert status == 200, f"Upload 1 failed with status {status}"
    url1 = upload1["url"]
    file1 = upload1["filename"]
    fpath1 = os.path.join(UPLOAD_DIR, file1)
    print(f"[OK] 1. Image uploaded: {url1}")
    assert os.path.exists(fpath1), f"Image file {fpath1} does not exist on disk!"
    print(f"[OK] File exists on disk at {fpath1} ({os.path.getsize(fpath1)} bytes)")

    # 2. Create destination with uploaded image
    create_payload = {
        "name": "Emerald Valley Resort & Lakes",
        "slug": "emerald-valley-resort",
        "type": "region",
        "parent_id": 1, # India
        "description": "A tranquil mountain valley retreat.",
        "image_url": url1,
        "sort_order": 42,
        "is_active": True,
        "status": "ACTIVE",
        "is_coming_soon": False
    }
    status, created, _ = api_call("POST", "/api/v1/destinations", data=create_payload, token=token)
    assert status == 201, f"Create destination failed with status {status}: {created}"
    dest_id = created["id"]
    print(f"[OK] 2. Destination created successfully with ID: {dest_id}, slug: {created['slug']}")

    # 3. Verify actual MySQL Database Record and Storage Type
    db = SessionLocal()
    row = db.get(Destination, dest_id)
    assert row is not None, "Destination not found in database!"
    print(f"[OK] 3. Database record verified:")
    print(f"      - Table: destinations")
    print(f"      - ID: {row.id}")
    print(f"      - Name: {row.name}")
    print(f"      - Type: {row.type}")
    print(f"      - Storage Column: destinations.image_url = '{row.image_url}'")
    print(f"      - Storage Type: Local file storage reference (relative path '{url1}'). Binary is NOT stored in DB.")
    assert row.image_url == url1, f"Mismatch in image_url: {row.image_url} vs {url1}"
    db.close()

    # 4. Verify Static Image Serving
    status_img, _, headers_img = api_call("GET", url1)
    assert status_img == 200, f"Static image file fetch returned status {status_img}"
    print(f"[OK] 4. Static image served at {BACKEND_URL}{url1} -> HTTP 200 (Content-Type: {headers_img.get('content-type')})")

    # 5. Open destination in Edit mode & Replace image
    img_data2 = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x03\x00\x00\x00\x03\x08\x02\x00\x00\x00\xd9J\x22\xe8\x00\x00\x00\x0fIDATx\x9cc\xf8\xff\x9f\x81\x11\x00\x00\x07\x04\x01\x81\x08\x91\xfdG\x00\x00\x00\x00IEND\xaeB`\x82"
    status, upload2, _ = api_call("POST", "/api/v1/uploads/image", files={"file": ("lake_sunset.png", img_data2, "image/png")}, token=token)
    assert status == 200, f"Upload 2 failed: {upload2}"
    url2 = upload2["url"]
    file2 = upload2["filename"]
    fpath2 = os.path.join(UPLOAD_DIR, file2)
    print(f"[OK] 5. Replacement image uploaded: {url2}")

    update_payload = {
        "name": "Emerald Valley Royal Reserve",
        "slug": "emerald-valley-resort",
        "type": "region",
        "parent_id": 1,
        "description": "Updated luxury retreat description.",
        "image_url": url2, # Replaced image!
        "sort_order": 45,
        "is_active": True,
        "status": "ACTIVE",
        "is_coming_soon": False
    }
    status, updated, _ = api_call("PUT", f"/api/v1/destinations/{dest_id}", data=update_payload, token=token)
    assert status == 200, f"Update destination failed: {updated}"
    print(f"[OK] Destination updated with replaced image. New image_url: {updated['image_url']}")

    # Verify DB update
    db = SessionLocal()
    row = db.get(Destination, dest_id)
    assert row.image_url == url2, f"Expected DB image_url to be {url2}, got {row.image_url}"
    db.close()
    print(f"[OK] Verified MySQL destinations.image_url correctly updated to: '{row.image_url}'")

    # 6. Delete old replaced image (should succeed now that it's no longer referenced!)
    status_del_old, resp_del_old, _ = api_call("DELETE", f"/api/v1/uploads/image?filename={file1}", token=token)
    assert status_del_old == 200, f"Deleting unreferenced old image failed: {resp_del_old}"
    assert not os.path.exists(fpath1), f"Old image file {fpath1} was not removed from disk!"
    print(f"[OK] 6. Old unreferenced image '{file1}' successfully removed from server storage (No orphaned file).")

    # Attempting to delete in-use image2 should be safely blocked!
    status_del_inuse, resp_del_inuse, _ = api_call("DELETE", f"/api/v1/uploads/image?filename={file2}", token=token)
    assert status_del_inuse == 400, f"Expected in-use deletion to be blocked with 400, got {status_del_inuse}"
    print(f"[OK] Active image deletion blocked safely while referenced by destination (HTTP 400).")

    # 7. Remove image from destination
    remove_img_payload = dict(update_payload)
    remove_img_payload["image_url"] = ""
    status, updated_no_img, _ = api_call("PUT", f"/api/v1/destinations/{dest_id}", data=remove_img_payload, token=token)
    assert status == 200 and updated_no_img["image_url"] == "", "Failed to remove image from destination"
    print(f"[OK] 7. Image removed from destination (image_url set to '').")

    # Now delete image2 (now safe since destination has no image)
    status_del2, _, _ = api_call("DELETE", f"/api/v1/uploads/image?filename={file2}", token=token)
    assert status_del2 == 200, "Failed to delete image2 after removal from destination"
    assert not os.path.exists(fpath2), "image2 file was not removed from disk"
    print(f"[OK] Image file '{file2}' cleaned up from disk safely.")

    # 8. Clean up test destination
    status_del_dest, _, _ = api_call("DELETE", f"/api/v1/destinations/{dest_id}", token=token)
    assert status_del_dest == 204, f"Delete test destination failed: {status_del_dest}"
    print(f"[OK] 8. Test destination {dest_id} deleted cleanly.")

    # Final count check
    db = SessionLocal()
    final_count = db.query(Destination).count()
    db.close()
    assert final_count == init_count, f"Destination count changed: {init_count} vs {final_count}"
    print(f"[OK] Zero data loss verified: {final_count} destinations intact.")
    print("=" * 60)
    print("ALL DESTINATION CREATION & IMAGE DATABASE STORAGE TESTS PASSED!")
    print("=" * 60)

if __name__ == "__main__":
    run()
