-- Migration 003: Phase 4 - integrations.
--
-- Four tables, all derived bookkeeping rather than content:
--   integrations       which providers are connected on this machine
--   external_mappings  local item <-> Notion/Google resource, both directions
--   sync_jobs          one row per import or export, with its state
--   sync_logs          readable history and errors for those jobs
--
-- No credential is ever stored here. Tokens live outside the Vault in the
-- Fono data directory or in the environment; see core/integration_credentials.py.

CREATE TABLE integrations (
    provider       TEXT PRIMARY KEY CHECK (provider IN ('notion', 'google_sheets')),
    status         TEXT NOT NULL DEFAULT 'unconfigured'
                   CHECK (status IN ('unconfigured', 'configured', 'invalid', 'connected')),
    account_label  TEXT,
    credential_source TEXT,
    last_checked_at TEXT,
    last_error     TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE external_mappings (
    id                TEXT PRIMARY KEY,
    provider          TEXT NOT NULL,
    external_type     TEXT NOT NULL
                      CHECK (external_type IN ('page', 'database', 'spreadsheet', 'sheet', 'file')),
    external_id       TEXT NOT NULL,
    local_item_id     TEXT REFERENCES items(id) ON DELETE SET NULL,
    parent_external_id TEXT,
    label             TEXT,
    last_imported_at  TEXT,
    last_exported_at  TEXT,
    remote_edited_at  TEXT,
    local_version     TEXT,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    UNIQUE (provider, external_type, external_id)
);

CREATE INDEX idx_external_mappings_local
    ON external_mappings (provider, local_item_id);

CREATE TABLE sync_jobs (
    id             TEXT PRIMARY KEY,
    provider       TEXT NOT NULL,
    direction      TEXT NOT NULL CHECK (direction IN ('import', 'export')),
    kind           TEXT NOT NULL,
    status         TEXT NOT NULL
                   CHECK (status IN ('queued', 'running', 'succeeded', 'partial', 'failed')),
    local_item_id  TEXT,
    external_id    TEXT,
    summary        TEXT,
    detail         TEXT,
    backup_path    TEXT,
    warnings       INTEGER NOT NULL DEFAULT 0,
    started_at     TEXT,
    finished_at    TEXT,
    created_at     TEXT NOT NULL
);

CREATE INDEX idx_sync_jobs_created ON sync_jobs (created_at DESC);
CREATE INDEX idx_sync_jobs_local ON sync_jobs (provider, local_item_id);

CREATE TABLE sync_logs (
    id         TEXT PRIMARY KEY,
    job_id     TEXT REFERENCES sync_jobs(id) ON DELETE CASCADE,
    provider   TEXT,
    level      TEXT NOT NULL CHECK (level IN ('info', 'warning', 'error')),
    message    TEXT NOT NULL,
    detail     TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX idx_sync_logs_job ON sync_logs (job_id, created_at);
