-- 0003: research_queue -- the pre-committed trial budget, and the queue nothing
-- may bypass. ADR-0038, ratified 2026-08-27 (ADR-0042) AS FILED.
--
-- OPTION (b) WAS NOT TAKEN, and that is worth stating in the schema itself.
-- ADR-0038 offered splitting `state` into a queue column and a promotion column,
-- so that no single UPDATE could move a row from 'validating' to 'promoted'.
-- The Founder ratified as filed, so `state` is ONE column spanning both, exactly
-- as architecture.md 6.4 specifies.
--
-- The consequence is explicit rather than hidden: this table cannot by itself
-- prevent a single write from advancing a candidate to a promotion state.
-- architecture.md 18.2's four-eyes gate and GOVERNANCE.md 9's non-delegable red
-- line are what stand there, and they are process and code, not this constraint
-- set. If that turns out to be too thin, option (b) is still on the record.
--
-- TWO COLUMNS CARRY GUARANTEES RATHER THAN DATA:
--
--   dedup_key         the anti-forgetting invariant. UNIQUE, so a hypothesis
--                     already falsified in research_memory cannot re-enter.
--   trial_count_budget  pre-committed, guarding multiple-testing inflation --
--                     P8.3a's in-memory trial counter, one layer up and durable.

CREATE TABLE IF NOT EXISTS research_queue (
    job_id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    -- 6.4: "FK to research_memory". Unambiguous here -- one named table, and it
    -- exists as of 0002 -- so the foreign key IS asserted, unlike
    -- research_memory.subject_entity.
    hypothesis_id       bigint      NOT NULL
                        REFERENCES research_memory (memory_id),

    state               text        NOT NULL,
    priority            integer     NOT NULL,

    -- UNIQUE is the invariant, not an optimisation.
    dedup_key           text        NOT NULL UNIQUE,

    -- No default. A budget that defaulted would be a budget nobody committed to,
    -- which is the multiple-testing inflation this column exists to guard.
    trial_count_budget  integer     NOT NULL,

    created_ts          timestamptz NOT NULL,
    updated_ts          timestamptz NOT NULL,

    CONSTRAINT research_queue_state_is_known CHECK (
        state IN (
            'queued',
            'running',
            'validating',
            'shadow',
            'canary',
            'promoted',
            'rejected'
        )
    ),

    -- A study that may evaluate nothing has no maximum to deflate against --
    -- the same floor qrp.optimization.metrics.expected_maximum_sharpe enforces.
    CONSTRAINT research_queue_budget_is_positive CHECK (trial_count_budget >= 1),

    CONSTRAINT research_queue_timestamps_are_ordered CHECK (
        updated_ts >= created_ts
    )
);

CREATE INDEX IF NOT EXISTS research_queue_hypothesis_id_idx
    ON research_queue (hypothesis_id);
CREATE INDEX IF NOT EXISTS research_queue_state_idx
    ON research_queue (state);
CREATE INDEX IF NOT EXISTS research_queue_priority_idx
    ON research_queue (priority);
CREATE INDEX IF NOT EXISTS research_queue_created_ts_idx
    ON research_queue (created_ts);
CREATE INDEX IF NOT EXISTS research_queue_updated_ts_idx
    ON research_queue (updated_ts);

COMMENT ON TABLE research_queue IS
    'Research jobs (ADR-0038). state spans queue AND promotion states: option '
    '(b) split was offered and not taken. Promotion is gated by 18.2, not here.';
COMMENT ON COLUMN research_queue.dedup_key IS
    'UNIQUE -- the anti-forgetting invariant. A falsified hypothesis cannot '
    're-enter the queue (skill.md 22).';
COMMENT ON COLUMN research_queue.trial_count_budget IS
    'Pre-committed. Guards multiple-testing inflation; no default by design.';
