-- 0002: research_memory -- the anti-forgetting store. ADR-0037, ratified
-- 2026-08-27 (ADR-0042), as filed: architecture.md 6.4's specification with none
-- of the record's variants selected.
--
-- WHY THIS TABLE EXISTS AT ALL. skill.md 22 and architecture.md 22 name the
-- failure by its name: CATASTROPHIC FORGETTING. Since M12.A the evaluation plane
-- has computed a retirement reason every session and dropped it, and since M12.B
-- the decay detector has produced proposals with nowhere to put them. A negative
-- result that is not recorded is one that can be paid for twice.
--
-- BITEMPORAL, AND THE REASON IT IS NOT ONE PAIR OF TIMESTAMPS. valid_from/to is
-- when the claim was true IN THE WORLD; tx_from/to is when the platform recorded
-- it. Corrections append a new row and close the prior tx_to -- they never edit,
-- because a memory whose rows were edited cannot answer "what did we believe on
-- this date?", which is the only question an as-of read asks.
--
-- CLAUDE.md's standing invariant: NO "LATEST" READ EXISTS. Every read carries an
-- asof, and asof identical to decision_ts. Nothing in this file provides a
-- current-row view, and that omission is deliberate rather than pending.

CREATE TABLE IF NOT EXISTS research_memory (
    memory_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    -- 6.4's five kinds, as a CHECK rather than a comment. Two of them --
    -- negative_result and retired_strategy -- are the ones skill.md 22 exists
    -- for, and the constraint below makes their reason mandatory.
    kind            text        NOT NULL,

    -- 6.4's Rationale column reads "FK to security master / KG node". Those are
    -- two different tables and the security master does not exist, so the
    -- specification is the TYPE and the INDEX, which is what is implemented. No
    -- foreign key is invented here; see docs/research_memory.md.
    subject_entity  bigint,

    statement       jsonb       NOT NULL,
    confidence      double precision,
    evidence_refs   bigint[]    NOT NULL DEFAULT '{}',

    -- pgvector, per ADR-0017 and architecture.md 22.8: chosen over a dedicated
    -- vector database because at expected corpus size the coupling to relational
    -- evidence and single-transaction consistency outweigh a separate service.
    -- Revisit trigger is stated in 22.8: ~10M vectors, or vector queries
    -- dominating the workload.
    embedding       vector(1024),

    valid_from      timestamptz NOT NULL,
    valid_to        timestamptz,
    tx_from         timestamptz NOT NULL,
    tx_to           timestamptz,

    retired_reason  text,

    CONSTRAINT research_memory_kind_is_known CHECK (
        kind IN (
            'relationship',
            'pattern',
            'macro_event',
            'negative_result',
            'retired_strategy'
        )
    ),

    -- 6.4: retired_reason is "mandatory for retired strategies/negatives".
    -- Expressed as a constraint rather than trusted to the writer: a retired
    -- strategy with no recorded reason is exactly the row that makes the store
    -- worse than empty, because it forecloses a line of research while saying
    -- nothing about why.
    CONSTRAINT research_memory_retirement_carries_its_reason CHECK (
        kind NOT IN ('negative_result', 'retired_strategy')
        OR (retired_reason IS NOT NULL AND btrim(retired_reason) <> '')
    ),

    -- An interval that closes before it opens is not a correction, it is a bug
    -- that makes every as-of read after it wrong.
    CONSTRAINT research_memory_valid_interval_is_ordered CHECK (
        valid_to IS NULL OR valid_to >= valid_from
    ),
    CONSTRAINT research_memory_tx_interval_is_ordered CHECK (
        tx_to IS NULL OR tx_to >= tx_from
    )
);

-- 6.4's indexes, each with the query it serves.
CREATE INDEX IF NOT EXISTS research_memory_kind_idx
    ON research_memory (kind);
CREATE INDEX IF NOT EXISTS research_memory_subject_entity_idx
    ON research_memory (subject_entity);
CREATE INDEX IF NOT EXISTS research_memory_valid_from_idx
    ON research_memory (valid_from);
CREATE INDEX IF NOT EXISTS research_memory_tx_from_idx
    ON research_memory (tx_from);

-- GIN on both: hypothesis generation asks "what do we already believe about X?"
-- (containment over statement) and "which experiments touched Y?" (&& overlap
-- over evidence_refs). Both are the queries GIN accelerates and btree cannot.
CREATE INDEX IF NOT EXISTS research_memory_statement_idx
    ON research_memory USING gin (statement);
CREATE INDEX IF NOT EXISTS research_memory_evidence_refs_idx
    ON research_memory USING gin (evidence_refs);

-- HNSW per 22.8: semantic dedup of hypotheses is what prevents re-running a
-- falsified experiment.
CREATE INDEX IF NOT EXISTS research_memory_embedding_idx
    ON research_memory USING hnsw (embedding vector_cosine_ops);

COMMENT ON TABLE research_memory IS
    'Anti-forgetting store (ADR-0037, skill.md 22). Bitemporal; corrections '
    'append and close tx_to. Every read takes an asof -- no latest view exists.';
COMMENT ON COLUMN research_memory.retired_reason IS
    'Mandatory for negative_result and retired_strategy, enforced by CHECK.';
COMMENT ON COLUMN research_memory.subject_entity IS
    'architecture.md 6.4 names two possible referents and one does not exist; '
    'no foreign key is asserted here.';
