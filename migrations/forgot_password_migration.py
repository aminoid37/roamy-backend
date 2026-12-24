import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import create_engine, text
from app.config.settings import get_settings


def run_migration() -> None:
    """Create password_reset_otps table idempotently in MySQL."""
    engine = create_engine(get_settings().database_url)
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS password_reset_otps (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                email VARCHAR(255) NOT NULL,
                otp_hash VARCHAR(128) NOT NULL,
                otp_expires_at DATETIME NOT NULL,
                attempts INT NOT NULL DEFAULT 0,
                is_verified TINYINT(1) NOT NULL DEFAULT 0,
                verified_at DATETIME NULL,
                reset_token_hash VARCHAR(128) NULL,
                reset_token_expires_at DATETIME NULL,
                is_used TINYINT(1) NOT NULL DEFAULT 0,
                used_at DATETIME NULL,
                is_invalidated TINYINT(1) NOT NULL DEFAULT 0,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT fk_password_reset_otps_user
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                INDEX ix_password_reset_otps_user_id (user_id),
                INDEX ix_password_reset_otps_email (email),
                INDEX ix_password_reset_otps_otp_expires_at (otp_expires_at),
                INDEX ix_password_reset_otps_reset_token_hash (reset_token_hash),
                INDEX ix_password_reset_otps_created_at (created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
        """))
        conn.execute(text(
            "ALTER TABLE password_reset_otps CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;"
        ))
    print("Migration applied: password_reset_otps is ready.")


if __name__ == "__main__":
    run_migration()
