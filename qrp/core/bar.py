"""The OHLCV bar.

A ``Bar`` is an :class:`~qrp.core.event.Event`, so it carries the bitemporal
timestamp pair and inherits the ``available_ts >= event_ts`` guard. Prices are
:class:`~qrp.core.money.Money` and volume is an exact ``Decimal``; no float ever
enters a bar.

Bars are constructed keyword-only. The OHLCV shape is irreducible — a bar with the
open elided is not a bar — so the fields stay flat rather than being wrapped in a
further value object, and ``kw_only`` keeps every call site self-documenting.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from qrp.core.event import Event
from qrp.core.exceptions import (
    CurrencyMismatchError,
    FloatPrecisionError,
    InvariantViolationError,
)
from qrp.core.instrument import Instrument
from qrp.core.money import Money


@dataclass(frozen=True, slots=True, kw_only=True)
class Bar(Event):
    """An open-high-low-close-volume bar over one instrument.

    Attributes:
        instrument: The instrument the bar describes.
        open: First traded price in the interval.
        high: Highest traded price in the interval.
        low: Lowest traded price in the interval.
        close: Last traded price in the interval.
        volume: Traded quantity over the interval, exact and non-negative.

    Raises:
        InvariantViolationError: If the OHLC ordering is violated or volume is
            negative.
        CurrencyMismatchError: If the four prices are not all in one currency.
        FloatPrecisionError: If volume is supplied as a float.
        LeakageError: If ``available_ts`` precedes ``event_ts``.
    """

    instrument: Instrument
    open: Money
    high: Money
    low: Money
    close: Money
    volume: Decimal

    def __post_init__(self) -> None:
        """Validate timestamps, price ordering, currency agreement and volume."""
        # Explicit base dispatch, not zero-argument `super()`. `slots=True` makes
        # the dataclass decorator build a replacement class object, so the
        # `__class__` cell that zero-argument `super()` closes over still refers to
        # the pre-slots class and raises TypeError at runtime.
        Event.__post_init__(self)
        self._require_single_currency()
        self._require_price_ordering()
        self._require_valid_volume()

    def _require_single_currency(self) -> None:
        """Reject a bar whose prices span more than one currency.

        Raises:
            CurrencyMismatchError: If the four prices disagree on currency.
        """
        currencies = {p.currency for p in (self.open, self.high, self.low, self.close)}
        if len(currencies) != 1:
            raise CurrencyMismatchError(
                f"a Bar's four prices must share one currency; got {sorted(currencies)}"
            )

    def _require_price_ordering(self) -> None:
        """Reject a bar whose high and low do not bound open and close.

        Raises:
            InvariantViolationError: If ``low <= open, close <= high`` does not hold.
        """
        if self.low > self.high:
            raise InvariantViolationError(
                f"Bar low {self.low} exceeds high {self.high} for "
                f"{self.instrument.symbol} at {self.event_ts.isoformat()}"
            )
        for name, price in (("open", self.open), ("close", self.close)):
            if price < self.low or price > self.high:
                raise InvariantViolationError(
                    f"Bar {name} {price} lies outside [low {self.low}, high "
                    f"{self.high}] for {self.instrument.symbol} at "
                    f"{self.event_ts.isoformat()}"
                )

    def _require_valid_volume(self) -> None:
        """Reject a non-exact or negative volume.

        Raises:
            FloatPrecisionError: If volume is a float.
            InvariantViolationError: If volume is not a finite non-negative Decimal.
        """
        if isinstance(self.volume, float):
            raise FloatPrecisionError(
                f"Bar volume must be exact; got float {self.volume!r}"
            )
        if not isinstance(self.volume, Decimal):
            raise InvariantViolationError(
                f"Bar volume must be a Decimal; got {type(self.volume).__name__}"
            )
        if not self.volume.is_finite() or self.volume < 0:
            raise InvariantViolationError(
                f"Bar volume must be finite and non-negative; got {self.volume}"
            )
