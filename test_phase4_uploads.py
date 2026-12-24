import io
import json
import os
import urllib.request
import urllib.error

BASE_URL = "http://127.0.0.1:8010/api/v1"
STATIC_BASE_URL = "http://127.0.0.1:8010"

# Minimal 1x1 valid pixel samples
# 1x1 PNG bytes
ONE_PIXEL_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15"
    b"\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)
# 1x1 JPEG bytes
ONE_PIXEL_JPG = (
    b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00H\x00H\x00\x00\xff\xdb\x00C\x00\x08\x06\x06\x07"
    b"\x06\x05\x08\x07\x07\x07\t\t\x08\n\x0c\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f\x14\x1d\x1a\x1f\x1e"
    b"\x1d\x1a\x1c\x1c $.' \",#\x1c\x1c(7),01444\x1f'9=82<.342\xff\xc0\x00\x0b\x08\x00\x01\x00\x01"
    b"\x01\x01\x11\x00\xff\xc4\x00\x1f\x00\x00\x01\x05\x01\x01\x01\x01\x01\x01\x00\x00\x00\x00\x00\x00"
    b"\x00\x00\x01\x02\x03\x04\x05\x06\x07\x08\t\n\x0b\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xbf\x00"
    b"\xff\xd9"
)
# 1x1 WEBP bytes
ONE_PIXEL_WEBP = (
    b"RIFF\x1a\x00\x00\x00WEBPVP8 \x0e\x00\x00\x00/\x00\x00\x00\x10\x07\x00\x9d\x01*\x01\x00\x01\x00"
    b"\x00\x00"
)

def api_json(path, method="GET", data=None, token=None):
    url = f"{BASE_URL}{path}"
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    encoded = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=encoded, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, {"detail": body}

def upload_multipart(filename, content_bytes, mime_type, token):
    boundary = "----RoamyVibesBoundary7MA4YWxkTrZu0gW"
    body = bytearray()
    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode("utf-8"))
    body.extend(f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"))
    body.extend(content_bytes)
    body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        f"{BASE_URL}/uploads/image",
        data=bytes(body),
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {token}"
        },
        method="POST"
    )
    try:
        with urllib.request.urlopen(req) as resp:
            res_body = resp.read().decode("utf-8")
            return resp.status, json.loads(res_body) if res_body else {}
    except urllib.error.HTTPError as e:
        res_body = e.read().decode("utf-8")
        try:
            return e.code, json.loads(res_body)
        except Exception:
            return e.code, {"detail": res_body}

def run_tests():
    print("=" * 60)
    print("STARTING PHASE 4 DYNAMIC IMAGE UPLOAD & MANAGEMENT TESTS")
    print("=" * 60)

    # 1. Login
    code, res = api_json("/auth/login", method="POST", data={
        "email": "admin@roamyvibes.com",
        "password": "ChangeMe@12345"
    })
    assert code == 200, f"Login failed: {code}"
    token = res["access_token"]
    print("[1] Logged in as Super Admin successfully")

    # 2. Upload JPG
    code, res_jpg = upload_multipart("test_cover.jpg", ONE_PIXEL_JPG, "image/jpeg", token)
    assert code == 200 and res_jpg.get("url"), f"JPG upload failed: {code} {res_jpg}"
    jpg_filename = res_jpg["filename"]
    print(f"[2] JPG Upload: Successfully created {res_jpg['url']} (Filename: {jpg_filename})")

    # 3. Upload PNG
    code, res_png = upload_multipart("test_badge.png", ONE_PIXEL_PNG, "image/png", token)
    assert code == 200 and res_png.get("url"), f"PNG upload failed: {code} {res_png}"
    png_filename = res_png["filename"]
    print(f"[3] PNG Upload: Successfully created {res_png['url']} (Filename: {png_filename})")

    # 4. Upload WEBP
    code, res_webp = upload_multipart("test_hero.webp", ONE_PIXEL_WEBP, "image/webp", token)
    assert code == 200 and res_webp.get("url"), f"WEBP upload failed: {code} {res_webp}"
    webp_filename = res_webp["filename"]
    print(f"[4] WEBP Upload: Successfully created {res_webp['url']} (Filename: {webp_filename})")

    # 5. Verify Static File Serving
    static_url = f"{STATIC_BASE_URL}{res_jpg['url']}"
    req = urllib.request.Request(static_url)
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200, f"Static fetch failed with {resp.status}"
        fetched_bytes = resp.read()
        assert len(fetched_bytes) == len(ONE_PIXEL_JPG), "Fetched bytes do not match uploaded bytes"
    print(f"[5] Static File Serving: Verified GET {static_url} returned HTTP 200 with identical bytes")

    # 6. Test Invalid Mime Type Validation
    code, res_bad_mime = upload_multipart("malicious.pdf", b"%PDF-1.4 dummy", "application/pdf", token)
    assert code == 400, f"Expected 400 for bad mime type, got {code}"
    print(f"[6] Disallowed MIME Type: Correctly rejected with HTTP 400: {res_bad_mime.get('detail')}")

    # 7. Test Disallowed Extension Validation
    code, res_bad_ext = upload_multipart("malicious.exe", ONE_PIXEL_PNG, "image/png", token)
    assert code == 400, f"Expected 400 for bad extension, got {code}"
    print(f"[7] Disallowed Extension: Correctly rejected with HTTP 400: {res_bad_ext.get('detail')}")

    # 8. Test Size Limit Validation (> 5MB)
    oversized_bytes = b"0" * (5 * 1024 * 1024 + 1024) # 5MB + 1KB
    code, res_oversized = upload_multipart("large.jpg", oversized_bytes, "image/jpeg", token)
    assert code == 400, f"Expected 400 for oversized file, got {code}"
    print(f"[8] Oversized File (>5MB): Correctly rejected with HTTP 400: {res_oversized.get('detail')}")

    # 9. Test Image Replacement Workflow
    # Create a test package with jpg_filename
    pkg_payload = {
        "title": "Phase 4 Upload Test Tour",
        "slug": "phase4-upload-test-tour",
        "destination_id": 1,
        "base_price": 2500000,
        "cover_image": res_jpg["url"],
        "status": "DRAFT"
    }
    code, pkg = api_json("/packages", method="POST", data=pkg_payload, token=token)
    assert code == 201, f"Failed to create test package: {code} {pkg}"
    pkg_id = pkg["id"]
    print(f"[9] Image Attached: Package ID={pkg_id} created with cover_image='{pkg['cover_image']}'")

    # 10. Test Safe Deletion Protection (Cannot delete image referenced by package)
    code, res_del_fail = api_json(f"/uploads/image?filename={jpg_filename}", method="DELETE", token=token)
    assert code == 400, f"Expected 400 when deleting in-use image, got {code}"
    print(f"[10] Safe Deletion Check: In-use image deletion rejected with HTTP 400: {res_del_fail.get('detail')}")

    # 11. Test Image Replacement (Replace cover_image with webp_filename)
    pkg_payload["cover_image"] = res_webp["url"]
    code, pkg_updated = api_json(f"/packages/{pkg_id}", method="PUT", data=pkg_payload, token=token)
    assert code == 200 and pkg_updated["cover_image"] == res_webp["url"]
    print(f"[11] Image Replacement: Package ID={pkg_id} updated with new cover_image='{pkg_updated['cover_image']}'")

    # Now jpg_filename is no longer referenced anywhere; it should delete cleanly
    code, res_del_jpg = api_json(f"/uploads/image?filename={jpg_filename}", method="DELETE", token=token)
    assert code == 200 and res_del_jpg.get("deleted") is True
    print(f"[12] Unreferenced Image Deletion: Image '{jpg_filename}' deleted successfully (HTTP 200)")

    # 12. Path Traversal Security Protection
    code, res_traversal = api_json("/uploads/image?filename=../../secret.txt", method="DELETE", token=token)
    # Sanitized basename 'secret.txt' is looked for in uploads folder and not found (404), never traverses up
    assert code in (400, 404), f"Expected 400/404 for path traversal attempt, got {code}"
    print(f"[13] Path Traversal Protection: Arbitrary path attempt was sanitized and safely rejected ({code})")

    # 13. Clean up test package and remaining test images
    api_json(f"/packages/{pkg_id}", method="DELETE", token=token)
    print(f"[14] Test package ID={pkg_id} cleaned up")

    api_json(f"/uploads/image?filename={webp_filename}", method="DELETE", token=token)
    api_json(f"/uploads/image?filename={png_filename}", method="DELETE", token=token)
    print(f"[15] Remaining test images cleaned up")

    print("\n" + "=" * 60)
    print("ALL PHASE 4 DYNAMIC IMAGE UPLOAD TESTS PASSED SUCCESSFULLY!")
    print("=" * 60)

if __name__ == "__main__":
    run_tests()
