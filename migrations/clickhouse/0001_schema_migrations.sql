-- 0001: the ClickHouse migration ledger. Nothing else.
--
-- ADR-0012 ratified versioned SQL scripts plus a version table for PostgreSQL,
-- and rejected a SQL toolkit. M-INFRA.1 applies that ratified pattern to the
-- second store, so this file is ordinary SQL a reviewer can read.
--
-- ONE MIGRATION, ONE OBJECT -- and this file is why the rule exists.
--
-- ClickHouse DDL is NOT transactional. A migration creating two objects and
-- failing on the second leaves the first behind, and no rollback is available.
-- The runner therefore records intent BEFORE applying, and refuses on the next
-- run if it finds a migration that started and never completed.
--
-- 0001 is the one migration whose intent cannot be recorded first, because the
-- table that would record it is the one being created. That asymmetry is
-- unavoidable, and it is the reason this file creates the ledger AND NOTHING
-- ELSE: a lone CREATE TABLE IF NOT EXISTS either ran or did not, so the case
-- the intent record exists to detect cannot arise here.
--
-- APPEND-ONLY BY SHAPE, because ClickHouse offers no other kind.
--
-- ARCHITECTURE.md 6.3 makes audit tables append-only. PostgreSQL's ledger is
-- append-only because the runner issues no UPDATE; ClickHouse's ALTER TABLE ...
-- UPDATE is an asynchronous rewrite rather than a row edit, so an update is
-- neither cheap nor immediate here either. State is carried in `phase` instead:
-- applying a migration INSERTs a `started` row and then a `completed` row, and
-- the current state of a version is max(phase) over its rows.
--
-- That read is a pure aggregation. It does not depend on background merges
-- having run, which is why this is a plain MergeTree and not a
-- ReplacingMergeTree -- a ReplacingMergeTree would give the right answer only
-- after a merge nobody scheduled, and "eventually correct" is not a property a
-- migration ledger may have.
--
-- The checksum column is what makes an applied migration immutable: the runner
-- re-hashes every applied file on every run and refuses if one changed.

CREATE TABLE IF NOT EXISTS schema_migrations
(
    -- The four-digit version. Not a primary key: a version has TWO rows.
    version     String,

    -- SHA-256 of the migration file as applied. The runner refuses if it moves.
    checksum    String,

    -- 0 = started, 1 = completed. Ordered so max(phase) is the current state
    -- without comparing timestamps -- two rows written inside the same
    -- millisecond still order correctly.
    phase       UInt8,

    -- The same fact in words, so the table reads without this comment.
    phase_name  String,

    -- When the row was written. For an operator reading a partial application,
    -- never for deciding which row wins.
    recorded_at DateTime64(3)
)
ENGINE = MergeTree
ORDER BY (version, phase);
