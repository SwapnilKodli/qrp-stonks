"""ATR-based sizing caps — `roadmap.md` P7.1 T3's remaining half.

`architecture.md` §9.2 lists *ATR-based sizing* as a **pre-trade** control
alongside *fractional Kelly + hard caps*. M6.1b built the second under ratified
ADR-0024; this is the first, and it is deliberately not a second capping
mechanism.

Composition, not duplication
----------------------------

:func:`atr_capped` takes the :class:`~qrp.core.sizing.PositionCap` already in
force and returns **the same type**, tightened when volatility says the position
should be smaller and returned unchanged when it does not. It cannot loosen a
cap, because ``PositionCap`` has no widening path and this function reaches for
:meth:`~qrp.core.sizing.PositionCap.tighten` or for nothing.

Two caps that each decide a maximum independently is the ADR-0024 failure shape:
*two implementations of one cap do not raise when they disagree*. There is one
cap object, and this narrows it.

The rule
--------

Wilder (1978) defines the true range of a bar as
``max(high - low, |high - prev_close|, |low - prev_close|)`` and ATR as its
recursive smoothing ``ATR_t = (ATR_{t-1} * (n - 1) + TR_t) / n``, seeded with the
simple mean of the first ``n`` true ranges. Both are implemented exactly as
stated; the period ``n`` is configured.

Sizing follows from a stop distance rather than from a volatility target: if a
position is exited at ``multiple * ATR`` against it, and at most
``risk_per_trade`` of equity may be lost when that happens, then the position may
be at most ``risk_per_trade * price / (multiple * ATR)`` of the book. Every one
of ``multiple``, ``risk_per_trade`` and the period is a **Founder parameter read
from configuration with no default** (`governance.md` §9).

This is the *volatility-of-the-instrument* constraint, distinct from M6.1b's
volatility **targeting**, which scales the whole book toward a portfolio-level
target. The two answer different questions and both bind.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from qrp.core.bar import Bar
from qrp.core.exceptions import InvariantViolationError
from qrp.core.sizing import PositionCap


@dataclass(frozen=True, slots=True)
class ATRSettings:
    """The ATR sizing parameters, every one required.

    Attributes:
        period: Wilder's ``n``. At least two — a one-bar "average" is the bar.
        multiple: How many ATRs the stop sits away from entry.
        risk_per_trade: Fraction of equity risked when that stop is hit.

    Raises:
        InvariantViolationError: If the period is below two, or either fraction
            is not strictly positive.
    """

    period: int
    multiple: Decimal
    risk_per_trade: Decimal

    def __post_init__(self) -> None:
        """Validate the parameters.

        Raises:
            InvariantViolationError: If any parameter is out of range.
        """
        if self.period < 2:
            raise InvariantViolationError(
                f"an ATR period must be at least two bars; got {self.period}. A "
                f"one-bar average is that bar's true range, which carries none of "
                f"the smoothing the measure exists for."
            )
        if self.multiple <= 0:
            raise InvariantViolationError(
                f"the ATR stop multiple must be strictly positive; got "
                f"{self.multiple}. A zero multiple places the stop at the entry "
                f"price, which implies an unbounded position."
            )
        if self.risk_per_trade <= 0:
            raise InvariantViolationError(
                f"risk per trade must be strictly positive; got "
                f"{self.risk_per_trade}. A zero risk budget forbids every "
                f"position, which is a kill switch and belongs in ROADMAP.md "
                f"P7.1b rather than in a sizing parameter."
            )


def true_range(bar: Bar, previous_close: Decimal) -> Decimal:
    """Return Wilder's true range for one bar.

    ``max(high - low, |high - prev_close|, |low - prev_close|)``. The two gap
    terms are what make it a *true* range: an overnight gap moves the instrument
    without appearing in the bar's own high-minus-low.

    Args:
        bar: The bar.
        previous_close: The prior bar's close.

    Returns:
        The true range, non-negative.
    """
    high = bar.high.amount
    low = bar.low.amount
    return max(high - low, abs(high - previous_close), abs(low - previous_close))


def average_true_range(bars: Sequence[Bar], period: int) -> Decimal:
    """Return Wilder's ATR over a bar series.

    Seeded with the simple mean of the first ``period`` true ranges, then
    smoothed recursively as ``(ATR_prev * (n - 1) + TR) / n`` — Wilder's own
    definition, not the simple rolling mean it is often confused with.

    Args:
        bars: Bars in chronological order.
        period: Wilder's ``n``.

    Returns:
        The ATR at the final bar.

    Raises:
        InvariantViolationError: If there are too few bars to seed the average.
            Returning a partial-window figure would present an ATR computed from
            three bars as though it were an ATR(14).
    """
    if len(bars) < period + 1:
        raise InvariantViolationError(
            f"an ATR({period}) needs at least {period + 1} bars — {period} true "
            f"ranges plus the close each is measured against — but {len(bars)} "
            f"were supplied. A partial window would report a short-sample figure "
            f"under a long-sample name."
        )
    ranges = [
        true_range(bar, bars[index].close.amount)
        for index, bar in enumerate(bars[1:], start=0)
    ]
    seed = sum(ranges[:period], Decimal(0)) / Decimal(period)
    current = seed
    for value in ranges[period:]:
        current = (current * Decimal(period - 1) + value) / Decimal(period)
    return current


def atr_position_fraction(
    atr: Decimal, price: Decimal, settings: ATRSettings
) -> Decimal:
    """Return the largest position fraction an ATR stop permits.

    ``risk_per_trade * price / (multiple * atr)``.

    Args:
        atr: The average true range, in price units.
        price: The instrument's price.
        settings: The configured ATR parameters.

    Returns:
        The implied maximum share of the book.

    Raises:
        InvariantViolationError: If the ATR or the price is not strictly
            positive. A zero ATR implies an infinite position, which is the one
            arithmetic outcome a sizing rule must never return quietly.
    """
    if atr <= 0:
        raise InvariantViolationError(
            f"an ATR must be strictly positive to size against; got {atr}. A zero "
            f"range means the stop distance is zero, and the rule then implies an "
            f"unbounded position — an instrument that has not moved is not an "
            f"instrument that cannot move."
        )
    if price <= 0:
        raise InvariantViolationError(
            f"a price must be strictly positive to size against; got {price}."
        )
    return settings.risk_per_trade * price / (settings.multiple * atr)


def atr_capped(
    cap: PositionCap, atr: Decimal, price: Decimal, settings: ATRSettings
) -> PositionCap:
    """Return the position cap, tightened if the ATR rule is stricter.

    **Composes M6.1b's cap; never replaces it.** When the ATR rule is looser than
    the cap in force, the cap is returned unchanged — the rule cannot widen
    anything, because the only mutator reachable from here is
    :meth:`~qrp.core.sizing.PositionCap.tighten`.

    Args:
        cap: The position cap currently in force.
        atr: The instrument's average true range.
        price: The instrument's price.
        settings: The configured ATR parameters.

    Returns:
        The same cap, or a strictly tighter one.
    """
    implied = atr_position_fraction(atr, price, settings)
    if implied >= cap.fraction:
        return cap
    return cap.tighten(implied)
