-- 0007: close the TRUNCATE hole in edgelog.kg_edge_events' append-only rule.
--
-- WHAT WAS WRONG WITH 0006, AND WHY THIS IS A NEW FILE RATHER THAN AN EDIT.
--
-- 0006 claimed append-only "enforced twice" -- REVOKE plus a BEFORE UPDATE OR
-- DELETE trigger -- and that claim was FALSE for one statement. A row-level
-- trigger does NOT fire on TRUNCATE, and TRUNCATE is neither an UPDATE nor a
-- DELETE, so it passed both guards. Measured at P12.C U1, not anticipated:
--
--     TRUNCATE edgelog.kg_edge_events;   -> TRUNCATE TABLE
--     SELECT count(*) FROM edgelog.kg_edge_events;  -> 0
--
-- The whole log, gone, past a guard that reported it was protected. That is the
-- project's most-repeated defect shape (GOVERNANCE.md 8.1) arriving in the
-- schema layer: a gate green while the thing it guards is reachable by another
-- route.
--
-- 0006 is applied and checksummed. ADR-0012's runner re-hashes every applied
-- migration on every run and refuses if one changed, and ADR-0032 states the
-- rule the refusal encodes: applied migrations are immutable, and a change goes
-- FORWARD as a new migration. Editing 0006 would have made the database
-- disagree with its own ledger -- the exact condition the checksum exists to
-- detect.
--
-- WHY NO OTHER TABLE IN THIS BATCH GETS THIS TREATMENT.
--
-- Only ADR-0041 specifies append-only. research_memory is bitemporal and its
-- corrections APPEND A NEW ROW AND CLOSE THE PRIOR tx_to (architecture.md 6.4),
-- which is an UPDATE by definition -- so an append-only trigger there would
-- refuse the table's own documented correction path. Applying this pattern
-- everywhere would be the mirror defect: a guard that blocks correct use.
--
-- THE BOUND, RESTATED HONESTLY. After this migration, UPDATE, DELETE and
-- TRUNCATE are all refused for every role including the owner. A superuser can
-- still ALTER TABLE ... DISABLE TRIGGER first. That is a deliberate and visible
-- act, not an accident. Accidental mutation is impossible; deliberate mutation
-- is loud. A stronger claim would not be true.

CREATE OR REPLACE FUNCTION edgelog.refuse_truncate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION
        'edgelog.kg_edge_events is append-only: TRUNCATE refused. A row-level '
        'trigger does not fire on TRUNCATE, which is why this statement-level '
        'one exists -- migration 0006 was observed losing the entire log to it. '
        'Edges are asserted and retracted, never removed (ADR-0041).'
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER kg_edge_events_refuses_truncate
    BEFORE TRUNCATE ON edgelog.kg_edge_events
    FOR EACH STATEMENT EXECUTE FUNCTION edgelog.refuse_truncate();

REVOKE TRUNCATE ON edgelog.kg_edge_events FROM PUBLIC;

COMMENT ON FUNCTION edgelog.refuse_truncate() IS
    'Statement-level TRUNCATE guard. Row-level triggers do not fire on '
    'TRUNCATE; 0006 was measured losing the whole log to it.';
