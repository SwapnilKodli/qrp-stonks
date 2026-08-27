"""Corporate actions as versioned, as-of factor transformations.

**Raw prices are immutable.** A split is never written back over the price series
it affects; it is stored as a fact with its own bitemporal triple, and the
adjustment factor is computed and applied **at read time**, as-of the requested
instant (architecture.md 6.3).

Two properties follow, and both are the point:

1. **A corporate action announced after ``asof`` cannot affect a read as-of that
   date.** `roadmap.md` M2.1 names "corporate-action look-ahead" as a failure
   mode. Destructive adjustment causes it directly: once prices are rewritten,
   every historical read sees a split that had not been announced yet, and the
   backtest quietly trades on it.
2. **Re-running an old backtest still works.** Because the raw series never
   changed, a read as-of a past date returns what it returned then, no matter how
   many actions have occurred since.

Factors are exact :class:`~decimal.Decimal`, never float: they multiply through a
whole price history, so a representation error compounds across every bar.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import FloatPrecisionError, InvariantViolationError
from qrp.core.instrument import InstrumentId

#: The identity factor: applied when no action is knowable and effective.
NO_ADJUSTMENT: Final = Decimal(1)


class CorporateActionKind(StrEnum):
    """The kinds of action this store adjusts for."""

    SPLIT = "split"
    DIVIDEND = "dividend"
    SPINOFF = "spinoff"


@dataclass(frozen=True, slots=True, kw_only=True)
class CorporateAction:
    """One corporate action, stored as a versioned fact.

    Attributes:
        instrument_id: The affected instrument.
        kind: The kind of action.
        factor: The multiplicative price-adjustment factor, exact and strictly
            positive. A 2-for-1 split is ``0.5``.
        event_ts: The ex-date — when the action took effect in the world.
        available_ts: When the action was announced, and therefore when the
            platform could first have known of it. A split is **announced before
            its ex-date**, so this routinely precedes ``event_ts``. That ordering
            is normal rather than a leak — the guard is ``available_ts <= asof``,
            which does not require the two to be ordered.
        tx_ts: When the platform recorded it.

    Raises:
        FloatPrecisionError: If ``factor`` is a float.
        InvariantViolationError: If ``factor`` is not finite and positive.
    """

    instrument_id: InstrumentId
    kind: CorporateActionKind
    factor: Decimal
    event_ts: Timestamp
    available_ts: Timestamp
    tx_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the factor and the timestamps."""
        if isinstance(self.factor, float):
            raise FloatPrecisionError(
                f"corporate-action factor must be exact; got float {self.factor!r}. "
                f"Factors multiply through an entire price history, so binary "
                f"representation error compounds across every bar."
            )
        if not isinstance(self.factor, Decimal):
            raise InvariantViolationError(
                f"factor must be a Decimal; got {type(self.factor).__name__}"
            )
        if not self.factor.is_finite() or self.factor <= 0:
            raise InvariantViolationError(
                f"factor must be finite and strictly positive; got {self.factor}"
            )
        require_utc(self.event_ts, "event_ts")
        require_utc(self.available_ts, "available_ts")
        require_utc(self.tx_ts, "tx_ts")


def knowable_actions(
    actions: Iterable[CorporateAction], asof: Timestamp
) -> tuple[CorporateAction, ...]:
    """Select the actions the platform could have known about at ``asof``.

    Filters on ``available_ts`` — announcement time — not on the ex-date. An
    action with a future ex-date that has already been announced *is* knowable and
    is included; one announced after ``asof`` is not, whatever its ex-date.

    Args:
        actions: The full action history.
        asof: The decision instant. Mandatory; there is no default.

    Returns:
        The knowable actions, ordered deterministically.
    """
    require_utc(asof, "asof")
    return tuple(
        sorted(
            (action for action in actions if action.available_ts <= asof),
            key=lambda action: (action.event_ts, action.tx_ts),
        )
    )


def cumulative_factor(
    actions: Iterable[CorporateAction], asof: Timestamp, event_ts: Timestamp
) -> Decimal:
    """Compute the adjustment factor applying to a bar at ``event_ts``.

    A bar is adjusted by every action that was **knowable** by ``asof`` and whose
    ex-date falls **after** the bar. Actions before the bar are already reflected
    in the price as it traded.

    Args:
        actions: The action history for the instrument.
        asof: The decision instant. Mandatory; there is no default.
        event_ts: The valid time of the bar being adjusted.

    Returns:
        The product of the applicable factors, or :data:`NO_ADJUSTMENT` when none
        apply. Multiplication is exact, so the result is order-independent.
    """
    require_utc(event_ts, "event_ts")
    factor = NO_ADJUSTMENT
    for action in knowable_actions(actions, asof):
        if action.event_ts > event_ts:
            factor *= action.factor
    return factor
