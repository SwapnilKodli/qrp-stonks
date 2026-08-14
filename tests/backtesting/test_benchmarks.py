"""Measured cost of the event engine across the FFI boundary, with no budget pinned.

`governance.md` §8.8 pins a performance budget with its invocation **and** its
environment, and `scripts/check_performance_budgets.py` refuses to compare across
machines. **No CI run has ever executed**, so a budget pinned here would carry a
fingerprint nothing has corroborated. The numbers are recorded; no gate reads
them.

Only the FFI-crossing half of `roadmap.md` P8.1a T7 is here. The criterion half
is **not** implemented, and `docs/event_engine.md` records why.
"""

from __future__ import annotations

from typing import Final

from pytest_benchmark.fixture import BenchmarkFixture

from qrp._event_engine import EventEngine

#: Timestamps repeat every four events, so the tie-break comparator is exercised
#: rather than bypassed by a strictly increasing stream.
STREAM: Final = tuple(
    (index // 4, index // 4, f"kind{index % 3}", f"payload{index % 7}")
    for index in range(10_000)
)


def _submit_and_drain() -> int:
    """Submit ten thousand events and deliver all of them.

    Returns:
        The number delivered.
    """
    engine = EventEngine()
    for event_ts, available_ts, kind, payload in STREAM:
        engine.submit(event_ts, available_ts, kind, payload)
    return sum(1 for _ in engine)


def test_submitting_and_draining_ten_thousand_events(
    benchmark: BenchmarkFixture,
) -> None:
    """The whole hot path, measured across the PyO3 boundary.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    assert benchmark(_submit_and_drain) == len(STREAM)


def test_submitting_one_event(benchmark: BenchmarkFixture) -> None:
    """One boundary crossing in isolation, so the per-call cost is visible.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    engine = EventEngine()
    counter = iter(range(10_000_000))

    def submit() -> None:
        """Submit one event at a strictly increasing timestamp."""
        index = next(counter)
        engine.submit(index, index, "bar", "AAA")

    benchmark(submit)

    assert engine.delivered == 0
