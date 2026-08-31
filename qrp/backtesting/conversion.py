"""Turn a model's predictions into the event stream the reference engine replays.

**This module translates. It does not simulate.** `run_reference` already accepts
an arbitrary event stream, an arbitrary cost model and an arbitrary fill policy;
the engine imposes its own content-derived delivery order; `net_of_cost` already
nets a gross series against measured costs. The only thing missing between a
fitted model and a decidable result was the translation, so the only thing here
is the translation. There is no fill logic, no cost logic and no engine.

Why this is the last structural gap
-----------------------------------

`qrp/ml/baselines.py` ships every selection with an :class:`UncountedSearch`
mark, and the mark was honest: `TrialLedger.evaluate` takes a
:class:`~qrp.optimization.returns.NetReturnSeries`, only
:func:`~qrp.optimization.returns.net_of_cost` constructs one, and it demands a
:class:`~qrp.backtesting.golden.ReferenceRun`. Nothing turned predictions into
events, so no baseline fit could reach the ledger. That chain closes here.

The hazard this module is designed against
------------------------------------------

A model predicts *from* a bar and can only act *after* it. Stamping a prediction
with the bar's **open** produces a backtest that trades on a decision nobody
could have made — and it fails no test that is not specifically looking for it,
because every downstream number stays plausible. `skill.md` §11 names exactly
this shape.

So knowability is carried as a **chain**, not per link. A prediction declares the
bar it came from, when its features became knowable, and when it itself became
knowable; each is refused if it precedes the one before it; and the event's
``available_ts`` is the **maximum** over the whole chain. The event's decision
time is that same maximum, so a converted run can never decide before it could
have known.

Determinism
-----------

P8.1a proved the engine deterministic under arbitrary arrival permutations with a
content-derived tie-break, and this module must not reintroduce order dependence.
There is **no insertion index, no call counter, no wall-clock read and no unseeded
draw** here. The emitted stream is ordered by a digest of each event's own
content, so shuffling the input cannot change the output.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.backtesting.golden import ReferenceEvent, ReferenceRun
from qrp.core.exceptions import InvariantViolationError

#: The ``kind`` every converted event carries, and no fixture event may.
#:
#: `run_reference` builds its engine payload from instrument, side, quantity,
#: price and event time — **not** from ``kind`` — so this does not disturb
#: delivery order or the golden master. It is what makes a converted stream
#: distinguishable from the committed reference stream, which matters because a
#: reader has to be able to tell which of the two produced a number.
CONVERTED_KIND: Final = "model.prediction"

#: Separator for the content digest. Chosen not to occur in a timestamp, a
#: decimal string or an instrument symbol, so two different field splits cannot
#: produce one digest.
_DIGEST_SEPARATOR: Final = "\x1f"


@dataclass(frozen=True, slots=True)
class BarWindow:
    """The bar a prediction was computed from, and when it became knowable.

    Attributes:
        open_ts: The bar's opening instant, in engine time units.
        close_ts: The bar's closing instant. A bar is not complete before it.
        available_ts: When the completed bar became readable by the platform.
            At or after ``close_ts`` — a bar cannot be published before it ends.

    Raises:
        InvariantViolationError: If the window is degenerate or its availability
            precedes its close.
    """

    open_ts: int
    close_ts: int
    available_ts: int

    def __post_init__(self) -> None:
        """Refuse a bar that ends before it starts or is known before it ends.

        Raises:
            InvariantViolationError: If either ordering is violated.
        """
        if self.close_ts <= self.open_ts:
            raise InvariantViolationError(
                f"a bar closes after it opens; got open_ts={self.open_ts} and "
                f"close_ts={self.close_ts}. A zero-or-negative-width bar has no "
                f"interior, so anything computed 'from' it was computed from "
                f"nothing."
            )
        if self.available_ts < self.close_ts:
            raise InvariantViolationError(
                f"a bar cannot be knowable before it closes; got "
                f"available_ts={self.available_ts} against close_ts="
                f"{self.close_ts}. Reading a bar before its final trade is "
                f"look-ahead at the very first link of the chain "
                f"(architecture.md 8.3; skill.md 8)."
            )


@dataclass(frozen=True, slots=True)
class Prediction:
    """One model output and the knowability of everything it was computed from.

    The market context fields are the ones :class:`ReferenceEvent` needs. They
    are carried, not invented: the converter never fabricates depth, volatility
    or volume, because a translation that supplied its own market state would be
    a simulator.

    Attributes:
        bar: The bar this was computed from.
        feature_available_ts: When the features derived from that bar became
            knowable. At or after the bar's own availability.
        available_ts: When this prediction became knowable. At or after the
            features'. **This is the field that catches the bar-open stamp.**
        instrument: The instrument.
        side: ``BUY`` or ``SELL``.
        quantity: Order quantity, as an exact decimal string.
        price: Reference price, as an exact decimal string.
        depth: Available depth at that price.
        queue_ahead: Queue position ahead of this order.
        volatility: Volatility input to the cost model.
        market_volume: Market volume input to the cost model.
        financed_days: Financing days input to the cost model.
        realised_return: The return the position actually earned over the
            holding period, as a fraction of capital and **gross of costs** —
            costs are subtracted by `net_of_cost` from the run's measured
            figures, never here.

    Raises:
        InvariantViolationError: If the knowability chain runs backwards.
    """

    bar: BarWindow
    feature_available_ts: int
    available_ts: int
    instrument: str
    side: str
    quantity: str
    price: str
    depth: str
    queue_ahead: str
    volatility: str
    market_volume: str
    financed_days: str
    realised_return: str

    def __post_init__(self) -> None:
        """Refuse a prediction knowable before the things it was computed from.

        Raises:
            InvariantViolationError: If any link precedes the one before it.
                The bar-open case is called out by name in the message, because
                it is the one that survives review.
        """
        if self.feature_available_ts < self.bar.available_ts:
            raise InvariantViolationError(
                f"features cannot be knowable before the bar they are computed "
                f"from; got feature_available_ts={self.feature_available_ts} "
                f"against bar.available_ts={self.bar.available_ts} (the bar "
                f"opens at {self.bar.open_ts} and closes at "
                f"{self.bar.close_ts}). THIS IS THE CHECK A BAR-OPEN STAMP "
                f"TRIPS: a feature or prediction dated at its bar's open claims "
                f"knowledge of a bar that had not finished, so the backtest "
                f"would trade on a decision nobody could have made -- and every "
                f"number downstream of it stays plausible, which is why it is "
                f"refused structurally rather than looked for "
                f"(skill.md 11; architecture.md 8.3)."
            )
        if self.available_ts < self.feature_available_ts:
            raise InvariantViolationError(
                f"a prediction cannot be knowable before its own features; got "
                f"available_ts={self.available_ts} against "
                f"feature_available_ts={self.feature_available_ts}. Same "
                f"look-ahead one link further along the chain."
            )
        # There is deliberately NO `available_ts < bar.close_ts` check here.
        # BarWindow already forces available_ts >= close_ts, and the two checks
        # above chain from it, so such a branch could never execute. Writing it
        # would look like a third guarantee and be dead code -- the eighth
        # instance of an unreachable branch in this repository, and the reason
        # `qrp/optimization/baseline_comparison.py` lost its MIN_HELD_OUT test.
        if not self.instrument.strip():
            raise InvariantViolationError("a prediction names its instrument")

    @property
    def knowable_at(self) -> int:
        """Return the instant the whole chain was knowable.

        The **maximum** over bar, features and prediction. A maximum is the only
        correct combinator: a chain is knowable when its last link is, and taking
        a minimum or an average would let an early link vouch for a late one.

        Returns:
            The instant.
        """
        return max(self.bar.available_ts, self.feature_available_ts, self.available_ts)


@dataclass(frozen=True, slots=True)
class ConvertedStream:
    """Events converted from predictions, with the provenance to say so.

    Attributes:
        events: The stream, in a content-derived order. Submission order is
            irrelevant to `run_reference`, which imposes its own; the ordering
            here exists so that *this function* is deterministic under a
            shuffled input rather than to influence delivery.
        predictions: The predictions each event came from, in the same order,
            so a caller can align a run's rows back to what produced them.
        provenance: A digest over the whole converted stream. Two conversions of
            the same predictions produce the same value; any change to any
            prediction changes it.
    """

    events: tuple[ReferenceEvent, ...]
    predictions: tuple[Prediction, ...]
    provenance: str

    @property
    def size(self) -> int:
        """Return how many events the stream carries.

        Returns:
            The count.
        """
        return len(self.events)


def _content_digest(event: ReferenceEvent) -> str:
    """Return a digest over one event's own content.

    Used as the emission order. Content-derived for the reason P8.1a's tie-break
    is: an insertion index or a call counter would make the output depend on the
    order the caller happened to supply, which is the order dependence this
    module must not reintroduce.

    Args:
        event: The event.

    Returns:
        A hex digest.
    """
    fields = (
        str(event.event_ts),
        str(event.available_ts),
        event.kind,
        event.instrument,
        event.side,
        event.quantity,
        event.price,
        event.depth,
        event.queue_ahead,
        event.volatility,
        event.market_volume,
        event.financed_days,
    )
    return hashlib.sha256(_DIGEST_SEPARATOR.join(fields).encode("utf-8")).hexdigest()


def _delivery_key(event: ReferenceEvent) -> tuple[str, int]:
    """Return the pair that must identify one converted event uniquely.

    Two constraints meet here and the tighter one wins.

    ``golden._payload`` joins instrument, side, quantity, price and event time,
    and `run_reference` builds a **dict** keyed on it -- so two events agreeing
    on all five collapse into one and the run silently delivers fewer rows than
    it was given. Separately, :class:`~qrp.backtesting.golden.ReferenceRow`
    records only ``instrument`` and ``event_ts`` of the event that produced it,
    so that pair is all a caller has to align a row back to its prediction.

    Requiring the **pair** to be unique satisfies both: it implies payload
    uniqueness, and it makes alignment exact rather than best-effort.

    Args:
        event: The event.

    Returns:
        The key.
    """
    return (event.instrument, event.event_ts)


def convert(predictions: Sequence[Prediction]) -> ConvertedStream:
    """Translate predictions into an event stream `run_reference` accepts.

    Args:
        predictions: The model's outputs. Order is irrelevant.

    Returns:
        The converted stream.

    Raises:
        InvariantViolationError: If the stream is empty, or if two predictions
            would produce events indistinguishable to the engine's payload.
    """
    if not predictions:
        raise InvariantViolationError(
            "a converted stream needs at least one prediction. An empty stream "
            "produces an empty run, and an empty run nets to a series that "
            "NetReturnSeries refuses -- reported here, where the cause is."
        )

    events = tuple(
        ReferenceEvent(
            event_ts=prediction.knowable_at,
            available_ts=prediction.knowable_at,
            kind=CONVERTED_KIND,
            instrument=prediction.instrument,
            price=prediction.price,
            quantity=prediction.quantity,
            side=prediction.side,
            depth=prediction.depth,
            queue_ahead=prediction.queue_ahead,
            volatility=prediction.volatility,
            market_volume=prediction.market_volume,
            financed_days=prediction.financed_days,
        )
        for prediction in predictions
    )

    keys = [_delivery_key(event) for event in events]
    if len(set(keys)) != len(keys):
        duplicated = sorted({key for key in keys if keys.count(key) > 1})
        raise InvariantViolationError(
            f"{len(keys) - len(set(keys))} prediction(s) convert to events the "
            f"engine cannot tell apart. run_reference keys its recovery dict on "
            f"(instrument, side, quantity, price, event_ts), so duplicates "
            f"COLLAPSE and the run delivers fewer rows than it was given -- "
            f"which surfaces later as a misaligned gross series rather than as "
            f"the duplicate it is. Colliding keys: {duplicated}."
        )

    paired = sorted(
        zip(events, predictions, strict=True), key=lambda pair: _content_digest(pair[0])
    )
    ordered_events = tuple(event for event, _ in paired)
    ordered_predictions = tuple(prediction for _, prediction in paired)
    provenance = hashlib.sha256(
        _DIGEST_SEPARATOR.join(_content_digest(e) for e in ordered_events).encode()
    ).hexdigest()

    return ConvertedStream(
        events=ordered_events,
        predictions=ordered_predictions,
        provenance=provenance,
    )


def is_converted(events: Sequence[ReferenceEvent]) -> bool:
    """Whether a stream was produced by this converter.

    Args:
        events: The stream.

    Returns:
        True if every event carries :data:`CONVERTED_KIND`.
    """
    return bool(events) and all(event.kind == CONVERTED_KIND for event in events)


def gross_returns(run: ReferenceRun, stream: ConvertedStream) -> tuple[Decimal, ...]:
    """Align a run's delivered rows back to their predictions' gross returns.

    **Gross, deliberately.** Costs are subtracted by
    :func:`~qrp.optimization.returns.net_of_cost` from the run's own measured
    figures. Subtracting them here as well would double-count them, and doing it
    *instead* would bypass the provenance seam.

    Args:
        run: The run produced from ``stream.events``.
        stream: The stream those events came from.

    Returns:
        Gross returns in the run's delivery order, aligned one to one with rows.

    Raises:
        InvariantViolationError: If a delivered row matches no prediction in this
            stream, which means the run came from a different one.
    """
    by_key = {
        _delivery_key(event): prediction
        for event, prediction in zip(stream.events, stream.predictions, strict=True)
    }
    aligned: list[Decimal] = []
    for row in run.rows:
        prediction = by_key.get((row.instrument, row.event_ts))
        if prediction is None:
            raise InvariantViolationError(
                f"a delivered row at event_ts={row.event_ts} for "
                f"{row.instrument} matches no prediction in this stream, so the "
                f"run was produced from a different one. Pairing them anyway "
                f"would net one period's cost against another period's return, "
                f"which is the misalignment net_of_cost refuses on length and "
                f"cannot see on identity."
            )
        aligned.append(Decimal(prediction.realised_return))
    return tuple(aligned)
