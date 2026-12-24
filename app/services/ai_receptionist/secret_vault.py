"""
Authenticated Credential Vault & Masking Helpers.
Uses standard Fernet (AES-128-CBC + HMAC-SHA256) when `cryptography` is installed,
and falls back to HKDF-SHA256 key-separated Encrypt-then-MAC (`enc:v2:`) when stdlib-only.
Supports backward-compatible decryption of `enc:fernet:`, `enc:v2:`, and legacy `enc:v1:`.
"""
import base64
import hashlib
import hmac
import os

try:
    from cryptography.fernet import Fernet, InvalidToken as _FernetInvalidToken
    HAS_CRYPTOGRAPHY = True
except ImportError:  # pragma: no cover - stdlib fallback path
    Fernet = None
    _FernetInvalidToken = Exception
    HAS_CRYPTOGRAPHY = False


def _hkdf_sha256(ikm: bytes, salt: bytes, info: bytes, length: int = 32) -> bytes:
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    okm = b""
    t = b""
    counter = 1
    while len(okm) < length:
        t = hmac.new(prk, t + info + bytes([counter]), hashlib.sha256).digest()
        okm += t
        counter += 1
    return okm[:length]


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = []
    counter = 0
    while sum(len(b) for b in blocks) < length:
        blocks.append(hmac.new(enc_key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest())
        counter += 1
    return b"".join(blocks)[:length]


def _derive_v2_keys(secret_key: str) -> tuple[bytes, bytes]:
    ikm = (secret_key or "fallback-dev-key").encode("utf-8")
    salt = b"roamy-vibes-ai-vault-v2"
    enc_key = _hkdf_sha256(ikm, salt, b"vault-enc-key", 32)
    mac_key = _hkdf_sha256(ikm, salt, b"vault-mac-key", 32)
    return enc_key, mac_key


def _get_fernet(secret_key: str):
    if not HAS_CRYPTOGRAPHY or Fernet is None:
        return None
    ikm = (secret_key or "fallback-dev-key").encode("utf-8")
    raw_key = _hkdf_sha256(ikm, b"roamy-vibes-fernet-v1", b"vault-fernet-key", 32)
    return Fernet(base64.urlsafe_b64encode(raw_key))


def encrypt_secret(plaintext: str, secret_key: str) -> str:
    fernet = _get_fernet(secret_key)
    if fernet is not None:
        token = fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
        return f"enc:fernet:{token}"

    raw = plaintext.encode("utf-8")
    enc_key, mac_key = _derive_v2_keys(secret_key)
    nonce = os.urandom(16)
    stream = _keystream(enc_key, nonce, len(raw))
    ciphertext = bytes(a ^ b for a, b in zip(raw, stream))
    tag = hmac.new(mac_key, b"v2:" + nonce + ciphertext, hashlib.sha256).digest()
    blob = nonce + tag + ciphertext
    return "enc:v2:" + base64.urlsafe_b64encode(blob).decode("ascii")


def _decrypt_with_single_key(token: str, secret_key: str) -> str | None:
    if token.startswith("enc:fernet:"):
        fernet = _get_fernet(secret_key)
        if fernet is None:
            return None
        try:
            return fernet.decrypt(token[11:].encode("ascii")).decode("utf-8")
        except Exception:
            return None

    if token.startswith("enc:v2:"):
        try:
            blob = base64.urlsafe_b64decode(token[7:].encode("ascii"))
            nonce, tag, ciphertext = blob[:16], blob[16:48], blob[48:]
            enc_key, mac_key = _derive_v2_keys(secret_key)
            expected_tag = hmac.new(mac_key, b"v2:" + nonce + ciphertext, hashlib.sha256).digest()
            if not hmac.compare_digest(tag, expected_tag):
                return None
            stream = _keystream(enc_key, nonce, len(ciphertext))
            return bytes(a ^ b for a, b in zip(ciphertext, stream)).decode("utf-8")
        except Exception:
            return None

    # Legacy enc:v1: compatibility for existing rows
    if token.startswith("enc:v1:"):
        try:
            blob = base64.urlsafe_b64decode(token[7:].encode("ascii"))
            nonce, tag, ciphertext = blob[:16], blob[16:48], blob[48:]
            legacy_key = hashlib.sha256((secret_key or "fallback-dev-key").encode("utf-8")).digest()
            expected_tag = hmac.new(legacy_key, nonce + ciphertext, hashlib.sha256).digest()
            if not hmac.compare_digest(tag, expected_tag):
                return None
            stream = _keystream(legacy_key, nonce, len(ciphertext))
            return bytes(a ^ b for a, b in zip(ciphertext, stream)).decode("utf-8")
        except Exception:
            return None

    return None


def decrypt_secret(
    token: str | None,
    secret_key: str,
    fallback_keys: list[str] | tuple[str, ...] | None = None,
) -> str | None:
    if not token:
        return None
    plaintext = _decrypt_with_single_key(token, secret_key)
    if plaintext is not None:
        return plaintext
    if fallback_keys:
        for old_key in fallback_keys:
            if not old_key:
                continue
            plaintext = _decrypt_with_single_key(token, old_key)
            if plaintext is not None:
                return plaintext
    return None


def rotate_secret_token(
    token: str | None,
    new_key: str,
    old_keys: list[str] | tuple[str, ...],
) -> str | None:
    """Safely re-encrypt an existing token under new_key; raises ValueError on failure."""
    if not token:
        return None
    plaintext = decrypt_secret(token, new_key, fallback_keys=old_keys)
    if plaintext is None:
        raise ValueError("Unable to decrypt existing credential with provided keys; aborting rotation.")
    return encrypt_secret(plaintext, new_key)


def mask_secret(plaintext: str | None) -> str | None:
    if not plaintext:
        return None
    cleaned = plaintext.strip()
    if not cleaned:
        return None
    if len(cleaned) <= 4:
        return "••••"
    return f"••••{cleaned[-4:]}"
