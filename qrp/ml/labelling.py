"""Triple-barrier labelling — `roadmap.md` P12.4 T2, `skill.md` §6.

Three barriers around each event: a profit-taking level above, a stop-loss level
below, and a **vertical** (time) barrier at a fixed horizon. Whichever is touched
first ends the label, and the label records **which one**.

Why the touched barrier is carried, not just the sign
------------------------------------------------------

A fixed-horizon label says only *"up or down after N bars"*. The triple-barrier
method exists because that question is the wrong one: a position that reached its
profit target on bar 3 and a position that drifted up by a basis point over 40
bars are not the same outcome, and a position that stopped out is not the same
event as one that simply ran out of time.

So :class:`TripleBarrierLabel` carries :class:`BarrierTouched`. **Collapsing the
vertical barrier into a signed return discards exactly the distinction the method
exists to produce** — the vertical barrier means *nothing happened in time*, and
a model trained on its sign is being taught to predict noise.

Knowability: a label knows its outcome when the barrier is touched
--------------------------------------------------------------------

`architecture.md` §5.2 makes ``asof ≡ decision_ts``, and a label timestamped at
the event bar is look-ahead by construction: at the event bar nobody knows which
barrier will be touched.

:attr:`TripleBarrierLabel.available_ts` is therefore the **latest** of

* the timestamp of the bar that touched a barrier,
* the ``available_ts`` of that bar — the price itself may have arrived late, and
* the ``available_ts`` of the event that opened the label.

:class:`TripleBarrierLabel` refuses to be constructed with anything earlier, and
:func:`label_frame` hands the result to
:func:`~qrp.knowability.require_knowable_at_write` so a label frame is guarded on
the way out by the same function that guards a price frame on the way in. The
guard is `qrp/knowability`'s and is imported, never restated — ADR-0013 Option B.

Where it stops being valid — `skill.md` Core Axiom 5
------------------------------------------------------

**One price per bar understates barrier touches.** A bar whose intrabar range
crossed a level but whose recorded price did not is labelled as if the level was
never reached, so a genuine profit-take or stop-out becomes a ``VERTICAL``. That
is a real bias in both directions rather than a conservative choice: it misses
stop-outs as readily as profit-takes, and it gets worse as the bars get coarser.
Labelling against a high/low path would remove it, and would introduce the
intrabar-ordering ambiguity this design does not have. **Neither is free; this
module takes the one whose cost is stateable.**

What this does not do
---------------------

**No meta-labelling, and no side prediction.** López de Prado's meta-labelling
layer answers *"given a side, how much"*; sizing is `qrp.risk.sizing`'s and
`skill.md` §9's fractional Kelly, and a second answer to that question living in
a labelling module is how two sizing rules come to disagree.

**No barrier is defaulted.** `governance.md` §9 makes risk parameters
non-delegable and a stop-loss is one. :class:`Barriers` refuses a blank basis for
the same reason a monitoring threshold does.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

import polars as pl

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.knowability import AVAILABLE_TS_COLUMN, require_knowable_at_write

#: The bar-timestamp column a price path carries.
TIMESTAMP_COLUMN: Final = "ts"

#: The price column a price path carries.
PRICE_COLUMN: Final = "price"

#: The shortest vertical barrier that can be reached. **One bar.** A zero-bar
#: horizon is touched at the event itself, so every label would be VERTICAL with
#: a zero return -- a labelling run that produced no information, reported as a
#: complete one.
MIN_VERTICAL_BARS: Final = 1


class BarrierTouched(StrEnum):
    """Which barrier ended the label.

    Carried on every label because the three are **different events**, not three
    values of one. See this module's docstring.
    """

    #: The upper barrier: the position reached its profit target.
    PROFIT_TAKING = "PROFIT_TAKING"

    #: The lower barrier: the position was stopped out.
    STOP_LOSS = "STOP_LOSS"

    #: The time barrier: neither level was reached inside the horizon. **Not a
    #: small profit or a small loss** -- an absence of the event being labelled.
    VERTICAL = "VERTICAL"


@dataclass(frozen=True, slots=True)
class Barriers:
    """The three levels, none of them defaulted.

    Attributes:
        profit_taking: Upward move, as a positive fraction of the event price,
            at which the label closes with ``PROFIT_TAKING``.
        stop_loss: Downward move, as a **positive** fraction, at which the label
            closes with ``STOP_LOSS``. Positive so that a sign error is a type
            error rather than a barrier that can never be touched.
        vertical_bars: How many bars after the event the time barrier sits.
        basis: Why these levels. Required and non-blank: a stop-loss is a risk
            parameter, `governance.md` §9 makes those non-delegable, and a level
            nobody wrote a reason for is a placeholder wearing a decision's
            clothes.

    Raises:
        InvariantViolationError: If a level is non-positive, if the horizon is
            below :data:`MIN_VERTICAL_BARS`, or if the basis is blank.
    """

    profit_taking: Decimal
    stop_loss: Decimal
    vertical_bars: int
    basis: str

    def __post_init__(self) -> None:
        """Validate the barriers.

        Raises:
            InvariantViolationError: If any level could never be touched, or the
                basis is blank.
        """
        if not self.basis.strip():
            raise InvariantViolationError(
                "triple-barrier levels need a written basis. A stop-loss is a "
                "risk parameter and governance.md 9 makes those non-delegable; "
                "a level that arrived without anyone choosing it decides when a "
                "training label calls a position a loss."
            )
        if self.profit_taking <= 0:
            raise InvariantViolationError(
                f"the profit-taking barrier must be a positive fraction; got "
                f"{self.profit_taking}. At or below zero it is touched at the "
                f"event bar, so every label would close immediately."
            )
        if self.stop_loss <= 0:
            raise InvariantViolationError(
                f"the stop-loss barrier must be a POSITIVE fraction -- the "
                f"direction is in the name, not the sign; got {self.stop_loss}. "
                f"A negative value places the stop above the entry, where it can "
                f"never be touched by a falling price."
            )
        if self.vertical_bars < MIN_VERTICAL_BARS:
            raise InvariantViolationError(
                f"the vertical barrier must sit at least {MIN_VERTICAL_BARS} bar "
                f"after the event; got {self.vertical_bars}. At zero it is "
                f"touched at the event itself, so every label is VERTICAL with a "
                f"zero return -- a run that produced no information, reported as "
                f"a complete one."
            )


@dataclass(frozen=True, slots=True)
class LabelEvent:
    """One event to label: where it sits in the series, and when it was knowable.

    Attributes:
        index: Position in the price path. The label opens at this bar's price.
        available_ts: When the platform could first have known this event —
            typically the knowability of the feature or signal that produced it.
            Carried because the label's own knowability can never precede it.

    Raises:
        InvariantViolationError: If the index is negative or the timestamp is
            not UTC.
    """

    index: int
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the event.

        Raises:
            InvariantViolationError: If the index is negative or the timestamp
                is naive.
        """
        if self.index < 0:
            raise InvariantViolationError(
                f"an event index must be non-negative; got {self.index}."
            )
        require_utc(self.available_ts, "available_ts")


@dataclass(frozen=True, slots=True)
class LabelSpan:
    """The stretch of the series one label occupies, as half-open ``[start, end]``.

    Both ends inclusive: the label is influenced by every bar from the event to
    the touch, and :mod:`qrp.ml.validation.uniqueness` counts concurrency over
    exactly that range.

    Attributes:
        start: The event bar.
        end: The bar that touched a barrier.

    Raises:
        InvariantViolationError: If the span runs backwards.
    """

    start: int
    end: int

    def __post_init__(self) -> None:
        """Validate the span.

        Raises:
            InvariantViolationError: If it runs backwards.
        """
        if self.end < self.start:
            raise InvariantViolationError(
                f"a label span cannot end ({self.end}) before it starts ({self.start})."
            )

    @property
    def length(self) -> int:
        """Return how many bars the label occupies.

        Returns:
            The inclusive bar count.
        """
        return self.end - self.start + 1


@dataclass(frozen=True, slots=True)
class TripleBarrierLabel:
    """One labelled event, carrying which barrier ended it and when it was known.

    Attributes:
        span: Event bar to touch bar.
        touched: Which barrier closed the label. **Not derivable from the sign**
            — see the module docstring.
        label: ``+1`` for profit-taking, ``-1`` for a stop-out, ``0`` for the
            vertical barrier. Zero rather than the sign of a small return: the
            vertical barrier means the event did not happen inside the horizon.
        realised_return: The return from the event price to the touch price, as
            a fraction. Reported for every barrier, including the vertical one,
            because a reader who wants the drift is entitled to it — but it is
            never what :attr:`label` is derived from.
        touch_ts: The timestamp of the bar that touched a barrier.
        available_ts: The latest of the touch timestamp, the touching bar's own
            knowability and the event's. **A label knows its outcome only when
            the barrier is touched.**

    Raises:
        InvariantViolationError: If the timestamps are not UTC, if
            ``available_ts`` precedes ``touch_ts``, or if the label and the
            touched barrier disagree.
    """

    span: LabelSpan
    touched: BarrierTouched
    label: int
    realised_return: Decimal
    touch_ts: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the label and its knowability.

        Raises:
            InvariantViolationError: If the label contradicts the barrier or the
                knowability precedes the touch.
        """
        require_utc(self.touch_ts, "touch_ts")
        require_utc(self.available_ts, "available_ts")
        expected = _LABEL_FOR_BARRIER[self.touched]
        if self.label != expected:
            raise InvariantViolationError(
                f"a label closed by {self.touched.value} carries label "
                f"{self.label}, but that barrier means {expected}. The touched "
                f"barrier and the label are one fact recorded twice, and two "
                f"readings of one fact is how a training set learns the wrong "
                f"one."
            )
        if self.available_ts < self.touch_ts:
            raise InvariantViolationError(
                f"this label claims to have been knowable at "
                f"{self.available_ts.isoformat()}, before the barrier was "
                f"touched at {self.touch_ts.isoformat()}. A label timestamped "
                f"at or before its event is look-ahead by construction: at the "
                f"event bar nobody knows which barrier will be touched "
                f"(architecture.md 5.2, asof is the decision instant)."
            )

    @property
    def bars_to_touch(self) -> int:
        """Return how many bars elapsed between the event and the touch.

        Zero means the barrier was touched on the event bar itself, which the
        vertical barrier's :data:`MIN_VERTICAL_BARS` floor makes impossible for
        a time barrier but not for a price one.

        Returns:
            ``span.end - span.start``.
        """
        return self.span.end - self.span.start


#: What each barrier means as a label. One mapping, read off in one place, so a
#: conditional cannot drift from the enum -- the ``qrp.core.order`` precedent.
_LABEL_FOR_BARRIER: Final[dict[BarrierTouched, int]] = {
    BarrierTouched.PROFIT_TAKING: 1,
    BarrierTouched.STOP_LOSS: -1,
    BarrierTouched.VERTICAL: 0,
}


def _require_price_path(bars: pl.DataFrame) -> None:
    """Refuse a price path this module cannot label.

    Args:
        bars: The price path.

    Raises:
        InvariantViolationError: If a required column is missing, if the frame
            is empty, or if the knowability column is unusable.
    """
    missing = sorted(
        {TIMESTAMP_COLUMN, PRICE_COLUMN, AVAILABLE_TS_COLUMN} - set(bars.columns)
    )
    if missing:
        raise InvariantViolationError(
            f"the price path is missing {missing}. Labelling needs a bar "
            f"timestamp, a price and the knowability of each row."
        )
    if not bars.height:
        raise InvariantViolationError(
            "the price path is empty. Labelling over no bars produces no labels, "
            "which reads exactly like a run in which no barrier was touched."
        )
    # The write-time guard, imported from qrp.knowability rather than restated
    # (ADR-0013 Option B). Fail-closed: a bar whose knowability cannot be
    # established can never be filtered correctly afterwards.
    require_knowable_at_write(bars)


def triple_barrier_labels(
    bars: pl.DataFrame, events: tuple[LabelEvent, ...], barriers: Barriers
) -> tuple[TripleBarrierLabel, ...]:
    """Label each event by whichever barrier its price path touches first.

    Scans forward from the event bar to the vertical barrier, closing on the
    first bar whose price crosses a level. The two levels straddle the event
    price, so one bar can cross at most one of them and there is no tie to
    resolve.

    Args:
        bars: The price path, with ``ts``, ``price`` and ``available_ts``.
        events: Which bars to label. Must lie inside the path.
        barriers: The three levels.

    Returns:
        One label per event, in the order supplied.

    Raises:
        InvariantViolationError: If the path is unusable, if there are no
            events, or if an event lies outside the path.
    """
    _require_price_path(bars)
    if not events:
        raise InvariantViolationError(
            "no events were supplied. A labelling run over zero events produces "
            "zero labels, which is indistinguishable from a run in which nothing "
            "crossed a barrier."
        )
    height = bars.height
    outside = sorted(event.index for event in events if event.index >= height)
    if outside:
        raise InvariantViolationError(
            f"these event indices lie outside a {height}-bar path: {outside}."
        )

    timestamps = bars[TIMESTAMP_COLUMN].to_list()
    knowable = bars[AVAILABLE_TS_COLUMN].to_list()
    prices = [Decimal(str(value)) for value in bars[PRICE_COLUMN].to_list()]
    non_positive = sorted({index for index, p in enumerate(prices) if p <= 0})
    if non_positive:
        raise InvariantViolationError(
            f"these bars carry a non-positive price: {non_positive}. A barrier "
            f"is a fraction of the event price, so a zero or negative price "
            f"makes every level meaningless rather than merely wrong."
        )

    return tuple(
        _label_one(event, barriers, prices, timestamps, knowable, height)
        for event in events
    )


def _label_one(
    event: LabelEvent,
    barriers: Barriers,
    prices: list[Decimal],
    timestamps: list[Timestamp],
    knowable: list[Timestamp],
    height: int,
) -> TripleBarrierLabel:
    """Label one event.

    Args:
        event: The event to label.
        barriers: The three levels.
        prices: The price path.
        timestamps: The bar timestamps.
        knowable: Each bar's ``available_ts``.
        height: How many bars the path holds.

    Returns:
        The label.
    """
    entry = prices[event.index]
    upper = entry * (Decimal(1) + barriers.profit_taking)
    lower = entry * (Decimal(1) - barriers.stop_loss)
    # The vertical barrier is clipped to the end of the path. A horizon running
    # past the data is a SHORTER horizon, not a missing label: the last bar is
    # the last moment anything could have been observed, so that is where the
    # time barrier actually falls.
    vertical = min(event.index + barriers.vertical_bars, height - 1)

    touched = BarrierTouched.VERTICAL
    touch_index = vertical
    for index in range(event.index + 1, vertical + 1):
        price = prices[index]
        # The two levels straddle the event price -- `lower < entry < upper` for
        # any positive pair of fractions -- so these branches are mutually
        # exclusive and their order carries no meaning. Stated because an order
        # that LOOKED load-bearing would invite somebody to defend it.
        if price <= lower:
            touched, touch_index = BarrierTouched.STOP_LOSS, index
            break
        if price >= upper:
            touched, touch_index = BarrierTouched.PROFIT_TAKING, index
            break

    touch_ts = timestamps[touch_index]
    return TripleBarrierLabel(
        span=LabelSpan(start=event.index, end=touch_index),
        touched=touched,
        label=_LABEL_FOR_BARRIER[touched],
        realised_return=(prices[touch_index] - entry) / entry,
        touch_ts=touch_ts,
        available_ts=max(touch_ts, knowable[touch_index], event.available_ts),
    )


def label_frame(labels: tuple[TripleBarrierLabel, ...]) -> pl.DataFrame:
    """Render labels as a frame the knowability guard has admitted.

    The same :func:`~qrp.knowability.require_knowable_at_write` that guards a
    price path on the way in guards the labels on the way out — one guard, one
    implementation, both directions (ADR-0013).

    Args:
        labels: The labels.

    Returns:
        A frame with one row per label, carrying ``available_ts``.

    Raises:
        InvariantViolationError: If there are no labels, or the guard refuses.
    """
    if not labels:
        raise InvariantViolationError(
            "no labels to render. An empty label frame reads like a labelled "
            "set in which nothing crossed a barrier."
        )
    frame = pl.DataFrame(
        {
            "event_index": [label.span.start for label in labels],
            "touch_index": [label.span.end for label in labels],
            "touched": [label.touched.value for label in labels],
            "label": [label.label for label in labels],
            "realised_return": [str(label.realised_return) for label in labels],
            "touch_ts": [label.touch_ts for label in labels],
            AVAILABLE_TS_COLUMN: [label.available_ts for label in labels],
        }
    )
    return require_knowable_at_write(frame)


def spans(labels: tuple[TripleBarrierLabel, ...]) -> tuple[LabelSpan, ...]:
    """Return the label spans, for uniqueness weighting.

    Args:
        labels: The labels.

    Returns:
        One span per label, in the order supplied.
    """
    return tuple(label.span for label in labels)
