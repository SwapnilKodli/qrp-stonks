"""Properties that must hold for every input, not just the ones we thought of.

Example-based tests check the cases an author imagined. The guarantees here are
universally quantified — "no annotated read ever returns an unknowable row" — and
a universal claim tested on three hand-picked frames is an assertion wearing a
test's clothes.

Four properties:

1. **No annotated read returns ``available_ts > asof``.** The leakage guarantee,
   over arbitrary combinations of valid time, knowability and decision instant.
2. **Cleaning is idempotent.** Running it twice observes exactly what running it
   once did, so a re-run cannot accumulate or drift.
3. **Cleaning is order-independent.** Permuting the input rows leaves the
   annotation set identical. A rule sensitive to arrival order would produce
   different history depending on how a backfill happened to be batched.
4. **Cleaning is deterministic across processes.** Checked separately, in a fresh
   interpreter, because in-process repetition cannot see state that survives only
   within one interpreter.

Hypothesis is pinned ``derandomize`` in `tests/conftest.py`, so a counterexample
reproduces from the same inputs on a rerun and can be bisected.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import polars as pl
from hypothesis import given
from hypothesis import strategies as st

from qrp.data.cleaning import FLAG_COLUMN, CleaningPipeline, apply_annotations
from qrp.data.cleaning.annotations import annotations_to_frame
from qrp.data.validation import filter_to_knowable
from tests.conftest import REPO_ROOT, CapturingLogger, FakeClock
from tests.data.conftest import (
    QUALITY_EPOCH,
    at,
    build_pipeline,
    canonical_cleaned,
    quality_frame,
    quality_row,
)

#: Bars are drawn from this day range, and ``asof`` from the same one, so the
#: interesting cases — asof before, between and after the knowability instants —
#: are all reachable rather than theoretically possible.
DAY_RANGE = st.integers(min_value=0, max_value=40)

#: Prices span three orders of magnitude so the deviation rule genuinely fires on
#: some frames and stays silent on others.
PRICES = st.floats(
    min_value=1.0, max_value=1000.0, allow_nan=False, allow_infinity=False
)


@st.composite
def bar_frames(draw: st.DrawFn) -> pl.DataFrame:
    """Draw a bar frame with independent valid time and knowability.

    Event days are drawn as a **set** so each is distinct: with duplicate
    ``event_ts`` the sort inside the trailing rule is not uniquely determined by
    the data, and order-independence would be untestable rather than false.

    Args:
        draw: Hypothesis draw function.

    Returns:
        A frame of between one and twelve bars.
    """
    event_days = sorted(
        draw(st.sets(DAY_RANGE, min_size=1, max_size=12).map(sorted).map(list))
    )
    rows = [
        quality_row(
            event_day=event_day,
            available_day=event_day + draw(st.integers(min_value=0, max_value=15)),
            close=draw(PRICES),
        )
        for event_day in event_days
    ]
    return quality_frame(rows)


def fresh_pipeline() -> CleaningPipeline:
    """Build a pipeline on fakes with no state shared between examples.

    Hypothesis reuses a function-scoped fixture across every example in one test,
    so a pipeline built here per example keeps the captured log from one draw out
    of the next.

    Returns:
        A ready pipeline.
    """
    return build_pipeline(FakeClock(current=QUALITY_EPOCH), CapturingLogger())


def annotated_read(frame: pl.DataFrame, asof: int) -> pl.DataFrame:
    """Compose an annotated as-of read without touching storage.

    The same composition ``ArcticHistoricalStore.read_annotated`` performs —
    filter bars on knowability, filter annotations on knowability, join — with
    the storage round trip omitted. Deliberate: the store is exercised against
    this path in ``test_cleaning.py``, whereas running hundreds of Hypothesis
    examples through LMDB would preallocate hundreds of memory maps and say
    nothing extra about the property.

    Args:
        frame: The full bar history.
        asof: Decision instant, as a day offset from the epoch.

    Returns:
        The annotated frame as of that instant.
    """
    knowable = filter_to_knowable(frame, at(asof))
    annotations = fresh_pipeline().annotation_frame(knowable)
    return apply_annotations(knowable, filter_to_knowable(annotations, at(asof)))


@given(frame=bar_frames(), asof=DAY_RANGE)
def test_no_annotated_read_returns_an_unknowable_row(
    frame: pl.DataFrame, asof: int
) -> None:
    """The leakage guarantee, universally quantified.

    Whatever the data and whatever the decision instant, nothing the platform
    could not have known reaches the caller. This is the property the whole
    milestone exists to make true.
    """
    result = annotated_read(frame, asof)

    assert result.filter(pl.col("available_ts") > at(asof)).height == 0


@given(frame=bar_frames(), asof=DAY_RANGE)
def test_an_annotated_read_never_invents_or_loses_a_knowable_row(
    frame: pl.DataFrame, asof: int
) -> None:
    """Annotation changes flags, never the row set.

    The complement of the leakage property: a guard that returned nothing would
    satisfy the test above trivially.
    """
    expected = frame.filter(pl.col("available_ts") <= at(asof)).height

    assert annotated_read(frame, asof).height == expected


@given(frame=bar_frames())
def test_cleaning_preserves_every_value(frame: pl.DataFrame) -> None:
    """Non-destructiveness, over arbitrary frames rather than one fixture."""
    cleaned = fresh_pipeline().clean(frame)

    assert cleaned.select(frame.columns).equals(frame)


@given(frame=bar_frames())
def test_cleaning_is_idempotent(frame: pl.DataFrame) -> None:
    """A second run observes exactly what the first did.

    Rules are pure functions of the frame plus the injected ``Clock``, drawing no
    randomness and reading no wall clock, so this holds by construction — and
    this test is what keeps it holding.
    """
    first = fresh_pipeline().annotate(frame)
    second = fresh_pipeline().annotate(frame)

    assert first == second


@given(frame=bar_frames())
def test_applying_annotations_twice_changes_nothing(frame: pl.DataFrame) -> None:
    """Idempotence at the application step, not only at the rule step."""
    annotations = annotations_to_frame(fresh_pipeline().annotate(frame))

    once = apply_annotations(frame, annotations)
    twice = apply_annotations(once.drop(FLAG_COLUMN), annotations)

    assert once.equals(twice)


@given(frame=bar_frames(), seed=st.integers(min_value=0, max_value=2**32 - 1))
def test_cleaning_is_independent_of_row_order(frame: pl.DataFrame, seed: int) -> None:
    """A backfill batched differently must not produce different history.

    Row order is an artifact of how data arrived, not a fact about the market. A
    rule sensitive to it would make the annotation set depend on ingestion
    plumbing — and two replays of the same feed would disagree.
    """
    shuffled = frame.sample(fraction=1.0, shuffle=True, seed=seed)

    assert fresh_pipeline().annotate(shuffled) == fresh_pipeline().annotate(frame)


@given(frame=bar_frames())
def test_flags_are_sorted_within_a_row(frame: pl.DataFrame) -> None:
    """Flag lists are deterministic, so a golden master over them is stable."""
    flags = fresh_pipeline().clean(frame)[FLAG_COLUMN].to_list()

    assert all(row == sorted(row) for row in flags)


def test_cleaning_is_deterministic_in_a_separate_process(tmp_path: Path) -> None:
    """The same frame cleaned in a fresh interpreter yields identical output.

    Cross-process because in-process repetition cannot detect state that survives
    only within one interpreter — a cached frame, an import-order dependency, a
    hash seed. Two machines re-running a validated backtest must agree, and
    `skill.md` §11 makes an unreproducible result unpromotable.
    """
    rows = [
        quality_row(event_day=index, available_day=index, close=100.0 + index * 3)
        for index in range(8)
    ]
    rows.append(quality_row(event_day=8, available_day=8, close=900.0))
    frame = quality_frame(rows)
    in_process = canonical_cleaned(fresh_pipeline().clean(frame))

    payload = tmp_path / "frame.parquet"
    frame.write_parquet(payload)
    script = f"""
import sys
sys.path.insert(0, {str(REPO_ROOT)!r})
from datetime import UTC, datetime
from decimal import Decimal
import polars as pl
from qrp.data.cleaning import (CleaningPipeline, DuplicateEventRule,
                               TrailingDeviationRule)
from qrp.data.historical import Lineage
from tests.data.conftest import canonical_cleaned

class _Clock:
    def now(self): return datetime(2026, 1, 1, tzinfo=UTC)

class _Logger:
    def emit(self, record): pass

pipeline = CleaningPipeline(
    rules=(DuplicateEventRule(),
           TrailingDeviationRule(window=3, threshold=Decimal("0.25"))),
    clock=_Clock(), logger=_Logger(),
    lineage=Lineage(run_id="run-quality", config_hash="cfg-quality",
                    correlation_id="corr-quality"))
frame = pl.read_parquet({str(payload)!r})
sys.stdout.write(canonical_cleaned(pipeline.clean(frame)))
"""
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )

    assert completed.stdout == in_process
