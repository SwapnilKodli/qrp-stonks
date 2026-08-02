"""Cleaning annotates; it never mutates.

The milestone's substantive claim, established by test rather than asserted in a
docstring. Three separable properties:

**Nothing is changed.** Every input column and value survives ``clean``, and the
raw store is byte-identical before and after a cleaning run. Destructive cleaning
is unauditable (you cannot reconstruct what the feed said), irreproducible (a
rerun under a newer rule silently rewrites history), and a leakage vector (a rule
derived from later data and applied retroactively is look-ahead in a maintenance
costume).

**Annotations are bitemporal facts.** An annotation created after a decision
instant is invisible to a read as-of that instant — the same law corporate actions
obey in P2.1.

**Rules flag, never delete.** `skill.md` §3: financial returns are fat-tailed, so
an extreme value is usually a real event. Every rule here emits ``REVIEW``.
"""

from __future__ import annotations

from decimal import Decimal

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import Instrument
from qrp.data.cleaning import (
    FLAG_COLUMN,
    CleaningAnnotation,
    CleaningPipeline,
    DuplicateEventRule,
    TrailingDeviationRule,
    annotations_to_frame,
    apply_annotations,
)
from qrp.data.historical import ArcticHistoricalStore, canonicalise
from qrp.data.validation import Severity
from tests.conftest import CapturingLogger
from tests.data.conftest import at, quality_frame, quality_row

#: A flat series with one spike. Long enough to fill the fixture's trailing
#: window before the spike arrives, so the band that judges it exists.
SPIKY_ROWS = [
    quality_row(event_day=1, available_day=1, close=100.0),
    quality_row(event_day=2, available_day=2, close=101.0),
    quality_row(event_day=3, available_day=3, close=99.0),
    quality_row(event_day=4, available_day=4, close=100.0),
    quality_row(event_day=5, available_day=5, close=400.0),
    quality_row(event_day=6, available_day=6, close=100.0),
]


# --- non-destructive: the frame ---------------------------------------------


def test_clean_preserves_every_input_column_and_value(
    pipeline: CleaningPipeline,
) -> None:
    """``clean`` adds a flag column and changes nothing else.

    Compared column by column against the input, not merely by row count: a rule
    that "corrected" the spike to its trailing median would still return six rows.
    """
    frame = quality_frame(SPIKY_ROWS)

    cleaned = pipeline.clean(frame)

    assert cleaned.select(frame.columns).equals(frame)
    assert cleaned.columns == [*frame.columns, FLAG_COLUMN]


def test_clean_does_not_mutate_the_input_frame(pipeline: CleaningPipeline) -> None:
    """The caller's frame is untouched, not merely logically equivalent."""
    frame = quality_frame(SPIKY_ROWS)
    before = frame.clone()

    pipeline.clean(frame)

    assert frame.equals(before)


def test_clean_drops_no_rows(pipeline: CleaningPipeline) -> None:
    """A flagged row stays in the data.

    Deleting the tails removes precisely the observations that determine risk of
    ruin (`skill.md` §3). The 400 is still there, carrying a flag.
    """
    cleaned = pipeline.clean(quality_frame(SPIKY_ROWS))

    assert cleaned.height == len(SPIKY_ROWS)
    assert 400.0 in cleaned["close"].to_list()


def test_the_spike_is_flagged_for_review(pipeline: CleaningPipeline) -> None:
    """The rule fires, so the preservation tests above are not vacuous."""
    cleaned = pipeline.clean(quality_frame(SPIKY_ROWS))

    flagged = cleaned.filter(pl.col(FLAG_COLUMN).list.len() > 0)

    assert flagged["close"].to_list() == [400.0]
    assert flagged[FLAG_COLUMN].to_list() == [["trailing_deviation"]]


def test_every_annotation_is_review_severity(pipeline: CleaningPipeline) -> None:
    """No rule may condemn a row. An outlier is evidence, not a verdict."""
    annotations = pipeline.annotate(quality_frame(SPIKY_ROWS))

    assert annotations
    assert {a.severity for a in annotations} == {Severity.REVIEW}


def test_duplicates_are_flagged_not_collapsed(pipeline: CleaningPipeline) -> None:
    """Both rows for one instant survive, carrying a duplicate flag."""
    frame = quality_frame(
        [
            quality_row(event_day=1, available_day=1, close=100.0),
            quality_row(event_day=2, available_day=2, close=101.0),
            quality_row(event_day=2, available_day=9, close=105.0),
        ]
    )

    cleaned = pipeline.clean(frame)

    assert cleaned.height == 3
    duplicated = cleaned.filter(pl.col("event_ts") == at(2))
    assert duplicated.height == 2
    assert duplicated[FLAG_COLUMN].to_list() == [["duplicate_event"]] * 2


# --- non-destructive: the store ---------------------------------------------


def test_the_raw_store_is_byte_identical_after_a_cleaning_run(
    quality_store: ArcticHistoricalStore,
    quality_instrument: Instrument,
    pipeline: CleaningPipeline,
) -> None:
    """The strongest form of the claim, at the storage boundary.

    A destructive pipeline is easy to write accidentally: read, fix, write back.
    This asserts on the canonical serialisation of the raw read — byte-for-byte,
    not row counts — before and after a full cleaning run whose annotations are
    themselves stored. If any rule ever writes through to the price library, this
    is the test that fails.
    """
    frame = quality_frame(SPIKY_ROWS)
    quality_store.write_prices(quality_instrument, frame)
    before = canonicalise(
        quality_store.read(quality_instrument, at(10), adjusted=False)
    )

    knowable = quality_store.read(quality_instrument, at(10), adjusted=False)
    quality_store.write_annotations(
        quality_instrument, pipeline.annotation_frame(knowable)
    )

    after = canonicalise(quality_store.read(quality_instrument, at(10), adjusted=False))
    assert after == before


def test_an_annotated_read_carries_flags_over_untouched_values(
    quality_store: ArcticHistoricalStore,
    quality_instrument: Instrument,
    pipeline: CleaningPipeline,
) -> None:
    """Flags are computed on the way out, exactly as corporate actions are."""
    quality_store.write_prices(quality_instrument, quality_frame(SPIKY_ROWS))
    knowable = quality_store.read(quality_instrument, at(10), adjusted=False)
    quality_store.write_annotations(
        quality_instrument, pipeline.annotation_frame(knowable)
    )

    annotated = quality_store.read_annotated(quality_instrument, at(10), adjusted=False)

    assert annotated.select(knowable.columns).equals(knowable)
    assert annotated.filter(pl.col("close") == 400.0)[FLAG_COLUMN].to_list() == [
        ["trailing_deviation"]
    ]


def test_an_annotation_created_after_the_asof_has_no_effect(
    quality_store: ArcticHistoricalStore,
    quality_instrument: Instrument,
    pipeline: CleaningPipeline,
) -> None:
    """A cleaning conclusion reached later cannot reach back into an earlier read.

    The annotation is knowable at day 30; the read is as-of day 10. A pipeline
    that applied "current" annotations to a historical read would let a rule
    written this quarter alter a backtest validated last quarter — reproducibility
    gone, and silently (`skill.md` §11).
    """
    quality_store.write_prices(quality_instrument, quality_frame(SPIKY_ROWS))
    late = pipeline.annotation_frame(
        quality_store.read(quality_instrument, at(10), adjusted=False)
    ).with_columns(pl.lit(at(30)).alias("available_ts"))
    quality_store.write_annotations(quality_instrument, late)

    early = quality_store.read_annotated(quality_instrument, at(10), adjusted=False)
    later = quality_store.read_annotated(quality_instrument, at(40), adjusted=False)

    assert early[FLAG_COLUMN].to_list() == [[] for _ in range(early.height)]
    assert later.filter(pl.col(FLAG_COLUMN).list.len() > 0).height > 0, (
        "the same annotation must appear once its knowability instant has passed"
    )


def test_annotations_never_reach_the_price_library(
    quality_store: ArcticHistoricalStore,
    quality_instrument: Instrument,
    pipeline: CleaningPipeline,
) -> None:
    """Storing annotations adds no column to the raw series."""
    quality_store.write_prices(quality_instrument, quality_frame(SPIKY_ROWS))
    knowable = quality_store.read(quality_instrument, at(10), adjusted=False)
    quality_store.write_annotations(
        quality_instrument, pipeline.annotation_frame(knowable)
    )

    raw = quality_store.read(quality_instrument, at(10), adjusted=False)

    assert FLAG_COLUMN not in raw.columns
    assert "rule_id" not in raw.columns


# --- causality --------------------------------------------------------------


def test_a_rule_cannot_see_the_row_it_judges(pipeline: CleaningPipeline) -> None:
    """The shift-by-one causality guarantee, shown by consequence.

    A spike large enough to dominate its own band would be *unflagged* if the band
    included it. With the band excluding it, the deviation is enormous and the row
    is flagged. This distinguishes a causal trailing rule from a centred one.
    """
    annotations = pipeline.annotate(quality_frame(SPIKY_ROWS))

    deviation = [a for a in annotations if a.rule_id == "trailing_deviation"]
    assert [a.target_event_ts for a in deviation] == [at(5)]


def test_the_first_bars_cannot_be_judged(pipeline: CleaningPipeline) -> None:
    """No band exists before the window fills, so nothing is flagged.

    A rule that back-filled the band from later bars would flag early rows using
    prices that had not printed yet. Silence here is the correct answer.
    """
    frame = quality_frame(
        [
            quality_row(event_day=1, available_day=1, close=100.0),
            quality_row(event_day=2, available_day=2, close=100.0),
            quality_row(event_day=3, available_day=3, close=100.0),
            quality_row(event_day=4, available_day=4, close=900.0),
        ]
    )

    flagged = [
        a.target_event_ts
        for a in pipeline.annotate(frame)
        if a.rule_id == "trailing_deviation"
    ]

    assert at(1) not in flagged
    assert at(2) not in flagged


def test_a_later_bar_does_not_change_an_earlier_verdict(
    pipeline: CleaningPipeline,
) -> None:
    """Appending future data leaves past annotations identical.

    This is the operational meaning of causality: what the rule concluded about
    day 5 cannot depend on what happened on day 40.
    """
    short = quality_frame(SPIKY_ROWS)
    extended = quality_frame(
        [*SPIKY_ROWS, quality_row(event_day=40, available_day=40, close=7.0)]
    )

    before = [(a.rule_id, a.target_event_ts) for a in pipeline.annotate(short)]
    after = [
        (a.rule_id, a.target_event_ts)
        for a in pipeline.annotate(extended)
        if a.target_event_ts <= at(6)
    ]

    assert after == before


def test_a_rule_reads_the_injected_clock_not_the_wall_clock(
    pipeline: CleaningPipeline,
) -> None:
    """Every annotation is stamped from the ``Clock``, so runs are reproducible."""
    annotations = pipeline.annotate(quality_frame(SPIKY_ROWS))

    assert {a.tx_ts for a in annotations} == {pipeline.clock.now()}


def test_an_annotation_is_knowable_when_its_target_is(
    pipeline: CleaningPipeline,
) -> None:
    """A rule could have fired the moment its row became knowable, not before."""
    frame = quality_frame(
        [
            quality_row(event_day=1, available_day=1, close=100.0),
            quality_row(event_day=2, available_day=2, close=101.0),
            quality_row(event_day=3, available_day=3, close=99.0),
            quality_row(event_day=4, available_day=4, close=100.0),
            quality_row(event_day=5, available_day=12, close=400.0),
        ]
    )

    deviation = [
        a for a in pipeline.annotate(frame) if a.rule_id == "trailing_deviation"
    ]

    assert [a.available_ts for a in deviation] == [at(12)]


# --- the guard runs before any rule -----------------------------------------


def test_the_pipeline_rejects_a_frame_whose_knowability_is_unestablished(
    pipeline: CleaningPipeline,
) -> None:
    """The write-time guard runs first, so no rule ever sees an unplaceable row."""
    frame = pl.DataFrame({"symbol": ["AAPL"], "event_ts": [at(1)], "close": [1.0]})

    with pytest.raises(InvariantViolationError, match="no 'available_ts' column"):
        pipeline.annotate(frame)


# --- degenerate inputs ------------------------------------------------------


def test_an_empty_frame_yields_no_annotations(pipeline: CleaningPipeline) -> None:
    """Nothing to observe is not an error."""
    empty = quality_frame(SPIKY_ROWS).clear()

    assert pipeline.annotate(empty) == ()
    assert pipeline.clean(empty).height == 0


def test_a_frame_without_the_price_column_is_skipped_by_the_deviation_rule() -> None:
    """A rule that cannot apply says nothing rather than guessing."""
    rule = TrailingDeviationRule(window=3, threshold=Decimal("0.25"))
    frame = quality_frame(SPIKY_ROWS).drop("close")

    assert rule.apply(frame, at(1)) == []


def test_a_frame_shorter_than_the_window_is_skipped() -> None:
    """No band can exist, so no verdict is offered."""
    rule = TrailingDeviationRule(window=10, threshold=Decimal("0.25"))

    assert rule.apply(quality_frame(SPIKY_ROWS), at(1)) == []


def test_a_frame_missing_the_symbol_column_is_skipped_by_every_rule() -> None:
    """Rules scope their work per symbol; without one they decline to guess."""
    frame = quality_frame(SPIKY_ROWS).drop("symbol")

    assert DuplicateEventRule().apply(frame, at(1)) == []
    assert (
        TrailingDeviationRule(window=3, threshold=Decimal("0.25")).apply(frame, at(1))
        == []
    )


def test_applying_no_annotations_still_yields_a_flag_column() -> None:
    """Downstream code sees one schema whether or not any rule fired."""
    frame = quality_frame(SPIKY_ROWS)

    applied = apply_annotations(frame, annotations_to_frame([]))

    assert applied[FLAG_COLUMN].to_list() == [[] for _ in range(frame.height)]


def test_applying_annotations_to_an_empty_frame_yields_the_flag_column() -> None:
    """The empty case carries the same schema as the populated one."""
    empty = quality_frame(SPIKY_ROWS).clear()

    applied = apply_annotations(empty, annotations_to_frame([]))

    assert FLAG_COLUMN in applied.columns
    assert applied.height == 0


# --- run record -------------------------------------------------------------


def test_a_cleaning_run_is_logged_with_its_lineage(
    pipeline: CleaningPipeline, quality_logger: CapturingLogger
) -> None:
    """A run nobody can attribute cannot be audited or reproduced."""
    pipeline.annotate(quality_frame(SPIKY_ROWS))

    record = next(r for r in quality_logger.records if r.event == "cleaning.run")

    assert record.run_id == "run-quality"
    assert record.config_hash == "cfg-quality"
    assert record.correlation_id == "corr-quality"
    assert record.fields["annotations_by_rule"] == {"trailing_deviation": 1}
    assert record.fields["row_count"] == len(SPIKY_ROWS)


def test_an_annotation_must_name_the_rule_that_produced_it() -> None:
    """An unattributable annotation cannot be reviewed or reproduced."""
    with pytest.raises(InvariantViolationError, match="rule_id is mandatory"):
        CleaningAnnotation(
            rule_id="   ",
            rule_version=1,
            parameters="{}",
            symbol="AAPL",
            target_event_ts=at(1),
            severity=Severity.REVIEW,
            detail="",
            event_ts=at(1),
            available_ts=at(1),
            tx_ts=at(1),
        )


def test_an_annotation_must_carry_a_positive_rule_version() -> None:
    """Version zero cannot be distinguished from "unversioned"."""
    with pytest.raises(InvariantViolationError, match="rule_version must be positive"):
        CleaningAnnotation(
            rule_id="trailing_deviation",
            rule_version=0,
            parameters="{}",
            symbol="AAPL",
            target_event_ts=at(1),
            severity=Severity.REVIEW,
            detail="",
            event_ts=at(1),
            available_ts=at(1),
            tx_ts=at(1),
        )


def test_a_rule_version_is_recorded_on_every_annotation(
    pipeline: CleaningPipeline,
) -> None:
    """A historical annotation stays attributable to the logic that produced it.

    Without a version, bumping a rule silently re-attributes every past
    annotation to whatever the rule means today.
    """
    annotations = pipeline.annotate(quality_frame(SPIKY_ROWS))

    assert all(a.rule_version >= 1 for a in annotations)
    assert all(a.parameters for a in annotations)
