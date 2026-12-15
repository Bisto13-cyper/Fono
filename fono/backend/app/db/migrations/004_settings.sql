-- Migration 004: a small key/value store for choices the user makes once.
--
-- First use: the Notion parent page and the Google spreadsheet a user picked
-- last, so the next import starts where the last one ended instead of at the
-- root. Nothing secret is ever stored here.

CREATE TABLE settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
