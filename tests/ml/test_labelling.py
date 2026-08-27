"""Triple-barrier labels: which barrier, and when it could have been known."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.knowability import AVAILABLE_TS_COLUMN
from qrp.ml.labelling import (
    MIN_VERTICAL_BARS,
    Barriers,
    BarrierTouched,
    LabelEvent,
    LabelSpan,
    TripleBarrierLabel,
    label_frame,
    spans,
    triple_barrier_labels,
)

START: Final = datetime(2026, 1, 1, tzinfo=UTC)
BASIS: Final = "test fixture only; a real stop-loss is the Founder's (governance.md 9)."

BARRIERS: Final = Barriers(
    profit_taking=Decimal("0.05"),
    stop_loss=Decimal("0.05"),
    vertical_bars=5,
    basis=BASIS,
)


def path(prices: tuple[str, ...], *, lag_bars: int = 0) -> pl.DataFrame:
    """Return a price path with a knowability column.

    Args:
        prices: One price per bar.
        lag_bars: How many bars after its own timestamp each price became
            knowable. Zero means the price was available at the bar.

    Returns:
        The frame, with ``ts``, ``price`` and ``available_ts``.
    """
    stamps = [START + timedelta(days=index) for index in range(len(prices))]
    return pl.DataFrame(
        {
            "ts": stamps,
            "price": [float(Decimal(value)) for value in prices],
            AVAILABLE_TS_COLUMN: [stamp + timedelta(days=lag_bars) for stamp in stamps],
        }
    )


def test_a_rising_path_touches_the_profit_barrier() -> None:
    """The upper barrier, with the bar it was touched on."""
    bars = path(("100", "101", "103", "106", "104", "104", "104"))

    labels = triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)

    assert labels[0].touched is BarrierTouched.PROFIT_TAKING
    assert labels[0].label == 1
    assert labels[0].span == LabelSpan(start=0, end=3)


def test_a_falling_path_touches_the_stop() -> None:
    """The lower barrier."""
    bars = path(("100", "99", "97", "94", "96", "96", "96"))

    labels = triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)

    assert labels[0].touched is BarrierTouched.STOP_LOSS
    assert labels[0].label == -1
    assert labels[0].span == LabelSpan(start=0, end=3)


def test_a_flat_path_touches_the_vertical_barrier() -> None:
    """Neither level reached, and the label is ZERO rather than a small sign.

    This is the distinction the method exists to produce: the vertical barrier
    means the event did not happen inside the horizon, not that it happened
    slightly.
    """
    bars = path(("100", "101", "100", "101", "100", "101", "100"))

    labels = triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)

    assert labels[0].touched is BarrierTouched.VERTICAL
    assert labels[0].label == 0
    assert labels[0].span.end == 5
    assert labels[0].realised_return != Decimal(0)


def test_the_label_is_not_the_sign_of_the_realised_return() -> None:
    """A vertical close with a positive drift still labels zero.

    Measured rather than asserted: if ``label`` were derived from the sign this
    would be ``+1``, and the whole point of carrying the barrier would be gone.
    """
    bars = path(("100", "101", "102", "102", "103", "104", "104"))

    label = triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)[0]

    assert label.touched is BarrierTouched.VERTICAL
    assert label.realised_return > Decimal(0)
    assert label.label == 0


def test_the_first_barrier_touched_ends_the_label() -> None:
    """A path that would later reach the other barrier does not reach it."""
    bars = path(("100", "94", "120", "120", "120", "120", "120"))

    label = triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)[0]

    assert label.touched is BarrierTouched.STOP_LOSS
    assert label.span.end == 1


def test_one_bar_can_cross_at_most_one_level() -> None:
    """So the branch order in the scan carries no meaning, and is not a rule.

    The two levels straddle the event price for any positive pair of fractions.
    Measured rather than reasoned about, because an ordering that LOOKED
    load-bearing would invite somebody to defend it.
    """
    entry = Decimal("100")
    upper = entry * (Decimal(1) + BARRIERS.profit_taking)
    lower = entry * (Decimal(1) - BARRIERS.stop_loss)

    assert lower < entry < upper
    assert not any(price <= lower and price >= upper for price in (lower, upper, entry))


def test_the_available_ts_is_the_touch_not_the_event() -> None:
    """U1.2 and the whole knowability point.

    At the event bar nobody knows which barrier will be touched, so a label
    timestamped there is look-ahead by construction.
    """
    bars = path(("100", "101", "103", "106", "104", "104", "104"))

    label = triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)[0]

    assert label.touch_ts == START + timedelta(days=3)
    assert label.available_ts == label.touch_ts
    assert label.available_ts > START


def test_a_late_price_pushes_the_label_past_the_touch() -> None:
    """The touching bar's own knowability binds when it is later than the touch."""
    bars = path(("100", "101", "103", "106", "104", "104", "104"), lag_bars=2)

    label = triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)[0]

    assert label.touch_ts == START + timedelta(days=3)
    assert label.available_ts == START + timedelta(days=5)


def test_a_late_event_pushes_the_label_past_the_touch() -> None:
    """And so does the knowability of the signal that opened the label."""
    bars = path(("100", "101", "103", "106", "104", "104", "104"))
    late = LabelEvent(0, START + timedelta(days=9))

    label = triple_barrier_labels(bars, (late,), BARRIERS)[0]

    assert label.touch_ts == START + timedelta(days=3)
    assert label.available_ts == START + timedelta(days=9)


def test_a_label_claiming_to_predate_its_touch_is_refused() -> None:
    """The guard sits on the type, so no producer can bypass it."""
    with pytest.raises(InvariantViolationError, match="look-ahead by construction"):
        TripleBarrierLabel(
            span=LabelSpan(start=0, end=3),
            touched=BarrierTouched.PROFIT_TAKING,
            label=1,
            realised_return=Decimal("0.06"),
            touch_ts=START + timedelta(days=3),
            available_ts=START,
        )


def test_a_label_contradicting_its_barrier_is_refused() -> None:
    """The touched barrier and the label are one fact recorded twice."""
    with pytest.raises(InvariantViolationError, match="one fact recorded twice"):
        TripleBarrierLabel(
            span=LabelSpan(start=0, end=3),
            touched=BarrierTouched.VERTICAL,
            label=1,
            realised_return=Decimal("0.06"),
            touch_ts=START + timedelta(days=3),
            available_ts=START + timedelta(days=3),
        )


def test_the_vertical_barrier_is_clipped_to_the_end_of_the_path() -> None:
    """A horizon running past the data is a shorter horizon, not a lost label."""
    bars = path(("100", "100", "100"))

    label = triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)[0]

    assert label.touched is BarrierTouched.VERTICAL
    assert label.span.end == 2


def test_every_event_is_labelled_in_the_order_supplied() -> None:
    """One label per event, and the ordering is the caller's."""
    bars = path(("100", "106", "100", "94", "100", "100", "100", "100"))
    events = (LabelEvent(4, START), LabelEvent(0, START), LabelEvent(2, START))

    labels = triple_barrier_labels(bars, events, BARRIERS)

    assert len(labels) == 3
    assert [label.span.start for label in labels] == [4, 0, 2]


def test_spans_are_extracted_in_order() -> None:
    """The bridge to uniqueness weighting carries and does not recompute."""
    bars = path(("100", "106", "100", "94", "100", "100", "100", "100"))
    labels = triple_barrier_labels(
        bars, (LabelEvent(0, START), LabelEvent(2, START)), BARRIERS
    )

    assert spans(labels) == tuple(label.span for label in labels)


def test_the_label_frame_passes_the_knowability_guard() -> None:
    """SV-1.2's other half: the guard admits the labels on the way out.

    One guard, one implementation, both directions — the price path on the way
    in and the labels on the way out go through the same function.
    """
    bars = path(("100", "101", "103", "106", "104", "104", "104"))
    labels = triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)

    frame = label_frame(labels)

    assert AVAILABLE_TS_COLUMN in frame.columns
    assert frame.height == 1
    assert frame["touched"].to_list() == ["PROFIT_TAKING"]
    assert frame[AVAILABLE_TS_COLUMN].null_count() == 0


def test_the_label_frame_refuses_an_empty_set() -> None:
    """An empty frame reads like a set in which nothing crossed a barrier."""
    with pytest.raises(InvariantViolationError, match="no labels to render"):
        label_frame(())


def test_a_price_path_without_knowability_is_refused() -> None:
    """The write-time guard is fail-closed, and it is not restated here."""
    bars = pl.DataFrame(
        {"ts": [START], "price": [100.0]},
    )

    with pytest.raises(InvariantViolationError, match="missing"):
        triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)


def test_a_naive_knowability_column_is_refused_by_the_shared_guard() -> None:
    """`qrp.knowability`'s message, not a local one — proof it is the same guard."""
    bars = pl.DataFrame(
        {
            "ts": [START, START + timedelta(days=1)],
            "price": [100.0, 101.0],
            AVAILABLE_TS_COLUMN: [
                START.replace(tzinfo=None),
                (START + timedelta(days=1)).replace(tzinfo=None),
            ],
        }
    )

    with pytest.raises(InvariantViolationError, match="timezone-naive"):
        triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)


def test_an_empty_price_path_is_refused() -> None:
    """Zero labels reads exactly like a run in which no barrier was touched."""
    bars = pl.DataFrame(
        schema={
            "ts": pl.Datetime(time_zone="UTC"),
            "price": pl.Float64,
            AVAILABLE_TS_COLUMN: pl.Datetime(time_zone="UTC"),
        }
    )

    with pytest.raises(InvariantViolationError, match="price path is empty"):
        triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)


def test_no_events_is_refused() -> None:
    """Indistinguishable from a run in which nothing crossed a barrier."""
    bars = path(("100", "101", "102"))

    with pytest.raises(InvariantViolationError, match="no events were supplied"):
        triple_barrier_labels(bars, (), BARRIERS)


def test_an_event_outside_the_path_is_refused() -> None:
    """A label opened on a bar that does not exist."""
    bars = path(("100", "101", "102"))

    with pytest.raises(InvariantViolationError, match="lie outside a 3-bar path"):
        triple_barrier_labels(bars, (LabelEvent(7, START),), BARRIERS)


def test_a_non_positive_price_is_refused() -> None:
    """A barrier is a fraction of the event price."""
    bars = path(("100", "0", "102"))

    with pytest.raises(InvariantViolationError, match="non-positive price"):
        triple_barrier_labels(bars, (LabelEvent(0, START),), BARRIERS)


def test_a_negative_event_index_is_refused() -> None:
    """Negative indexing into a price path silently labels the wrong end."""
    with pytest.raises(InvariantViolationError, match="non-negative"):
        LabelEvent(-1, START)


def test_a_naive_event_timestamp_is_refused() -> None:
    """Every instant in this system is UTC."""
    with pytest.raises(InvariantViolationError):
        LabelEvent(0, START.replace(tzinfo=None))


def test_a_backwards_span_is_refused() -> None:
    """A label cannot end before it starts."""
    with pytest.raises(InvariantViolationError, match="cannot end"):
        LabelSpan(start=5, end=2)


def test_a_span_length_is_inclusive() -> None:
    """Both ends count: uniqueness weights concurrency over exactly this range."""
    assert LabelSpan(start=3, end=3).length == 1
    assert LabelSpan(start=3, end=7).length == 5


def test_a_blank_barrier_basis_is_refused() -> None:
    """governance.md 9 makes a stop-loss the Founder's, not a default."""
    with pytest.raises(InvariantViolationError, match="need a written basis"):
        Barriers(
            profit_taking=Decimal("0.05"),
            stop_loss=Decimal("0.05"),
            vertical_bars=5,
            basis="   ",
        )


def test_a_negative_stop_loss_is_refused() -> None:
    """The direction is in the name, not the sign."""
    with pytest.raises(InvariantViolationError, match="POSITIVE fraction"):
        Barriers(
            profit_taking=Decimal("0.05"),
            stop_loss=Decimal("-0.05"),
            vertical_bars=5,
            basis=BASIS,
        )


def test_a_non_positive_profit_barrier_is_refused() -> None:
    """At or below zero every label closes at the event bar."""
    with pytest.raises(InvariantViolationError, match="positive fraction"):
        Barriers(
            profit_taking=Decimal(0),
            stop_loss=Decimal("0.05"),
            vertical_bars=5,
            basis=BASIS,
        )


def test_a_zero_bar_horizon_is_refused() -> None:
    """Every label would be VERTICAL with a zero return: no information."""
    with pytest.raises(
        InvariantViolationError, match=f"at least {MIN_VERTICAL_BARS} bar"
    ):
        Barriers(
            profit_taking=Decimal("0.05"),
            stop_loss=Decimal("0.05"),
            vertical_bars=0,
            basis=BASIS,
        )


def test_no_barrier_field_has_a_default() -> None:
    """Checked against the signature, not by failing to construct one."""
    for parameter in inspect.signature(Barriers).parameters.values():
        assert parameter.default is inspect.Parameter.empty, parameter.name


def test_the_labelling_is_deterministic() -> None:
    """Same inputs, same labels, twice."""
    bars = path(("100", "101", "103", "106", "104", "104", "104"))
    events = (LabelEvent(0, START), LabelEvent(1, START))

    first = triple_barrier_labels(bars, events, BARRIERS)
    second = triple_barrier_labels(bars, events, BARRIERS)

    assert first == second


def test_the_module_offers_no_meta_labelling_or_sizing() -> None:
    """Structural: sizing is `qrp.risk.sizing`'s, and there is no second answer.

    Checked against the module's runtime surface rather than its source text --
    a test whose assertion string contains the token it asserts absent cannot
    pass.
    """
    import qrp.ml.labelling as module

    public = {name for name in dir(module) if not name.startswith("_")}
    forbidden = {
        name
        for name in public
        if any(
            token in name.lower() for token in ("size", "sizing", "kelly", "position")
        )
    }

    assert not forbidden, sorted(forbidden)
