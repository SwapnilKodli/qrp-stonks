"""A conformance suite nothing can fail guarantees nothing.

`ROADMAP.md` M2.3's acceptance criterion is a scaffold proving the port will be
swappable across backtest, paper and live. A suite that only ever runs against a
correct implementation cannot establish that: it would pass identically if every
assertion were ``assert True``.

So each stub here breaks exactly one clause of the contract, in the way a real
implementation plausibly would, and each is asserted to **fail the specific
assertion that guards it**. Not merely "some test fails" — the named one, so a
future edit that accidentally guts an assertion is caught rather than absorbed by
a neighbouring check. This is the same discipline as the import-contract mutation
gate at ROADMAP.md M0.2, applied to the execution contract.

The stubs are cast to ``ExecutionPort`` deliberately. Protocols are **structural**,
so an extra public method or a vendor exception is not a type error — the type
system cannot see these defects, which is exactly why the suite must.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from inspect import signature
from typing import cast

import pytest

from qrp.core.order import ClientOrderId, Order, OrderState
from qrp.core.ports.trading import ExecutionPort, OrderAck
from tests.execution_contract.conformance import ExecutionPortConformance, build_order
from tests.execution_contract.reference import InMemoryExecutionRecorder, RecordedAck


class VendorTimeoutError(Exception):
    """An adapter-native exception, of the kind a broker library raises.

    Deliberately not a ``QRPError``: the point is that the domain has never heard
    of it and cannot handle it without importing the adapter.
    """


@dataclass(eq=False)
class BacktestOnlyHelperBroker(InMemoryExecutionRecorder):
    """Conforming, except for one convenience method a simulator "needs".

    The most realistic failure in this file. Nobody adds
    ``fill_immediately`` maliciously; it appears because a backtest can trivially
    provide it and a test is easier to write with it. Then a strategy uses it, and
    the strategy no longer runs in live.
    """

    def fill_immediately(self, client_order_id: str) -> None:
        """Fill an order at once — something no live venue can offer.

        Args:
            client_order_id: The order to fill.
        """
        self.cancelled.append(client_order_id)


@dataclass(eq=False)
class DoubleBookingBroker(InMemoryExecutionRecorder):
    """Conforming, except that re-submission books a second order.

    Invisible in a backtest whose strategy never retries, and catastrophic in
    live, where a reconnect is exactly when a re-submission happens
    (ARCHITECTURE.md 10.2).
    """

    def submit(self, order: Order) -> OrderAck:
        """Accept every submission as new.

        Args:
            order: The order to submit.

        Returns:
            An acknowledgement that never reports a duplicate.
        """
        self.accepted[order.client_order_id] = order
        return RecordedAck(client_order_id=order.client_order_id, is_duplicate=False)


@dataclass(eq=False)
class VendorErrorBroker(InMemoryExecutionRecorder):
    """Conforming, except that it raises an adapter-native exception."""

    def submit(self, order: Order) -> OrderAck:
        """Raise a vendor error instead of a domain error.

        Args:
            order: The order to submit.

        Returns:
            Never returns for an unapproved order.

        Raises:
            VendorTimeoutError: If the order has not passed the Risk Engine.
        """
        if order.state is not OrderState.RISK_APPROVED:
            raise VendorTimeoutError("upstream session not ready")
        return super().submit(order)


@dataclass(eq=False)
class ConcreteAckBroker:
    """Conforming, except that it advertises its own ack type on the port.

    The signature says ``RecordedAck``, so a caller written against this
    implementation may depend on ``RecordedAck``, and swapping the adapter then
    becomes a domain change rather than a configuration change.
    """

    accepted: dict[ClientOrderId, Order] = field(default_factory=dict)
    cancelled: list[str] = field(default_factory=list)

    def submit(self, order: Order) -> RecordedAck:
        """Submit, returning the adapter's own concrete type.

        Args:
            order: The order to submit.

        Returns:
            The adapter's acknowledgement type, not the port's.
        """
        duplicate = order.client_order_id in self.accepted
        self.accepted[order.client_order_id] = order
        return RecordedAck(
            client_order_id=order.client_order_id, is_duplicate=duplicate
        )

    def cancel(self, client_order_id: str) -> OrderAck:
        """Cancel an order.

        Args:
            client_order_id: The order to cancel.

        Returns:
            An acknowledgement.
        """
        self.cancelled.append(client_order_id)
        return RecordedAck(client_order_id=client_order_id, is_duplicate=False)


@dataclass(eq=False)
class MissingCancelBroker:
    """Conforming, except that it never implements ``cancel``."""

    accepted: dict[ClientOrderId, Order] = field(default_factory=dict)

    def submit(self, order: Order) -> OrderAck:
        """Submit an order.

        Args:
            order: The order to submit.

        Returns:
            An acknowledgement.
        """
        duplicate = order.client_order_id in self.accepted
        self.accepted[order.client_order_id] = order
        return RecordedAck(
            client_order_id=order.client_order_id, is_duplicate=duplicate
        )


#: Each stub, the assertion that must catch it, and what a reviewer should read
#: the failure as. The mapping is the gate: a suite that caught every stub with
#: the *same* assertion would prove far less than it appears to.
NON_CONFORMING: list[tuple[str, ExecutionPort, str]] = [
    (
        "extra public method",
        cast(ExecutionPort, BacktestOnlyHelperBroker()),
        "test_declares_no_method_the_port_does_not",
    ),
    (
        "double-booking on re-submission",
        cast(ExecutionPort, DoubleBookingBroker()),
        "test_resubmission_is_reported_as_a_duplicate",
    ),
    (
        "adapter-native exception",
        cast(ExecutionPort, VendorErrorBroker()),
        "test_submitting_an_unapproved_order_raises_a_core_exception",
    ),
    (
        "concrete ack type on the port surface",
        cast(ExecutionPort, ConcreteAckBroker()),
        "test_submit_signature_names_only_core_types",
    ),
    (
        "missing port method",
        cast(ExecutionPort, MissingCancelBroker()),
        "test_declares_every_port_method",
    ),
]


def run_assertion(name: str, port: ExecutionPort) -> BaseException | None:
    """Run one conformance assertion against an implementation.

    The assertions are ordinary methods on
    :class:`~tests.execution_contract.conformance.ExecutionPortConformance`, so
    they can be invoked directly with the fixtures supplied by hand. That is what
    makes the suite testable *as a suite* rather than only usable as one.

    Args:
        name: The assertion method to run.
        port: The implementation to run it against.

    Returns:
        The exception raised, or ``None`` if the assertion passed. A broad catch
        is the point: the caller must distinguish an ``AssertionError`` — the
        assertion working as designed — from any other exception, which would mean
        the defect was detected by accident.
    """
    suite = ExecutionPortConformance()
    method = getattr(suite, name)
    available = {"execution_port": port, "approved_order": build_order()}
    accepted = set(signature(method).parameters)
    try:
        method(**{k: v for k, v in available.items() if k in accepted})
    except Exception as exc:
        return exc
    return None


@pytest.mark.parametrize(
    ("description", "port", "assertion"),
    NON_CONFORMING,
    ids=[case[0] for case in NON_CONFORMING],
)
def test_the_suite_rejects_a_non_conforming_implementation(
    description: str, port: ExecutionPort, assertion: str
) -> None:
    """Each defect is caught by the assertion that guards it.

    Args:
        description: What is wrong with this implementation.
        port: The non-conforming implementation.
        assertion: The conformance assertion that must reject it.
    """
    failure = run_assertion(assertion, port)

    assert failure is not None, (
        f"{assertion} accepted an implementation with {description}. The "
        f"conformance suite guarantees nothing it cannot reject."
    )
    assert isinstance(failure, AssertionError), (
        f"{assertion} failed with {type(failure).__name__} rather than an "
        f"AssertionError, so it detected {description} by accident rather than "
        f"by design"
    )


def test_the_reference_passes_every_assertion_the_stubs_fail() -> None:
    """The same assertions accept the conforming reference.

    Without this, the parametrized test above would still pass if an assertion
    were broken in a way that rejects *everything* — and a suite that rejects
    every implementation is as useless as one that accepts every implementation.
    """
    reference = cast(ExecutionPort, InMemoryExecutionRecorder())

    failures = {
        assertion: run_assertion(assertion, reference)
        for _, _, assertion in NON_CONFORMING
    }

    assert all(result is None for result in failures.values()), (
        f"the conforming reference was rejected by "
        f"{sorted(k for k, v in failures.items() if v is not None)}"
    )
