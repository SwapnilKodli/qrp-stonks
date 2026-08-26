-- 0006: edgelog.kg_edge_events -- the bitemporal source of truth, and the
-- surface architecture.md 20 says look-ahead enters the graph through.
--
-- ADR-0041, ratified 2026-08-27 (ADR-0042) AS FILED. It is the only TIER 4
-- record in the batch, and 6.4 states the reason in its own words:
--
--     available_ts is mandatory and distinct from event_ts -- a supply-chain
--     edge disclosed in a 10-K becomes knowable only at the filing's
--     dissemination time, not its period-of-report. Backtests query the AGE
--     projection materialized asof available_ts <= decision_ts; OTHERWISE
--     LOOK-AHEAD ENTERS THROUGH THE GRAPH.
--
-- OPTION (c) WAS NOT TAKEN. ADR-0041 offered routing the available_ts write
-- through qrp/knowability, so the look-ahead surface would share the guard the
-- rest of the platform uses. Ratified as filed means it does not. What this file
-- can do instead is refuse the two shapes that make the mistake silent:
--
--   * available_ts is NOT NULL WITH NO DEFAULT. A default of now() would make
--     every backfilled row claim it was knowable at load time; a default of
--     event_ts would erase the distinction the column exists to carry. Both
--     are silent in every backtest that reads the projection.
--   * No CHECK relates available_ts to event_ts. available_ts may legitimately
--     precede event_ts -- a scheduled index reconstitution is knowable before
--     it takes effect -- so an ordering constraint would refuse correct data
--     while proving nothing about the incorrect kind.
--
-- The remaining correctness of available_ts is a property of the WRITER, not of
-- this table. Stated plainly because option (c) was the mechanism that would
-- have changed that, and it was not selected.
--
-- APPEND-ONLY, ENFORCED TWICE AND HONESTLY BOUNDED.
--
-- ADR-0032 specifies the pattern: UPDATE and DELETE revoked AND refused by a
-- trigger, "so immutability is a property of the database rather than of the
-- code that talks to it". Both are applied here.
--
-- What each actually buys, without overclaiming:
--   REVOKE   stops every role that is not the table owner. It does not stop the
--            owner, who can re-grant.
--   TRIGGER  refuses UPDATE and DELETE for EVERY role, owner included.
--
-- Neither stops a superuser from running ALTER TABLE ... DISABLE TRIGGER first.
-- That is a deliberate, visible act rather than an accident, and it is the
-- honest bound: this makes accidental mutation impossible and deliberate
-- mutation loud. A stronger claim would not be true.
--
-- Edges are ASSERTED AND RETRACTED, NEVER DELETED -- that is what the `op`
-- column is for. A retraction is a new row, so the log stays replayable and
-- "what did the graph look like on this date?" remains answerable.

CREATE SCHEMA IF NOT EXISTS edgelog;

CREATE TABLE IF NOT EXISTS edgelog.kg_edge_events (
    event_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    src_node_id  bigint      NOT NULL,
    dst_node_id  bigint      NOT NULL,

    edge_type    text        NOT NULL,
    op           text        NOT NULL,
    weight       double precision,
    source       text        NOT NULL,

    -- valid-time: when the relationship became true in the world.
    event_ts     timestamptz NOT NULL,
    -- leakage guard: when the platform could have known it. See the header.
    available_ts timestamptz NOT NULL,
    -- transaction-time: when this row was recorded.
    tx_ts        timestamptz NOT NULL,

    CONSTRAINT kg_edge_type_is_known CHECK (
        edge_type IN (
            'supplier',
            'customer',
            'competitor',
            'partner',
            'owns',
            'indexed_in',
            'exposed_to'
        )
    ),
    CONSTRAINT kg_edge_op_is_assert_or_retract CHECK (
        op IN ('assert', 'retract')
    ),
    CONSTRAINT kg_edge_source_is_known CHECK (
        source IN (
            'factset_revere',
            'bloomberg_splc',
            'edgar',
            'derived'
        )
    )
);

CREATE INDEX IF NOT EXISTS kg_edge_src_node_id_idx
    ON edgelog.kg_edge_events (src_node_id);
CREATE INDEX IF NOT EXISTS kg_edge_dst_node_id_idx
    ON edgelog.kg_edge_events (dst_node_id);
CREATE INDEX IF NOT EXISTS kg_edge_edge_type_idx
    ON edgelog.kg_edge_events (edge_type);
CREATE INDEX IF NOT EXISTS kg_edge_source_idx
    ON edgelog.kg_edge_events (source);

-- BRIN on all three timestamps, per 6.4: the log is append-mostly and
-- time-correlated, so BRIN gives near-free range pruning for as-of
-- reconstruction without the write amplification a btree would add to a table
-- that is only ever appended to.
CREATE INDEX IF NOT EXISTS kg_edge_event_ts_brin
    ON edgelog.kg_edge_events USING brin (event_ts);
CREATE INDEX IF NOT EXISTS kg_edge_available_ts_brin
    ON edgelog.kg_edge_events USING brin (available_ts);
CREATE INDEX IF NOT EXISTS kg_edge_tx_ts_brin
    ON edgelog.kg_edge_events USING brin (tx_ts);

-- --- append-only enforcement -----------------------------------------------

CREATE OR REPLACE FUNCTION edgelog.refuse_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION
        'edgelog.kg_edge_events is append-only: % refused. Edges are asserted '
        'and retracted, never deleted -- insert a row with op = ''retract'' '
        'instead. A log whose rows were edited cannot answer what the graph '
        'looked like on a past date, which is the only question an as-of read '
        'asks (ADR-0041, architecture.md 6.4 and 20).',
        TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER kg_edge_events_is_append_only
    BEFORE UPDATE OR DELETE ON edgelog.kg_edge_events
    FOR EACH ROW EXECUTE FUNCTION edgelog.refuse_mutation();

REVOKE UPDATE, DELETE ON edgelog.kg_edge_events FROM PUBLIC;

COMMENT ON TABLE edgelog.kg_edge_events IS
    'Append-only bitemporal edge log (ADR-0041, Tier 4). UPDATE and DELETE are '
    'revoked AND refused by trigger. AGE holds only the as-of materialisation; '
    'this log is authoritative and replayable.';
COMMENT ON COLUMN edgelog.kg_edge_events.available_ts IS
    'When the platform COULD have known. NOT NULL with no default: a default of '
    'now() or of event_ts would admit look-ahead through the graph, silently, '
    'in every backtest reading the projection (architecture.md 20).';
COMMENT ON COLUMN edgelog.kg_edge_events.op IS
    'assert | retract. Edges are never deleted; a retraction is a new row.';
