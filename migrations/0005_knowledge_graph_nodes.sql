-- 0005: knowledge_graph_nodes. ADR-0040, ratified 2026-08-27 (ADR-0042) AS
-- FILED.
--
-- The entities the as-of projection resolves against. ADR-0017 settled that the
-- projection itself is SQL and that Apache AGE is installed for Cypher
-- exploration and is NOT LOAD-BEARING -- a recursive CTE measured 0.95 ms at
-- 100k nodes / 1M edges against AGE's 39.27 ms at one hundredth that scale.
-- This is therefore an ordinary PostgreSQL table, not an AGE graph object.
--
-- 6.4 types props as "JSONB (agtype)". agtype is AGE's own type and is not
-- available to a plain table; jsonb is what the column can be, and the GIN index
-- 6.4 asks for works on it. Recorded rather than silently substituted.
--
-- THE THREE RESOLUTION KEYS ARE PARTIAL-INDEXED, per 6.4's "btree each
-- (partial, NOT NULL)". A company has a FIGI, a macro indicator does not, and a
-- partial index over the non-null rows is both smaller and the only form under
-- which uniqueness could later be asserted per key without excluding every node
-- that legitimately lacks one.

CREATE TABLE IF NOT EXISTS knowledge_graph_nodes (
    node_id     bigint      PRIMARY KEY,
    node_type   text        NOT NULL,

    figi        text,
    lei         text,
    cik         text,

    props       jsonb       NOT NULL DEFAULT '{}'::jsonb,

    valid_from  timestamptz NOT NULL,
    valid_to    timestamptz,
    tx_from     timestamptz NOT NULL,
    tx_to       timestamptz,

    CONSTRAINT kg_nodes_type_is_known CHECK (
        node_type IN (
            'company',
            'sector',
            'commodity',
            'currency',
            'rate',
            'macro_indicator',
            'news_event'
        )
    ),
    CONSTRAINT kg_nodes_valid_interval_is_ordered CHECK (
        valid_to IS NULL OR valid_to >= valid_from
    ),
    CONSTRAINT kg_nodes_tx_interval_is_ordered CHECK (
        tx_to IS NULL OR tx_to >= tx_from
    )
);

CREATE INDEX IF NOT EXISTS kg_nodes_node_type_idx
    ON knowledge_graph_nodes (node_type);
CREATE INDEX IF NOT EXISTS kg_nodes_figi_idx
    ON knowledge_graph_nodes (figi) WHERE figi IS NOT NULL;
CREATE INDEX IF NOT EXISTS kg_nodes_lei_idx
    ON knowledge_graph_nodes (lei) WHERE lei IS NOT NULL;
CREATE INDEX IF NOT EXISTS kg_nodes_cik_idx
    ON knowledge_graph_nodes (cik) WHERE cik IS NOT NULL;
CREATE INDEX IF NOT EXISTS kg_nodes_valid_from_idx
    ON knowledge_graph_nodes (valid_from);
CREATE INDEX IF NOT EXISTS kg_nodes_tx_from_idx
    ON knowledge_graph_nodes (tx_from);
CREATE INDEX IF NOT EXISTS kg_nodes_props_idx
    ON knowledge_graph_nodes USING gin (props);

COMMENT ON TABLE knowledge_graph_nodes IS
    'KG entities (ADR-0040). Bitemporal. AGE holds only the as-of '
    'materialisation and is not load-bearing (ADR-0017).';
COMMENT ON COLUMN knowledge_graph_nodes.props IS
    'architecture.md 6.4 types this "JSONB (agtype)"; agtype is unavailable to a '
    'plain table, so jsonb is used and the GIN index applies unchanged.';
