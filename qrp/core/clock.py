"""The single monotonic event clock.

Time enters the platform through this port and nowhere else. No module in
``qrp.core`` calls ``datetime.now()``: a domain object that reads the wall clock is
nondeterministic, cannot be replayed, and behaves differently in a backtest than
in production — the research-to-production skew the whole architecture exists to
prevent (architecture.md 1.2, 8.3).

Only the Protocol lives here. ``roadmap.md`` M1.1 T3 names "sim + wall"
implementations, but a wall clock performs I/O against the host, and
``qrp.core`` is I/O-free by contract. The implementations therefore belong to the
runtimes that own them:

- a simulation clock driven by the replay event queue — ``qrp.backtesting``,
  roadmap.md P8.1;
- a wall clock — ``qrp.live``, roadmap.md P11.1.

Tests use a deterministic fake declared in ``tests/``.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from qrp.core.event import Timestamp


@runtime_checkable
class Clock(Protocol):
    """Source of the platform's single monotonic event time.

    Implementations must honour two contracts that the type system cannot express:

    **Monotonicity.** Successive calls to :meth:`now` never return an earlier
    instant than a previous call. A backwards step reorders events and is how
    look-ahead enters a replay unnoticed; detecting one should raise
    :class:`~qrp.core.exceptions.MonotonicityViolationError`.

    **No forward peek.** A component may observe only events with
    ``event_ts <= now()``. There is deliberately no ``peek``, ``advance_to`` or
    ``next_event`` method on this Protocol: an API that can see the future makes
    look-ahead available to any caller, and no downstream validation recovers the
    guarantee once it exists (architecture.md 8.3).

    Implemented by ``qrp.backtesting`` (roadmap.md P8.1) and ``qrp.live``
    (roadmap.md P11.1).
    """

    def now(self) -> Timestamp:
        """Return the current event time.

        Returns:
            A timezone-aware UTC timestamp, never earlier than any previously
            returned value.
        """
        ...
