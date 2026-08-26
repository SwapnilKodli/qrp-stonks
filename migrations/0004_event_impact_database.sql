-- 0004: event_impact_database. ADR-0039, ratified 2026-08-27 (ADR-0042) AS
-- FILED, which means it stands at Tier 3 -- the record's option (a), which
-- would have raised it to Tier 4, was not taken.
--
-- available_ts IS A LEAKAGE GUARD, NOT A BOOKKEEPING FIELD. architecture.md 6.4
-- calls it dissemination-time and distinguishes it from event_ts (world-time).
-- An earnings release has a period of report and a moment it became public, and
-- a feature computed from the former is a feature that knew the future. The
-- column is NOT NULL WITH NO DEFAULT for that reason: a default of now(), or of
-- event_ts, would silently make every historical row claim it was knowable when
-- it happened.
--
-- No CHECK relates the two timestamps. available_ts may legitimately precede
-- event_ts -- a scheduled dividend is knowable before it occurs -- and a
-- constraint asserting an order would refuse correct data while proving nothing
-- about the incorrect kind.

CREATE TABLE IF NOT EXISTS event_impact_database (
    event_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_type      text        NOT NULL,
    entity_id       bigint      NOT NULL,
    event_ts        timestamptz NOT NULL,
    available_ts    timestamptz NOT NULL,
    observed_impact jsonb       NOT NULL,
    evidence_refs   bigint[]    NOT NULL DEFAULT '{}',

    CONSTRAINT event_impact_type_is_known CHECK (
        event_type IN (
            'earnings',
            'guidance',
            'cb_decision',
            'macro_release',
            'analyst_change',
            'insider_txn'
        )
    )
);

CREATE INDEX IF NOT EXISTS event_impact_event_type_idx
    ON event_impact_database (event_type);
CREATE INDEX IF NOT EXISTS event_impact_entity_id_idx
    ON event_impact_database (entity_id);
CREATE INDEX IF NOT EXISTS event_impact_event_ts_idx
    ON event_impact_database (event_ts);
CREATE INDEX IF NOT EXISTS event_impact_available_ts_idx
    ON event_impact_database (available_ts);

-- GIN: "measured EV/IC contribution by horizon" is a containment query over the
-- payload, and "which experiments support this?" is && overlap over the array.
CREATE INDEX IF NOT EXISTS event_impact_observed_impact_idx
    ON event_impact_database USING gin (observed_impact);
CREATE INDEX IF NOT EXISTS event_impact_evidence_refs_idx
    ON event_impact_database USING gin (evidence_refs);

COMMENT ON TABLE event_impact_database IS
    'Curated event impacts (ADR-0039). Read only with an asof resolving against '
    'available_ts.';
COMMENT ON COLUMN event_impact_database.available_ts IS
    'Dissemination time -- when the platform COULD have known. NOT NULL with no '
    'default: a default would make every row claim it was knowable when it '
    'happened, which is look-ahead (architecture.md 6.4, 20).';
