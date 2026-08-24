"""Measured cost of the order runtime, with no budget pinned.

`governance.md` §8.8 pins a performance budget with its invocation **and** its
environment, and ``scripts/check_performance_budgets.py`` refuses to compare
across machines. **No CI run has ever executed**, so a budget pinned here would
carry a fingerprint nothing has corroborated. The numbers are recorded; no gate
reads them.

The three §7 asks: one transition, one id derivation, one reconciliation pass.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.core.order import Order, OrderState, derive_client_order_id, transition
from qrp.execution import ManagedOrder, OrderManager, reconcile
from qrp.risk.limits import BookState
from tests.execution.conftest import (
    CountingPort,
    book_state,
    intent,
    order_from,
    risk_gate,
)

BOOK: Final = book_state()


def _acked() -> ManagedOrder:
    """Return an order walked to ``ACKED``.

    Returns:
        The managed order.
    """
    managed = ManagedOrder(order=order_from(intent(quantity=1000)))
    for state in (
        OrderState.VALIDATED,
        OrderState.RISK_APPROVED,
        OrderState.SUBMITTED,
        OrderState.ACKED,
    ):
        managed = managed.advance(state)
    return managed


def _populated(size: int) -> tuple[OrderManager, tuple[Order, ...]]:
    """Return a runtime holding ``size`` working orders, and the broker's view.

    Args:
        size: How many orders to place.

    Returns:
        The manager and the orders a broker would report.
    """
    manager = OrderManager(execution=CountingPort(), risk=risk_gate())
    placed = [
        manager.place(order_from(intent(sequence=index)), BOOK).order.order
        for index in range(size)
    ]
    return manager, tuple(placed)


def test_one_legal_transition(benchmark: BenchmarkFixture) -> None:
    """The FSM's own cost, with the table lookup and the frozen copy.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    order = _acked().order

    benchmark(transition, order, OrderState.FILLED)


def test_one_client_order_id_derivation(benchmark: BenchmarkFixture) -> None:
    """A SHA-256 over the canonical preimage, on every placement.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    identity = intent()

    benchmark(derive_client_order_id, identity)


def test_one_placement_through_risk_and_the_journal(
    benchmark: BenchmarkFixture,
) -> None:
    """The whole path: four journal entries, one veto call, one submission.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    manager = OrderManager(execution=CountingPort(), risk=risk_gate())
    counter = iter(range(1_000_000))

    def _place() -> None:
        """Place one fresh order."""
        manager.place(order_from(intent(sequence=next(counter))), BOOK)

    benchmark(_place)


def test_one_reconciliation_pass_over_five_hundred_orders(
    benchmark: BenchmarkFixture,
) -> None:
    """The loop runs continuously, so its cost is the one that compounds.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    manager, theirs = _populated(500)
    book = manager.orders

    benchmark(reconcile, book, theirs)


def test_one_partial_fill_applied(benchmark: BenchmarkFixture) -> None:
    """ADR-0010's Option 2B in the hot path: an addition and one comparison.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    managed = _acked().apply_fill(Decimal(1))

    benchmark(managed.apply_fill, Decimal(1))


def test_the_book_is_the_one_the_risk_gate_rules_against() -> None:
    """Not a benchmark: the fixture above is real, so the numbers are real."""
    assert isinstance(BOOK, BookState)
