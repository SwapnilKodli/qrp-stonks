"""Golden-master reproducibility of the cleaning pipeline.

`skill.md` §15 requires a result to be reproducible from (code, data, config,
model, trial count), and §11 makes an unreproducible result unpromotable. Cleaning
sits upstream of every one of those: if the annotation set drifts, so does every
feature, every backtest and every validation verdict built on it.

The strongest case here is the last one — writing **new, later** annotations must
not change an **earlier** annotated read. That is what makes a rule revision safe
to ship: it changes what the platform concludes from today onward without
rewriting what it concluded before.

Re-record deliberately with ``QRP_UPDATE_GOLDEN=1`` and review the diff. A golden
file refreshed to make a red test green blesses the regression into the baseline.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

from qrp.core.instrument import Instrument
from qrp.data.cleaning import CleaningPipeline
from qrp.data.historical import ArcticHistoricalStore
from tests.conftest import GoldenMaster
from tests.data.conftest import at, canonical_cleaned, quality_frame, quality_row

#: Committed golden content lives beside the suite, not in `tmp_path`, so it is
#: reviewable in a diff.
GOLDEN_DIR = Path(__file__).parent / "fixtures"

#: A flat series, a spike, a duplicated instant and a bar knowable only later —
#: one frame exercising every rule and both temporal axes.
GOLDEN_ROWS = [
    quality_row(event_day=1, available_day=1, close=100.0),
    quality_row(event_day=2, available_day=2, close=101.0),
    quality_row(event_day=3, available_day=3, close=99.5),
    quality_row(event_day=4, available_day=4, close=100.5),
    quality_row(event_day=5, available_day=5, close=425.0),
    quality_row(event_day=6, available_day=6, close=100.0),
    quality_row(event_day=6, available_day=7, close=100.25),
    quality_row(event_day=7, available_day=30, close=102.0),
]


def test_a_cleaning_pass_matches_the_golden_master(
    pipeline: CleaningPipeline,
) -> None:
    """The annotated frame is byte-stable across runs and machines."""
    actual = canonical_cleaned(pipeline.clean(quality_frame(GOLDEN_ROWS)))

    GoldenMaster(path=GOLDEN_DIR / "cleaned_bars.golden").compare(actual)


def test_an_annotated_asof_read_matches_the_golden_master(
    quality_store: ArcticHistoricalStore,
    quality_instrument: Instrument,
    pipeline: CleaningPipeline,
) -> None:
    """The full path — store, clean, store annotations, read as-of — is stable."""
    quality_store.write_prices(quality_instrument, quality_frame(GOLDEN_ROWS))
    knowable = quality_store.read(quality_instrument, at(10), adjusted=False)
    quality_store.write_annotations(
        quality_instrument, pipeline.annotation_frame(knowable)
    )

    actual = canonical_cleaned(
        quality_store.read_annotated(quality_instrument, at(10), adjusted=False)
    )

    GoldenMaster(path=GOLDEN_DIR / "annotated_asof_day10.golden").compare(actual)


def test_repeated_cleaning_passes_are_byte_identical(
    pipeline: CleaningPipeline,
) -> None:
    """Two passes over the same frame serialise identically."""
    frame = quality_frame(GOLDEN_ROWS)

    assert canonical_cleaned(pipeline.clean(frame)) == canonical_cleaned(
        pipeline.clean(frame)
    )


def test_later_annotations_do_not_change_an_earlier_annotated_read(
    quality_store: ArcticHistoricalStore,
    quality_instrument: Instrument,
    pipeline: CleaningPipeline,
) -> None:
    """A rule revision shipped today cannot rewrite what was concluded last year.

    The revised annotation set is knowable at day 30 and says something different
    about the same bars. A day-10 read is unchanged — which is what lets a
    backtest validated months ago be re-run today and produce the same answer,
    even though the cleaning rules have moved on since.

    Each write stores a complete versioned snapshot, exactly as ``write_prices``
    does, so the revision is appended to the original set rather than sent alone:
    a v2 rule adds a conclusion, it does not retract v1's.
    """
    quality_store.write_prices(quality_instrument, quality_frame(GOLDEN_ROWS))
    knowable = quality_store.read(quality_instrument, at(10), adjusted=False)
    original = pipeline.annotation_frame(knowable)
    quality_store.write_annotations(quality_instrument, original)
    before = canonical_cleaned(
        quality_store.read_annotated(quality_instrument, at(10), adjusted=False)
    )

    revised = original.with_columns(
        pl.lit("trailing_deviation_v2").alias("rule_id"),
        pl.lit(at(30)).alias("available_ts"),
    )
    quality_store.write_annotations(quality_instrument, pl.concat([original, revised]))

    after = canonical_cleaned(
        quality_store.read_annotated(quality_instrument, at(10), adjusted=False)
    )
    assert after == before
