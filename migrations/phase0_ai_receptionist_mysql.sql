-- Phase 0: AI Receptionist Integration Foundation MySQL Schema
-- Execute manually if not relying on SQLAlchemy Base.metadata.create_all() at startup.

CREATE TABLE IF NOT EXISTS ai_receptionist_integrations (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    provider_name VARCHAR(60) NOT NULL DEFAULT 'callzen',
    enabled TINYINT(1) NOT NULL DEFAULT 0,
    api_base_url VARCHAR(500) NULL,
    auth_type VARCHAR(40) NOT NULL DEFAULT 'unconfigured',
    api_credentials_encrypted TEXT NULL,
    api_credentials_hint VARCHAR(32) NULL,
    webhook_callback_path VARCHAR(255) NOT NULL DEFAULT '/api/v1/ai-receptionist/webhook/callzen',
    webhook_secret_encrypted TEXT NULL,
    webhook_secret_hint VARCHAR(32) NULL,
    voice_protocol VARCHAR(60) NOT NULL DEFAULT 'unconfigured',
    connection_status VARCHAR(40) NOT NULL DEFAULT 'NOT_CONFIGURED',
    last_successful_connection_at DATETIME NULL,
    last_error TEXT NULL,
    updated_by_user_id INT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_ai_integrations_provider (provider_name),
    CONSTRAINT fk_ai_integrations_user FOREIGN KEY (updated_by_user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ai_receptionist_sessions (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    session_token VARCHAR(80) NOT NULL,
    provider_name VARCHAR(60) NOT NULL DEFAULT 'callzen',
    external_session_id VARCHAR(120) NULL,
    channel VARCHAR(30) NOT NULL DEFAULT 'web',
    customer_user_id INT NULL,
    status VARCHAR(40) NOT NULL DEFAULT 'LOCAL_FOUNDATION',
    metadata_json JSON NOT NULL,
    started_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ended_at DATETIME NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_ai_sessions_token (session_token),
    KEY ix_ai_sessions_provider (provider_name),
    KEY ix_ai_sessions_external (external_session_id),
    KEY ix_ai_sessions_status (status),
    CONSTRAINT fk_ai_sessions_customer FOREIGN KEY (customer_user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ai_receptionist_webhook_events (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    provider_name VARCHAR(60) NOT NULL DEFAULT 'callzen',
    external_event_id VARCHAR(120) NULL,
    event_type VARCHAR(100) NOT NULL DEFAULT 'UNSPECIFIED',
    signature_verified TINYINT(1) NOT NULL DEFAULT 0,
    processing_status VARCHAR(40) NOT NULL DEFAULT 'REJECTED_UNCONFIGURED',
    error_message TEXT NULL,
    payload_summary JSON NOT NULL,
    received_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_ai_webhooks_provider_event_id (provider_name, external_event_id),
    KEY ix_ai_webhooks_provider (provider_name),
    KEY ix_ai_webhooks_ext_id (external_event_id),
    KEY ix_ai_webhooks_received (received_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
