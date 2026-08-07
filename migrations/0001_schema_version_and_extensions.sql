-- 0001: the migration ledger, and the two extensions ADR-0017 ratified.
--
-- ADR-0012 ratified versioned SQL scripts plus a `schema_version` table, and
-- rejected a SQL toolkit. This file is therefore ordinary SQL a reviewer can
-- read, not a DSL that generates it.
--
-- APPEND-ONLY IN SPIRIT. Applying a migration INSERTs a row. Nothing here
-- updates or deletes a prior row, and the runner never issues one --
-- ARCHITECTURE.md 6.3's immutable append-only audit applied to the ledger that
-- records the schema's own history.
--
-- The checksum column is what makes an applied migration immutable: the runner
-- re-hashes every applied file on every run and refuses if one changed. A
-- silently edited applied migration is the same defect class as an import
-- contract reporting KEPT while enforcing nothing.

CREATE TABLE IF NOT EXISTS schema_version (
    version     text        PRIMARY KEY,
    checksum    text        NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE schema_version IS
    'Applied migrations. Append-only: ADR-0012. Never updated, never deleted.';
COMMENT ON COLUMN schema_version.checksum IS
    'SHA-256 of the migration file as applied. The runner refuses if it changes.';

-- ADR-0017. pgvector backs the embedding store; AGE is installed for Cypher
-- exploration and is explicitly NOT load-bearing -- the graph projection is SQL,
-- measured ~40x faster (0.95 ms vs 39.27 ms at 100x the scale).
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS age;
