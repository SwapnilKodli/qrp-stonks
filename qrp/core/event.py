"""The bitemporal event base type.

Every observation entering the platform carries two distinct timestamps:

``event_ts``
    When the thing became true in the world.
``available_ts``
    When the platform could first have known it.

Keeping them separate is the structural defence against look-ahead
(ARCHITECTURE.md 8.3). A 10-K's period of report and its EDGAR dissemination time
are weeks apart; a macro series is revised long after the period it describes. A
backtest that filters on ``event_ts`` silently trades on information nobody had.

``available_ts >= event_ts`` is enforced at construction, so an artifact that
claims to have been knowable before it happened cannot exist as a value.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from qrp.core.exceptions import InvariantViolationError, LeakageError

# Type alias for the platform's single timestamp representation. Always
# timezone-aware and always UTC: a naive datetime has no defined instant, and a
# local-time datetime is ambiguous across a DST boundary.
Timestamp = datetime


def require_utc(value: Timestamp, field_name: str) -> Timestamp:
    """Validate that a timestamp is timezone-aware and UTC.

    Args:
        value: The timestamp to check.
        field_name: Field name, used in the error message.

    Returns:
        The validated timestamp.

    Raises:
        InvariantViolationError: If the value is naive or not in UTC.
    """
    if not isinstance(value, datetime):
        raise InvariantViolationError(
            f"{field_name} must be a datetime; got {type(value).__name__}"
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvariantViolationError(
            f"{field_name} must be timezone-aware UTC; got naive {value!r}. A naive "
            f"datetime has no defined instant, so event ordering is undefined."
        )
    if value.utcoffset() != UTC.utcoffset(None):
        raise InvariantViolationError(
            f"{field_name} must be UTC; got offset {value.utcoffset()}. The platform "
            f"runs on a single monotonic UTC event clock (ARCHITECTURE.md 8.3)."
        )
    return value


@dataclass(frozen=True, slots=True, kw_only=True)
class Event:
    """Base type for anything observed at a point in time.

    This is the one sanctioned single-level inheritance in the domain kernel
    outside the exception hierarchy: a ``Bar`` and a ``Fill`` *are* events on the
    bus (ARCHITECTURE.md 4.1, 5.2). CONTRIBUTING.md 8 forbids *deep* hierarchies,
    not the ubiquitous language's own taxonomy.

    Attributes:
        event_ts: When the event occurred, timezone-aware UTC.
        available_ts: When the platform could first have known it, UTC.

    Raises:
        InvariantViolationError: If either timestamp is naive or not UTC.
        LeakageError: If ``available_ts`` precedes ``event_ts``.
    """

    event_ts: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate both timestamps and their ordering."""
        require_utc(self.event_ts, "event_ts")
        require_utc(self.available_ts, "available_ts")
        if self.available_ts < self.event_ts:
            raise LeakageError(
                f"available_ts {self.available_ts.isoformat()} precedes event_ts "
                f"{self.event_ts.isoformat()}: the platform cannot have known this "
                f"before it happened. See ARCHITECTURE.md 8.3."
            )

    def is_available_at(self, asof: Timestamp) -> bool:
        """Report whether this event was knowable at a decision instant.

        Args:
            asof: The decision timestamp, equal to ``decision_ts``
                (ARCHITECTURE.md 6.3).

        Returns:
            ``True`` if ``available_ts <= asof``.
        """
        return self.available_ts <= require_utc(asof, "asof")
