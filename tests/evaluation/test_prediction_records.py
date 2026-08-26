"""A prediction and its outcome are two instants, and the later one binds."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.evaluation.records import (
    RECORD_COLUMNS,
    EvaluationWindow,
    ResolvedPrediction,
    resolved_at,
    window_over,
)
from qrp.knowability import AVAILABLE_TS_COLUMN

MADE_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
ASOF: Final = datetime(2026, 6, 1, tzinfo=UTC)


def record(
    *,
    prediction_key: str = "p-1",
    strategy_key: str = "momentum-1",
    probability: str = "0.7",
    realised: bool = True,
    asof: datetime = MADE_AT,
    available_ts: datetime | None = None,
) -> ResolvedPrediction:
    """Return one resolved prediction.

    Args:
        prediction_key: Identifies the prediction.
        strategy_key: Which strategy emitted it.
        probability: The forecast.
        realised: What happened.
        asof: When the prediction was made.
        available_ts: When the outcome became knowable.

    Returns:
        The record.
    """
    return ResolvedPrediction(
        prediction_key=prediction_key,
        strategy_key=strategy_key,
        probability=Decimal(probability),
        realised=realised,
        asof=asof,
        available_ts=available_ts if available_ts is not None else asof,
    )


def frame(
    rows: tuple[tuple[str, str, str, bool, datetime, datetime], ...],
) -> pl.DataFrame:
    """Return a record frame.

    Args:
        rows: ``(key, strategy, probability, realised, asof, available_ts)``.

    Returns:
        The frame, carrying ``available_ts``.
    """
    return pl.DataFrame(
        {
            "prediction_key": [row[0] for row in rows],
            "strategy_key": [row[1] for row in rows],
            "probability": [row[2] for row in rows],
            "realised": [row[3] for row in rows],
            "asof": [row[4] for row in rows],
            AVAILABLE_TS_COLUMN: [row[5] for row in rows],
        }
    )


def test_a_record_carries_both_instants() -> None:
    """`skill.md` §19.1's delayed-label problem, in the type."""
    resolved = record(available_ts=MADE_AT + timedelta(days=21))

    assert resolved.asof == MADE_AT
    assert resolved.available_ts == MADE_AT + timedelta(days=21)


def test_an_outcome_knowable_before_its_prediction_is_refused() -> None:
    """A resolution written back against the prediction's own timestamp.

    It reads perfectly and it is look-ahead, which is why the guard is on the
    type rather than on one code path.
    """
    with pytest.raises(InvariantViolationError, match="reads perfectly"):
        record(available_ts=MADE_AT - timedelta(days=1))


def test_an_outcome_knowable_at_the_prediction_instant_is_accepted() -> None:
    """The boundary is inclusive: an immediately-resolving prediction is legal."""
    assert record(available_ts=MADE_AT).available_ts == MADE_AT


def test_a_probability_outside_the_unit_interval_is_refused() -> None:
    """`skill.md` §19.4: Kelly consumes this, so it is a probability not a score."""
    with pytest.raises(InvariantViolationError, match=r"must lie in \[0, 1\]"):
        record(probability="1.4")


def test_an_unnamed_prediction_is_refused() -> None:
    """A record nobody can attribute cannot be grouped or disbelieved."""
    with pytest.raises(InvariantViolationError, match="needs a prediction_key"):
        record(prediction_key="   ")


def test_an_unattributed_strategy_is_refused() -> None:
    """The other key, so neither is exercised only by construction."""
    with pytest.raises(InvariantViolationError, match="needs a strategy_key"):
        record(strategy_key="   ")


def test_a_naive_timestamp_is_refused() -> None:
    """Every instant in this system is UTC."""
    with pytest.raises(InvariantViolationError):
        record(asof=MADE_AT.replace(tzinfo=None))


def test_the_outcome_renders_as_one_or_zero() -> None:
    """The indicator the Brier score is computed against."""
    assert record(realised=True).outcome == Decimal(1)
    assert record(realised=False).outcome == Decimal(0)


def test_no_record_field_has_a_default() -> None:
    """Nothing arrives by omission."""
    for parameter in inspect.signature(ResolvedPrediction).parameters.values():
        assert parameter.default is inspect.Parameter.empty, parameter.name


# --------------------------------------------------------------------------
# The window
# --------------------------------------------------------------------------


def test_the_window_spans_the_earliest_and_latest_prediction() -> None:
    """Derived, so it cannot be stated wrongly."""
    records = (
        record(prediction_key="p-2", asof=MADE_AT + timedelta(days=10)),
        record(prediction_key="p-1", asof=MADE_AT),
        record(prediction_key="p-3", asof=MADE_AT + timedelta(days=4)),
    )

    window = window_over(records)

    assert window.start == MADE_AT
    assert window.end == MADE_AT + timedelta(days=10)


def test_the_window_over_no_records_is_refused() -> None:
    """A measurement over an empty sample is an absent one."""
    with pytest.raises(InvariantViolationError, match="no records"):
        window_over(())


def test_a_backwards_window_is_refused() -> None:
    """The guard is on the type as well as on the derivation."""
    with pytest.raises(InvariantViolationError, match="cannot end"):
        EvaluationWindow(start=ASOF, end=MADE_AT)


def test_the_window_renders_as_an_iso_span() -> None:
    """For a report, and stable across runs."""
    window = EvaluationWindow(start=MADE_AT, end=ASOF)

    assert window.rendered() == f"{MADE_AT.isoformat()}/{ASOF.isoformat()}"


# --------------------------------------------------------------------------
# Knowability
# --------------------------------------------------------------------------


def test_only_outcomes_knowable_at_the_instant_are_read() -> None:
    """The read that makes a calibration figure honest.

    Measuring as of 1 June on outcomes that surfaced on the 15th flatters every
    number computed from them, and nothing downstream can tell.
    """
    records = resolved_at(
        frame(
            (
                ("early", "s", "0.7", True, MADE_AT, ASOF - timedelta(days=30)),
                ("late", "s", "0.9", True, MADE_AT, ASOF + timedelta(days=14)),
            )
        ),
        ASOF,
    )

    assert [item.prediction_key for item in records] == ["early"]


def test_an_outcome_knowable_exactly_at_the_instant_is_read() -> None:
    """``asof`` IS the decision instant, so the comparison is ``<=``."""
    records = resolved_at(frame((("boundary", "s", "0.7", True, MADE_AT, ASOF),)), ASOF)

    assert [item.prediction_key for item in records] == ["boundary"]


def test_records_are_sorted_by_prediction_key() -> None:
    """Two reads over the same state produce the identical order — P8.1d."""
    rows = tuple(
        (key, "s", "0.7", True, MADE_AT, ASOF) for key in ("zulu", "alpha", "mike")
    )

    assert [item.prediction_key for item in resolved_at(frame(rows), ASOF)] == [
        "alpha",
        "mike",
        "zulu",
    ]


def test_a_frame_with_nothing_knowable_is_refused() -> None:
    """Every measurement over it would rest on nothing and look well-behaved."""
    with pytest.raises(InvariantViolationError, match="was knowable at"):
        resolved_at(
            frame((("late", "s", "0.7", True, MADE_AT, ASOF + timedelta(days=1)),)),
            ASOF,
        )


def test_a_frame_missing_a_column_is_refused() -> None:
    """A prediction cannot be scored against an outcome the frame does not carry."""
    partial = frame((("p-1", "s", "0.7", True, MADE_AT, ASOF),)).drop("realised")

    with pytest.raises(InvariantViolationError, match="missing"):
        resolved_at(partial, ASOF)


def test_a_frame_without_knowability_is_refused_by_the_shared_guard() -> None:
    """`qrp.knowability`'s own message, not a local restatement."""
    unguarded = frame((("p-1", "s", "0.7", True, MADE_AT, ASOF),)).drop(
        AVAILABLE_TS_COLUMN
    )

    with pytest.raises(InvariantViolationError, match="no 'available_ts' column"):
        resolved_at(unguarded, ASOF)


def test_a_naive_knowability_column_is_refused_by_the_shared_guard() -> None:
    """Proof it really is `qrp.knowability`'s guard and not a copy."""
    naive = frame((("p-1", "s", "0.7", True, MADE_AT, ASOF),)).with_columns(
        pl.col(AVAILABLE_TS_COLUMN).dt.replace_time_zone(None)
    )

    with pytest.raises(InvariantViolationError, match="timezone-naive"):
        resolved_at(naive, ASOF)


def test_a_naive_asof_is_refused() -> None:
    """Every instant in this system is UTC."""
    with pytest.raises(InvariantViolationError):
        resolved_at(
            frame((("p-1", "s", "0.7", True, MADE_AT, ASOF),)),
            ASOF.replace(tzinfo=None),
        )


def test_the_reader_calls_the_shared_guard_by_identity() -> None:
    """A local reimplementation would fail here rather than drift.

    ``qrp.evaluation`` cannot import ``qrp.data``, which is exactly why
    ADR-0013 Option B moved the guard into its own package.
    """
    import qrp.evaluation.records.prediction as module
    import qrp.knowability.guard as guard

    assert vars(module)["filter_to_knowable"] is guard.filter_to_knowable
    assert vars(module)["require_knowable_at_write"] is guard.require_knowable_at_write


def test_the_record_columns_are_the_fields_the_reader_builds() -> None:
    """One list, so the frame contract and the type cannot drift apart."""
    fields = set(ResolvedPrediction.__dataclass_fields__) - {"available_ts"}

    assert set(RECORD_COLUMNS) == fields
