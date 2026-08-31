"""The signals-to-events converter, and the look-ahead it is built to refuse.

Three properties carry this module, and each is proved end to end rather than
per link:

1. **Knowability is a chain.** bar → feature → prediction → event → fill, with
   ``available_ts`` a maximum the whole way. A prediction stamped at its bar's
   open is refused, because that is the look-ahead that survives review.
2. **Determinism survives conversion.** Repeated runs and shuffled input produce
   byte-identical output. P8.1a proved this of the engine; the converter must
   not reintroduce what it removed.
3. **The output passes the provenance seam unmodified.** `net_of_cost` and
   `require_event_driven` are untouched. If a converted run could not pass them
   honestly, that was the stop condition, not something to work around.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

import pytest

from qrp.backtesting.conversion import (
    CONVERTED_KIND,
    BarWindow,
    ConvertedStream,
    Prediction,
    convert,
    gross_returns,
    is_converted,
)
from qrp.backtesting.golden import require_event_driven, run_reference
from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Currency, Money
from qrp.optimization.returns import net_of_cost

CAPITAL: Final = Money.of("1000000", Currency("USD"))

#: A bar that opens, closes, and becomes knowable at its close.
BAR: Final = BarWindow(open_ts=1_000, close_ts=2_000, available_ts=2_000)


def prediction(
    instrument: str,
    *,
    event_offset: int = 0,
    available_ts: int | None = None,
    feature_available_ts: int | None = None,
    bar: BarWindow = BAR,
    side: str = "BUY",
    realised_return: str = "0.0100",
) -> Prediction:
    """Build one prediction with a knowable-by-default chain.

    Args:
        instrument: The instrument.
        event_offset: Added to the prediction's availability, so a caller can
            place several predictions at distinct instants.
        available_ts: Override the prediction's own knowability.
        feature_available_ts: Override the features' knowability.
        bar: The originating bar.
        side: BUY or SELL.
        realised_return: The gross return, as an exact decimal string.

    Returns:
        The prediction.
    """
    features = (
        feature_available_ts if feature_available_ts is not None else bar.available_ts
    )
    own = available_ts if available_ts is not None else features + 100 + event_offset
    return Prediction(
        bar=bar,
        feature_available_ts=features,
        available_ts=own,
        instrument=instrument,
        side=side,
        quantity="100",
        price="50.00",
        depth="1000",
        queue_ahead="0",
        volatility="0.02",
        market_volume="100000",
        financed_days="1",
        realised_return=realised_return,
    )


def a_stream(count: int = 4) -> ConvertedStream:
    """Build a converted stream of distinct predictions.

    Args:
        count: How many.

    Returns:
        The stream.
    """
    return convert(
        [prediction(f"INST{index}", event_offset=index) for index in range(count)]
    )


# --- SV-2: knowability as a chain -------------------------------------------


def test_the_event_is_knowable_at_the_maximum_of_the_whole_chain() -> None:
    """A chain is knowable when its LAST link is, so the combinator is a max.

    A minimum or a mean would let an early link vouch for a late one, which is
    precisely how a prediction acquires an availability earlier than the data it
    was computed from.
    """
    late_features = BarWindow(open_ts=0, close_ts=100, available_ts=100)
    one = prediction(
        "AAPL", bar=late_features, feature_available_ts=250, available_ts=400
    )

    assert one.knowable_at == 400

    stream = convert([one, prediction("MSFT", event_offset=1)])
    converted = next(e for e in stream.events if e.instrument == "AAPL")

    assert converted.available_ts == 400
    assert converted.event_ts == 400


def test_a_prediction_stamped_at_its_bars_open_is_refused() -> None:
    """The hazard this module exists for, observed refusing.

    A model predicts FROM a bar and can only act AFTER it. Stamped at the open,
    the backtest trades on a decision nobody could have made — and nothing
    downstream looks wrong, which is why it is caught structurally.
    """
    bar = BarWindow(open_ts=1_000, close_ts=2_000, available_ts=2_000)

    with pytest.raises(InvariantViolationError, match="BAR-OPEN STAMP"):
        Prediction(
            bar=bar,
            feature_available_ts=1_000,
            available_ts=1_000,
            instrument="AAPL",
            side="BUY",
            quantity="100",
            price="50.00",
            depth="1000",
            queue_ahead="0",
            volatility="0.02",
            market_volume="100000",
            financed_days="1",
            realised_return="0.01",
        )


def test_features_may_not_precede_their_bar() -> None:
    """Link two of the chain, refused in its own right."""
    with pytest.raises(InvariantViolationError, match="BAR-OPEN STAMP"):
        prediction("AAPL", feature_available_ts=BAR.available_ts - 1)


def test_a_prediction_may_not_precede_its_features() -> None:
    """Link three of the chain, refused in its own right."""
    with pytest.raises(InvariantViolationError, match="before its own features"):
        prediction("AAPL", feature_available_ts=3_000, available_ts=2_999)


def test_a_bar_knowable_before_it_closes_is_refused() -> None:
    """Link one. Reading a bar before its final trade is the first leak."""
    with pytest.raises(InvariantViolationError, match="before it closes"):
        BarWindow(open_ts=0, close_ts=100, available_ts=99)


def test_a_bar_that_ends_before_it_starts_is_refused() -> None:
    """A degenerate window has no interior to compute anything from."""
    with pytest.raises(InvariantViolationError, match="closes after it opens"):
        BarWindow(open_ts=100, close_ts=100, available_ts=100)


def test_no_converted_event_decides_before_it_could_have_known() -> None:
    """The property the whole chain exists to produce, asserted on the output."""
    stream = a_stream(6)

    for event, source in zip(stream.events, stream.predictions, strict=True):
        assert event.event_ts >= source.bar.close_ts
        assert event.event_ts >= source.bar.available_ts
        assert event.event_ts >= source.feature_available_ts
        assert event.event_ts >= source.available_ts
        assert event.available_ts == event.event_ts


# --- SV-3: determinism ------------------------------------------------------


def test_conversion_is_byte_identical_when_repeated() -> None:
    """Same input, same output. No call counter, no wall clock, no unseeded draw."""
    predictions = [prediction(f"I{i}", event_offset=i) for i in range(8)]

    first = convert(predictions)
    second = convert(predictions)

    assert first.provenance == second.provenance
    assert first.events == second.events


def test_conversion_is_invariant_under_a_shuffled_input() -> None:
    """P8.1a's standard, carried across the conversion.

    The engine was proved deterministic under arbitrary arrival permutations
    with a content-derived tie-break. A converter that ordered by insertion
    index would hand that property back.
    """
    predictions = [prediction(f"I{i}", event_offset=i) for i in range(8)]
    # A FIXED permutation, not a seeded RNG. The point is that arrival order is
    # irrelevant, and a literal permutation says which order was tried; a seeded
    # draw would say only that some order was.
    permutation = (5, 0, 7, 2, 6, 1, 4, 3)
    shuffled = [predictions[index] for index in permutation]

    assert shuffled != predictions, "the permutation was a no-op"
    assert convert(shuffled).provenance == convert(predictions).provenance
    assert convert(shuffled).events == convert(predictions).events


def test_a_changed_prediction_changes_the_provenance() -> None:
    """The negative control: a digest equal for everything proves nothing."""
    base = [prediction(f"I{i}", event_offset=i) for i in range(4)]
    altered = [*base[:-1], prediction("I3", event_offset=3, side="SELL")]

    assert convert(base).provenance != convert(altered).provenance


def test_a_converted_run_is_deterministic_end_to_end() -> None:
    """Determinism has to survive the engine too, not only the conversion."""
    stream = a_stream(5)

    first = run_reference(stream.events)
    second = run_reference(stream.events)

    assert [row.total_cost for row in first.rows] == [
        row.total_cost for row in second.rows
    ]
    assert first.events_delivered == second.events_delivered


# --- SV-1: the seam, unmodified ---------------------------------------------


def test_a_converted_run_passes_the_provenance_seam() -> None:
    """`require_event_driven` admits it because it IS an event-driven run.

    Not because anything was relaxed. The converter produces the same
    `ReferenceRun` the fixture stream produces; only the events differ.
    """
    stream = a_stream(4)

    run = run_reference(stream.events)

    assert require_event_driven(run) is run


def test_a_converted_run_nets_through_net_of_cost_unmodified() -> None:
    """The whole point of the milestone, asserted end to end.

    Gross returns come from the predictions; costs come from the run's own
    measured figures. The series that results is the type a trial ledger reads,
    and it was constructed by the one constructor permitted to build it.
    """
    stream = a_stream(4)
    run = run_reference(stream.events)

    series = net_of_cost(gross_returns(run, stream), run, CAPITAL)

    assert series.observations == len(run.rows)
    assert series.events_delivered == run.events_delivered
    assert series.cost_drag > 0


def test_gross_returns_align_one_to_one_with_delivered_rows() -> None:
    """Misalignment nets one period's cost against another period's return."""
    stream = a_stream(6)
    run = run_reference(stream.events)

    assert len(gross_returns(run, stream)) == len(run.rows)


def test_a_run_from_another_stream_is_refused_rather_than_mispaired() -> None:
    """Length alignment cannot see identity; this does."""
    stream = a_stream(4)
    other = convert([prediction(f"OTHER{i}", event_offset=i) for i in range(4)])
    run = run_reference(other.events)

    with pytest.raises(InvariantViolationError, match="matches no prediction"):
        gross_returns(run, stream)


# --- U1.6: converted and fixture runs are distinguishable -------------------


def test_every_converted_event_carries_the_reserved_kind() -> None:
    """A reader has to be able to tell which stream produced a number."""
    stream = a_stream(3)

    assert all(event.kind == CONVERTED_KIND for event in stream.events)
    assert is_converted(stream.events)


def test_an_empty_stream_is_not_reported_as_converted() -> None:
    """``all()`` over nothing is True, which would make emptiness look converted."""
    assert not is_converted([])


# --- the collapse hazard ----------------------------------------------------


def test_two_predictions_the_engine_cannot_tell_apart_are_refused() -> None:
    """`run_reference` keys a DICT on the payload, so duplicates COLLAPSE.

    The run then delivers fewer rows than it was given, and the symptom appears
    much later as a misaligned gross series. Refused here, where the cause is.
    """
    one = prediction("AAPL", event_offset=0)

    with pytest.raises(InvariantViolationError, match="cannot tell apart"):
        convert([one, one])


def test_an_empty_prediction_set_is_refused() -> None:
    """An empty run nets to a series NetReturnSeries refuses; say so here."""
    with pytest.raises(InvariantViolationError, match="at least one prediction"):
        convert([])


def test_a_prediction_without_an_instrument_is_refused() -> None:
    """An unnamed instrument cannot be aligned back to anything."""
    with pytest.raises(InvariantViolationError, match="names its instrument"):
        prediction("  ")


def test_the_stream_reports_its_size() -> None:
    """Trivial, and it is the number a report quotes."""
    assert a_stream(7).size == 7


def test_gross_returns_are_the_predictions_own_returns() -> None:
    """Gross, not net. Netting here would double-count the run's costs."""
    predictions = [
        prediction("A", event_offset=0, realised_return="0.0300"),
        prediction("B", event_offset=1, realised_return="-0.0100"),
    ]
    stream = convert(predictions)
    run = run_reference(stream.events)

    assert set(gross_returns(run, stream)) == {Decimal("0.0300"), Decimal("-0.0100")}
