# AI Receptionist Secret Vault: Key Rotation & Recovery Procedure

## 1. Encryption Architecture
- **Active Format (`enc:fernet:`)**: Standard `cryptography.fernet.Fernet` (AES-128-CBC + HMAC-SHA256), derived via HKDF-SHA256 from `SECRET_KEY`.
- **Legacy Read Compatibility**: `decrypt_secret()` retains backward-compatible decryption for `enc:fernet:`, `enc:v2:` (HKDF-SHA256 Encrypt-then-MAC), and `enc:v1:`.
- **Zero-Downtime Fallback (`PREVIOUS_SECRET_KEYS`)**: Comma-separated old keys in `backend/.env` allow `decrypt_secret(..., fallback_keys=settings.previous_secret_key_list)` to read existing rows during rotation.

## 2. Generating a Production `SECRET_KEY`
Never commit `backend/.env` or use the placeholder key. Generate a 64-character secret locally:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
In `ENVIRONMENT=production` (or `prod` / `staging`), `Settings` rejects missing, placeholder, or `< 32`-character `SECRET_KEY` values on startup.

## 3. Safe Key Rotation Procedure (Non-Destructive)
1. **Back up the database and current `SECRET_KEY`** before making any change:
   ```bash
   mysqldump -u roamy_app -p roamy_vibes ai_receptionist_integrations > ai_integrations_backup.sql
   ```
   Store the previous `SECRET_KEY` in your password manager / secret vault.
2. **Generate a new `SECRET_KEY`** (`secrets.token_urlsafe(48)`).
3. **Update `backend/.env`** so both keys are active during transition:
   - Set `SECRET_KEY=<new_key>`
   - Set `PREVIOUS_SECRET_KEYS=<old_key>` (append comma-separated if rotating multiple times).
4. **Restart the backend** and verify health. Existing rows remain decryptable via `PREVIOUS_SECRET_KEYS`, and any newly saved credentials are encrypted with `enc:fernet:` under `<new_key>`.
5. **Re-encrypt existing rows non-destructively** using `rotate_secret_token(token, new_key, old_keys)` inside a single database transaction:
   - `rotate_secret_token()` decrypts first and raises `ValueError` if decryption fails, preventing `None` or corrupted values from overwriting existing ciphertext.
   - Commit only after all rows succeed; rollback immediately on any error.
6. **Verify & clean up**: Confirm decryption succeeds with `PREVIOUS_SECRET_KEYS=""` before removing the old key from `backend/.env`.

## 4. Backup & Recovery
- Always retain encrypted MySQL backups alongside the corresponding `SECRET_KEY` version in an external secret manager (never in Git).
- If a rotation fails mid-way, restore `ai_integrations_backup.sql` and revert `SECRET_KEY` in `backend/.env`.
