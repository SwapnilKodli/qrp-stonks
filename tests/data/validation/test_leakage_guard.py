"""The leakage guard at both boundaries, on market and non-market data.

This is the milestone's central test file. The guard is the platform's one
structural defence against look-ahead (`skill.md` §8), and an untested guard
manufactures confidence rather than providing it: a broken filter does not raise,
it just returns rows nobody could have known, and every downstream number stays
plausible.

Three things are established here.

**Both boundaries.** Write time rejects rows whose knowability cannot be
established at all; read time either filters or asserts. A guard present at only
one boundary is a guard with a documented way around it.

**Fail-closed.** Every unclassifiable input — missing column, naive timestamp,
null — is rejected rather than admitted.

**Reusable.** The guard is exercised against a synthetic artifact that is not
market data and shares no column with a price bar except the knowability column,
and against one that does not even share that. Milestone 2.1 embedded this logic
in the historical store; P3's intelligence artifacts and P4's features are the
next producers, and this file is the evidence they can use the same guard rather
than write a fourth almost-identical one.
"""

from __future__ import annotations

from datetime import UTC, datetime

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError, LeakageError
from qrp.data.validation import (
    AVAILABLE_TS_COLUMN,
    assert_knowable_at,
    filter_to_knowable,
    require_knowable_at_write,
)
from tests.data.conftest import at, quality_frame, quality_row

# --- write boundary ---------------------------------------------------------


def test_write_guard_admits_a_well_formed_frame() -> None:
    """A frame whose knowability is established passes through unchanged."""
    frame = quality_frame([quality_row(event_day=1, available_day=1, close=10.0)])

    assert require_knowable_at_write(frame).equals(frame)


def test_write_guard_rejects_a_missing_knowability_column() -> None:
    """A row that cannot be placed in time can never be filtered later.

    Rejecting at write rather than at read is the point: by read time the frame
    has already been stored, and the store has no way to reconstruct when its
    rows became knowable.
    """
    frame = pl.DataFrame({"event_ts": [at(1)], "close": [10.0]})

    with pytest.raises(InvariantViolationError, match="no 'available_ts' column"):
        require_knowable_at_write(frame)


def test_write_guard_rejects_a_naive_timestamp() -> None:
    """A naive timestamp has no defined instant, so it cannot be compared.

    Milestone 2.1 found the pandas storage round-trip silently stripping
    timezones. Admitting a naive column would leave the guard comparing instants
    with no offset — the arithmetic succeeds and the answer is meaningless.
    """
    naive = datetime(2026, 1, 1)  # deliberately naive: the input under test
    frame = pl.DataFrame(
        {"event_ts": [naive], AVAILABLE_TS_COLUMN: [naive], "close": [10.0]}
    )

    with pytest.raises(InvariantViolationError, match="timezone-naive"):
        require_knowable_at_write(frame)


def test_write_guard_rejects_a_non_datetime_knowability_column() -> None:
    """A string that looks like a timestamp is not one."""
    frame = pl.DataFrame({AVAILABLE_TS_COLUMN: ["2026-01-01T00:00:00Z"]})

    with pytest.raises(InvariantViolationError, match="must be a datetime column"):
        require_knowable_at_write(frame)


def test_write_guard_rejects_a_null_knowability() -> None:
    """Fail-closed: an unclassifiable row is rejected, never admitted.

    A guard that waves through what it cannot classify is not a guard. A null
    ``available_ts`` compares false against every ``asof``, so a permissive guard
    would silently drop the row at read time instead — losing data quietly rather
    than failing loudly.
    """
    frame = pl.DataFrame(
        {AVAILABLE_TS_COLUMN: pl.Series([at(1), None], dtype=pl.Datetime("us", "UTC"))}
    )

    with pytest.raises(InvariantViolationError, match="null available_ts"):
        require_knowable_at_write(frame)


# --- read boundary: filtering -----------------------------------------------


def test_filter_drops_rows_knowable_only_later() -> None:
    """The shape every leakage bug takes: known late, used early."""
    frame = quality_frame(
        [
            quality_row(event_day=1, available_day=1, close=10.0),
            quality_row(event_day=2, available_day=9, close=11.0),
        ]
    )

    knowable = filter_to_knowable(frame, at(5))

    assert knowable.height == 1
    assert knowable["close"].to_list() == [10.0]


def test_filter_includes_a_row_knowable_at_exactly_the_decision_instant() -> None:
    """``asof`` *is* the decision instant, so ``<=`` is the correct comparison.

    ``asof ≡ decision_ts``: a fact knowable at that exact instant was available to
    the decision. Using ``<`` would silently discard same-instant information and
    make every backtest quietly pessimistic.
    """
    frame = quality_frame([quality_row(event_day=5, available_day=5, close=10.0)])

    assert filter_to_knowable(frame, at(5)).height == 1


def test_filter_rejects_a_naive_asof() -> None:
    """The decision instant is checked as strictly as the data."""
    frame = quality_frame([quality_row(event_day=1, available_day=1, close=10.0)])

    with pytest.raises(InvariantViolationError):
        filter_to_knowable(frame, datetime(2026, 1, 5))


def test_filter_returns_an_empty_frame_when_nothing_was_knowable() -> None:
    """Knowing nothing is a legitimate answer, and it is not an error here."""
    frame = quality_frame([quality_row(event_day=9, available_day=9, close=10.0)])

    assert filter_to_knowable(frame, at(1)).height == 0


# --- read boundary: asserting -----------------------------------------------


def test_assert_passes_a_fully_knowable_frame() -> None:
    """Nothing to complain about, so the frame is returned untouched."""
    frame = quality_frame([quality_row(event_day=1, available_day=1, close=10.0)])

    assert assert_knowable_at(frame, at(5)).equals(frame)


def test_assert_raises_on_a_row_knowable_only_later() -> None:
    """A gate fails where a store filters.

    The distinction is deliberate. A store filtering silently is its contract. A
    frame arriving at a *gate* between pipeline stages carrying unknowable rows
    means something upstream is broken, and quietly trimming it would hide the
    defect while leaving the pipeline's output subtly wrong.
    """
    frame = quality_frame(
        [
            quality_row(event_day=1, available_day=1, close=10.0),
            quality_row(event_day=2, available_day=9, close=11.0),
        ]
    )

    with pytest.raises(LeakageError) as excinfo:
        assert_knowable_at(frame, at(5))

    message = str(excinfo.value)
    assert AVAILABLE_TS_COLUMN in message
    assert "2026-01-10" in message, "the offending instant must be named"
    assert at(5).isoformat() in message, "the asof must be named"


def test_assert_reports_the_earliest_and_latest_offender() -> None:
    """A diagnostic deep in a P8 backtest must be readable without this source."""
    frame = quality_frame(
        [
            quality_row(event_day=2, available_day=9, close=11.0),
            quality_row(event_day=3, available_day=40, close=12.0),
        ]
    )

    with pytest.raises(LeakageError) as excinfo:
        assert_knowable_at(frame, at(5))

    message = str(excinfo.value)
    assert "2 row(s)" in message
    assert "2026-01-10" in message
    assert "2026-02-10" in message


def test_assert_rejects_a_naive_asof() -> None:
    """The assert mode checks ``asof`` as strictly as the filter mode."""
    frame = quality_frame([quality_row(event_day=1, available_day=1, close=10.0)])

    with pytest.raises(InvariantViolationError):
        assert_knowable_at(frame, datetime(2026, 1, 5))


def test_assert_rejects_a_frame_with_no_knowability_column() -> None:
    """Read-time modes reuse the write-time check rather than trusting the frame."""
    with pytest.raises(InvariantViolationError, match="no 'available_ts' column"):
        assert_knowable_at(pl.DataFrame({"close": [10.0]}), at(5))


# --- reusability: a synthetic artifact that is not market data --------------


def synthetic_artifact() -> pl.DataFrame:
    """Build an artifact resembling a P3 intelligence record, not a price bar.

    Shares exactly one column with market data — the knowability column — and
    nothing else: no symbol, no price, no volume, no event time. If the guard
    depended on anything market-shaped, this frame would break it.

    Returns:
        A frame of synthetic extracted claims.
    """
    return pl.DataFrame(
        {
            "artifact_id": ["claim-1", "claim-2", "claim-3"],
            "claim": ["guidance raised", "plant offline", "buyback announced"],
            "confidence": [0.91, 0.44, 0.77],
            AVAILABLE_TS_COLUMN: [at(1), at(4), at(30)],
        }
    )


def test_guard_filters_a_non_market_artifact() -> None:
    """The reusability claim, demonstrated rather than asserted.

    A future producer of timestamped artifacts — P3 intelligence, P4 features —
    calls this same function on a frame that has nothing else in common with a
    price bar. Seven bespoke leakage checks is seven chances to get it subtly
    wrong; this is the evidence there need only be one.
    """
    knowable = filter_to_knowable(synthetic_artifact(), at(5))

    assert knowable["artifact_id"].to_list() == ["claim-1", "claim-2"]
    assert "claim-3" not in knowable["artifact_id"].to_list(), (
        "a claim extracted on day 30 was not available to a day-5 decision"
    )


def test_guard_asserts_on_a_non_market_artifact() -> None:
    """The assert mode is equally shape-agnostic."""
    with pytest.raises(LeakageError):
        assert_knowable_at(synthetic_artifact(), at(5))


def test_guard_admits_a_non_market_artifact_at_write() -> None:
    """The write-time mode needs no market columns either."""
    artifact = synthetic_artifact()

    assert require_knowable_at_write(artifact).equals(artifact)


def test_guard_works_on_an_artifact_naming_its_knowability_column_differently() -> None:
    """A producer with its own vocabulary still gets the same guard.

    The column name is a parameter, so an artifact that calls knowability
    ``known_from`` reuses the implementation rather than forking it. What is
    *not* negotiable is that some column carries knowability — there is no mode
    in which the guard is skipped.
    """
    artifact = pl.DataFrame(
        {
            "graph_edge": ["A->B", "B->C"],
            "known_from": [at(2), at(20)],
        }
    )

    knowable = filter_to_knowable(artifact, at(5), column="known_from")

    assert knowable["graph_edge"].to_list() == ["A->B"]
    with pytest.raises(LeakageError):
        assert_knowable_at(artifact, at(5), column="known_from")


def test_guard_still_fails_closed_on_a_non_market_artifact() -> None:
    """Fail-closed is a property of the guard, not of the market-data path."""
    artifact = pl.DataFrame({"graph_edge": ["A->B"], "known_from": [at(2)]})

    with pytest.raises(InvariantViolationError, match="no 'available_ts' column"):
        require_knowable_at_write(artifact)


def test_utc_but_non_utc_named_zone_is_admitted_by_instant() -> None:
    """An aware non-UTC column is comparable, so the guard uses its instant.

    Naivety is the failure mode, not the label. A column tagged ``Asia/Tokyo``
    denotes a real instant and can be ordered against ``asof``; rejecting it would
    be pedantry rather than protection.
    """
    artifact = pl.DataFrame(
        {
            "artifact_id": ["a", "b"],
            AVAILABLE_TS_COLUMN: pl.Series(
                [at(2), at(20)], dtype=pl.Datetime("us", "UTC")
            ).dt.convert_time_zone("Asia/Tokyo"),
        }
    )

    knowable = filter_to_knowable(artifact, datetime(2026, 1, 5, tzinfo=UTC))

    assert knowable["artifact_id"].to_list() == ["a"]
