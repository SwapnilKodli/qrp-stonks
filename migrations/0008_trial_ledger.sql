-- 0008: trial_ledger -- the per-trial hash-chained table a study's search
-- effort survives its own process in.
--
-- ADR-0046, ratified 2026-08-31 AS FILED. The eight columns are ADR-0032's,
-- unchanged in type, meaning or order; only the NAME differs, which is what
-- ADR-0043's option (b) means.
--
-- WHAT THIS IS NOT. It is not architecture.md 6.4's validation_history. That
-- table -- thirteen columns, PK validation_id, one row per validation,
-- trial_count as a scalar -- STANDS UNREDEFINED AND UNBUILT. It is the
-- governance gate's spine that 18.2 makes the first step of the only legal
-- Research -> Production path, and nothing here implements it. ADR-0043 found
-- that one name covered two tables with NOT ONE COLUMN IN COMMON; the Founder
-- split them rather than merging or renaming 6.4's.
--
-- THE COUNT IS DERIVED FROM ROWS AND THERE IS NO trial_count COLUMN.
-- skill.md 18's anti-pattern is "counting only the trials in the final
-- experiment while ignoring the hundreds the adaptive loop silently ran". A
-- caller who can WRITE the number can write a flattering one, and the
-- flattering one is not a lie anybody has to tell out loud -- it is the number
-- that felt like the real experiment. A stored count is that affordance in a
-- column, so there is no column.
--
-- sharpe IS numeric, NOT double precision. ADR-0032's words: the platform's
-- arithmetic is exact and a float column would SILENTLY ROUND WHAT THE DIGEST
-- COVERS. A rounded sharpe re-hashes to a different digest, so a float column
-- would break the chain on read-back and blame the data.
--
-- recorded_at IS OUTSIDE THE DIGEST. The digest must be reproducible and a
-- clock is not. It is here so an auditor can see when a row landed, and it
-- deliberately contributes nothing to the hash.
--
-- APPEND-ONLY, ENFORCED THREE WAYS, AND HONESTLY BOUNDED.
--
-- 0006 claimed append-only "enforced twice" -- REVOKE plus a BEFORE UPDATE OR
-- DELETE trigger -- and that claim was FALSE for one statement: a row-level
-- trigger does not fire on TRUNCATE, and TRUNCATE is neither an UPDATE nor a
-- DELETE, so it passed both guards and emptied the whole Tier 4 edge log.
-- Migration 0007 fixed it forward. THAT LESSON IS APPLIED HERE FROM LINE ONE
-- rather than discovered a second time.
--
--   REVOKE            stops every role that is not the table owner. It does not
--                     stop the owner, who can re-grant.
--   ROW TRIGGER       refuses UPDATE and DELETE for EVERY role, owner included.
--   STATEMENT TRIGGER refuses TRUNCATE for every role, which the row-level one
--                     structurally cannot do.
--
-- THE BOUND, STATED HONESTLY. A superuser can still ALTER TABLE ... DISABLE
-- TRIGGER first. That is a deliberate and visible act, not an accident.
-- Accidental mutation is impossible; deliberate mutation is loud. A stronger
-- claim would not be true.
--
-- WHAT THE CHAIN DOES NOT GIVE, AND PERSISTENCE DOES NOT ADD.
-- Detected: amending a row, deleting one from the middle, reordering, splicing
-- two studies. NOT detected: truncating the TAIL. A prefix of a valid chain is
-- a valid chain, and no hash can tell that five hundred were run. Writing the
-- rows to a database makes the SURVIVING rows durable, not the MISSING ones
-- visible.

CREATE TABLE IF NOT EXISTS trial_ledger (
    -- ADR-0046's eight columns, in the order the record lists them.
    study_id         uuid        NOT NULL,
    sequence         integer     NOT NULL,

    configuration    text        NOT NULL,
    sharpe           numeric     NOT NULL,
    observations     integer     NOT NULL,
    events_delivered integer     NOT NULL,
    digest           char(64)    NOT NULL,

    -- Not part of the digest. See the header.
    recorded_at      timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT trial_ledger_pkey PRIMARY KEY (study_id, sequence),

    -- The chain starts at zero and never goes backwards. ADR-0046: "A row is
    -- inserted at sequence = max(sequence) + 1 for its study_id."
    CONSTRAINT trial_ledger_sequence_is_non_negative CHECK (sequence >= 0),

    -- A trial nobody can identify cannot be reproduced, and an unnamed one is
    -- how two different searches become one row.
    CONSTRAINT trial_ledger_configuration_is_named CHECK (
        length(btrim(configuration)) > 0
    ),

    -- A Sharpe over fewer than two observations divides by T - 1 = 0. The
    -- in-memory NetReturnSeries already refuses it; the table refuses it too,
    -- so a row cannot record a ratio that could not have been computed.
    CONSTRAINT trial_ledger_observations_admit_a_second_moment CHECK (
        observations >= 2
    ),

    -- The provenance stamp. Zero events delivered means no event-driven run
    -- produced this, which is what the seam exists to make impossible.
    CONSTRAINT trial_ledger_events_delivered_is_positive CHECK (
        events_delivered > 0
    ),

    -- SHA-256, lower-case hex. Pinned so a truncated or upper-cased digest is
    -- refused at insert rather than failing verification later and looking like
    -- tampering.
    CONSTRAINT trial_ledger_digest_is_sha256_hex CHECK (
        digest ~ '^[0-9a-f]{64}$'
    )
);

-- Reading a study back is the only read this table has, and it is always
-- ordered by sequence -- the primary key already serves it. No second index is
-- added: an index nothing queries is write amplification on an append-only
-- table, which is the same reasoning 0006 used to choose BRIN over btree.

COMMENT ON TABLE trial_ledger IS
    'ADR-0046. One row per trial evaluated, hash-chained. The trial count is '
    'DERIVED from the row count -- there is deliberately no trial_count column. '
    'NOT architecture.md 6.4 validation_history, which is a different table '
    'with no column in common and stands unbuilt.';

COMMENT ON COLUMN trial_ledger.sharpe IS
    'numeric, never double precision: a float would silently round what the '
    'digest covers, breaking the chain on read-back.';

COMMENT ON COLUMN trial_ledger.recorded_at IS
    'Outside the digest. The digest must be reproducible and a clock is not.';


-- --- immutability, three ways ------------------------------------------------

CREATE OR REPLACE FUNCTION refuse_trial_ledger_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION
        'trial_ledger is append-only: % refused. A study whose recorded trials '
        'were edited is not the study that ran, so there is no correction path '
        '-- a trial recorded wrongly is superseded by a NEW study (ADR-0046). '
        'Amending a row would also break every digest after it.',
        TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER trial_ledger_refuses_update_and_delete
    BEFORE UPDATE OR DELETE ON trial_ledger
    FOR EACH ROW EXECUTE FUNCTION refuse_trial_ledger_mutation();


CREATE OR REPLACE FUNCTION refuse_trial_ledger_truncate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION
        'trial_ledger is append-only: TRUNCATE refused. A row-level trigger '
        'does not fire on TRUNCATE, which is why this statement-level one '
        'exists -- migration 0006 was measured losing an entire Tier 4 log to '
        'exactly this gap. Emptying the ledger would reset every trial count '
        'the Deflated Sharpe and PBO deflate by, silently.'
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER trial_ledger_refuses_truncate
    BEFORE TRUNCATE ON trial_ledger
    FOR EACH STATEMENT EXECUTE FUNCTION refuse_trial_ledger_truncate();


REVOKE UPDATE, DELETE, TRUNCATE ON trial_ledger FROM PUBLIC;

COMMENT ON FUNCTION refuse_trial_ledger_mutation() IS
    'Row-level UPDATE/DELETE guard. Refuses for every role including the owner.';

COMMENT ON FUNCTION refuse_trial_ledger_truncate() IS
    'Statement-level TRUNCATE guard. Row-level triggers do not fire on '
    'TRUNCATE; 0006 was measured losing a whole log to it.';
