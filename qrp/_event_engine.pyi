"""Type stubs for the Rust event engine (ROADMAP.md P8.1a).

The compiled extension is built from ``rust/event_engine`` by maturin and lands
here as ``qrp._event_engine`` — a **private compiled submodule of ``qrp``**, not
a new top-level package, so `.importlinter` contract 5's ``exhaustive`` order
needs no new layer. That was verified rather than assumed: contracts report 9/9
KEPT with the built extension present in the tree.

These stubs exist because ``mypy --strict`` cannot see inside a ``.pyd``/``.so``.
They are the FFI contract written down, and they must stay in step with
``rust/event_engine/src/lib.rs``;
``tests/architecture/test_event_engine_surface.py`` compares them against the
**runtime** surface so a drift fails rather than silently mistyping the boundary.

**There is deliberately no forward-peek declaration here** — no ``peek``, no
``remaining``, no ``__len__``, no ``is_empty``, no ``__getitem__``. A count of
what is still queued is information about the future even without its contents
(`architecture.md` §8.3).
"""

from __future__ import annotations

def version() -> str:
    """Return the crate version recorded in its ``Cargo.toml``."""

class DeliveredEvent:
    """One event the engine has delivered. Frozen and read-only."""

    @property
    def event_ts(self) -> int:
        """When the event occurred, nanoseconds since the Unix epoch."""

    @property
    def available_ts(self) -> int:
        """When the platform could first have known it."""

    @property
    def kind(self) -> str:
        """The event's stable kind name."""

    @property
    def payload(self) -> str:
        """The opaque payload, returned exactly as submitted."""

    @property
    def delivery_sequence(self) -> int:
        """Position in the **delivered** stream, from zero.

        Assigned on delivery, never on submission, so it is an output of the
        engine's ordering rather than an input to it.
        """

    def canonical(self) -> str:
        """Return the canonical string used for determinism hashing."""

class EventEngine:
    """Single-clock, ordered-delivery event engine."""

    def __init__(self) -> None:
        """Create an engine whose clock has not started."""

    def submit(self, event_ts: int, available_ts: int, kind: str, payload: str) -> None:
        """Submit one event.

        Raises:
            LeakageError: If ``available_ts > event_ts``, or if ``event_ts``
                precedes the clock. Both are **refused**, never filtered.
        """

    def __iter__(self) -> EventEngine:
        """Return the engine itself; the engine is the iterator."""

    def __next__(self) -> DeliveredEvent:
        """Deliver the next event in time order and advance the clock.

        Raises:
            StopIteration: When the queue is drained. The only exhaustion
                signal, because a count would leak the size of the future.
        """

    def now(self) -> int:
        """Return the current event time.

        Raises:
            LookupError: Before the first delivery. There is no default "now".
        """

    @property
    def delivered(self) -> int:
        """How many events have **already** been delivered."""

    @property
    def started(self) -> bool:
        """Whether the clock has started."""
