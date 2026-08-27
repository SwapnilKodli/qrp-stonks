"""The ``ExecutionPort`` conformance suite.

`skill.md` §16 names research-to-production skew as the most costly engineering
failure in a quant platform, because it invalidates every validated result
without announcing itself. `architecture.md` §5.2/§5.3 answer it with one claim:
the live and backtest sequences are identical apart from the adapter, and
``Strategy``, ``Portfolio``, ``Risk`` and ``ExecutionPort`` are byte-identical
across all three runtimes.

Until now that claim was a docstring. Nothing would have caught a backtest-only
convenience method, a simulator returning a richer acknowledgement than a broker
can, or an adapter raising a vendor exception the domain has never heard of. This
module makes the claim mechanical: **divergence between backtest, paper and live
becomes a test failure rather than a production surprise.**

Consuming it — for roadmap.md P8.1, P10.1 and P11.1
--------------------------------------------------

Subclass, supply the implementation, and inherit every assertion::

    from tests.execution_contract import ExecutionPortConformance

    class TestSimulatedBroker(ExecutionPortConformance):
        @pytest.fixture
        def execution_port(self) -> ExecutionPort:
            return SimulatedBroker(...)

Nothing else is required: ``approved_order`` and every assertion come from here.
Do **not** copy this file into a phase package — a forked conformance suite
converges on whatever its owner already does, which is the failure it exists to
prevent. If an implementation cannot satisfy an assertion, that is a finding about
the implementation, or an argument for changing the contract *here*, in one place,
with an ADR.

What it guarantees
------------------

1. **The public surface is exactly the port.** No extra public method. A
   backtest-only helper is precisely the skew this prevents, and it is the
   easiest to add by accident.
2. **The signatures are the port's**, checked against ``qrp.core`` annotations —
   so no implementation-specific type crosses the boundary in either direction.
3. **Acknowledgements satisfy** :class:`~qrp.core.ports.trading.OrderAck`, so the
   domain never needs an adapter's concrete class.
4. **Idempotency on ``client_order_id``** holds identically: a re-submission is
   reported as a duplicate and does not double-book.
5. **Submission order is observable and preserved.**
6. **Errors are ``qrp.core`` exceptions**, never adapter-native ones.

What it deliberately does not test: fills, prices, slippage, latency, partial
execution, retries, reconciliation. Those are P8/P9 *behaviour*, not contract, and
asserting them here would make the suite unpassable by a live adapter.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from decimal import Decimal
from typing import Final, get_type_hints

import pytest

from qrp.core.exceptions import QRPError
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.core.order import (
    ClientOrderId,
    Order,
    OrderSide,
    OrderState,
    OrderType,
    TimeInForce,
)
from qrp.core.ports.trading import ExecutionPort, OrderAck

#: The methods :class:`~qrp.core.ports.trading.ExecutionPort` declares. Derived
#: from the Protocol rather than written out, so adding a method to the port
#: cannot leave this suite silently checking yesterday's surface.
PORT_METHODS: Final[frozenset[str]] = frozenset(
    name
    for name in dir(ExecutionPort)
    if not name.startswith("_") and callable(getattr(ExecutionPort, name, None))
)


def public_methods(implementation: object) -> frozenset[str]:
    """Return an implementation's public callable surface.

    Non-callable attributes are excluded: internal state is not surface, and an
    implementation may hold whatever it needs. What it may not do is offer the
    *domain* a method the port does not declare.

    Args:
        implementation: The object under test.

    Returns:
        Its public method names.
    """
    return frozenset(
        name
        for name in dir(implementation)
        if not name.startswith("_") and callable(getattr(implementation, name, None))
    )


def build_order(
    *,
    client_order_id: str = "a" * 64,
    state: OrderState = OrderState.RISK_APPROVED,
) -> Order:
    """Build a representative order.

    Args:
        client_order_id: The idempotency key. Varied by the ordering and
            distinctness assertions.
        state: Lifecycle state. Defaults to ``RISK_APPROVED``, the only state from
            which submission is legal.

    Returns:
        A market order for a representative equity.
    """
    return Order(
        client_order_id=ClientOrderId(client_order_id),
        instrument=Instrument(
            figi=InstrumentId("BBG000B9XRY4"),
            symbol="AAPL",
            asset_class=AssetClass.EQUITY,
            currency=Currency.USD,
            tick_size=Decimal("0.01"),
            lot_size=Decimal(1),
        ),
        side=OrderSide.BUY,
        quantity=Decimal(100),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
        state=state,
    )


def resolved_hints(method: Callable[..., object]) -> dict[str, object]:
    """Resolve a method's type hints, tolerating unresolvable annotations.

    ``from __future__ import annotations`` makes every annotation a string, so the
    assertions below compare resolved objects rather than source text — otherwise
    ``"Order"`` and ``"qrp.core.order.Order"`` would be different answers to the
    same question.

    Args:
        method: The bound method to inspect.

    Returns:
        Its resolved annotations, or an empty mapping if they cannot be resolved.
        An empty mapping fails the assertions that use it, which is the correct
        outcome: an unresolvable annotation is not a passing one.
    """
    try:
        return dict(get_type_hints(method))
    except (NameError, TypeError, AttributeError):
        return {}


class ExecutionPortConformance:
    """Assertions every ``ExecutionPort`` implementation must satisfy.

    Subclass and override the ``execution_port`` fixture; every test below then
    runs against that implementation.
    """

    @pytest.fixture
    def execution_port(self) -> ExecutionPort:
        """Return the implementation under test.

        Raises:
            NotImplementedError: Always. A subclass must override this.
        """
        raise NotImplementedError(
            "override the `execution_port` fixture with the implementation under "
            "test; see this module's docstring for the P8/P10/P11 pattern"
        )

    @pytest.fixture
    def approved_order(self) -> Order:
        """A risk-approved order, ready to submit."""
        return build_order()

    # --- 1. the surface is exactly the port ---------------------------------

    def test_declares_every_port_method(self, execution_port: ExecutionPort) -> None:
        """Every method the port declares is present."""
        missing = PORT_METHODS - public_methods(execution_port)

        assert not missing, (
            f"{type(execution_port).__name__} is missing {sorted(missing)}; it "
            f"does not satisfy ExecutionPort"
        )

    def test_declares_no_method_the_port_does_not(
        self, execution_port: ExecutionPort
    ) -> None:
        """No extra public method exists.

        The single most valuable assertion here, and the one the type system
        cannot make: Protocols are structural, so an implementation with extra
        methods still type-checks. A ``fill_immediately`` on the backtest broker,
        or a ``force_flush`` on the live adapter, is a path the domain can take in
        one runtime and not another — and every result validated through it is
        unreproducible in the other.
        """
        extra = public_methods(execution_port) - PORT_METHODS

        assert not extra, (
            f"{type(execution_port).__name__} exposes {sorted(extra)}, which "
            f"ExecutionPort does not declare. A runtime-specific method is "
            f"research-to-production skew with a friendly name (skill.md 16). "
            f"Make it private, or add it to the port for every implementation."
        )

    # --- 2. no implementation type crosses the boundary ---------------------

    def test_submit_signature_names_only_core_types(
        self, execution_port: ExecutionPort
    ) -> None:
        """``submit`` accepts a ``core`` Order and returns a ``core`` OrderAck."""
        hints = resolved_hints(execution_port.submit)

        assert hints.get("order") is Order, (
            f"submit must accept qrp.core.order.Order; got {hints.get('order')!r}"
        )
        assert hints.get("return") is OrderAck, (
            f"submit must be annotated as returning qrp.core.ports.trading."
            f"OrderAck, not a concrete adapter type; got {hints.get('return')!r}. "
            f"An adapter type on the port surface is a dependency the domain "
            f"cannot express and a swap it cannot survive."
        )

    def test_cancel_signature_names_only_core_types(
        self, execution_port: ExecutionPort
    ) -> None:
        """``cancel`` accepts an id and returns a ``core`` OrderAck."""
        hints = resolved_hints(execution_port.cancel)

        assert hints.get("client_order_id") is str
        assert hints.get("return") is OrderAck

    def test_submit_returns_something_satisfying_the_ack_protocol(
        self, execution_port: ExecutionPort, approved_order: Order
    ) -> None:
        """The domain can read the ack through the declared Protocol alone."""
        ack = execution_port.submit(approved_order)

        assert isinstance(ack, OrderAck)
        assert ack.client_order_id == approved_order.client_order_id

    def test_cancel_returns_something_satisfying_the_ack_protocol(
        self, execution_port: ExecutionPort
    ) -> None:
        """Cancellation acknowledges through the same Protocol."""
        ack = execution_port.cancel("some-client-order-id")

        assert isinstance(ack, OrderAck)
        assert ack.client_order_id == "some-client-order-id"

    # --- 3. idempotency -----------------------------------------------------

    def test_resubmission_is_reported_as_a_duplicate(
        self, execution_port: ExecutionPort, approved_order: Order
    ) -> None:
        """Re-submitting an accepted order is a no-op, not a second order.

        ``ExecutionPort``'s own docstring states this. Without the assertion, a
        simulator that double-books and a broker that deduplicates would both
        pass, and a strategy validated against the simulator would trade twice as
        much in production as it did in the backtest.
        """
        first = execution_port.submit(approved_order)
        second = execution_port.submit(approved_order)

        assert first.is_duplicate is False
        assert second.is_duplicate is True
        assert second.client_order_id == first.client_order_id

    def test_distinct_orders_are_not_duplicates(
        self, execution_port: ExecutionPort, approved_order: Order
    ) -> None:
        """Idempotency keys on the id, not on order shape.

        Two identical-looking orders are genuinely distinct when their identities
        differ — an intentional second lot, say — and collapsing them would silently
        halve a position.
        """
        first = execution_port.submit(approved_order)
        second = execution_port.submit(build_order(client_order_id="b" * 64))

        assert first.is_duplicate is False
        assert second.is_duplicate is False

    # --- 4. ordering --------------------------------------------------------

    def test_acknowledgements_follow_submission_order(
        self, execution_port: ExecutionPort
    ) -> None:
        """Acks come back in the order the orders went in."""
        ids = [char * 64 for char in "cde"]

        acks = [
            execution_port.submit(build_order(client_order_id=client_order_id))
            for client_order_id in ids
        ]

        assert [ack.client_order_id for ack in acks] == ids

    # --- 5. errors are core exceptions --------------------------------------

    def test_submitting_an_unapproved_order_raises_a_core_exception(
        self, execution_port: ExecutionPort
    ) -> None:
        """A contract violation surfaces as ``QRPError``, never a vendor error.

        The port requires ``RISK_APPROVED``. An adapter that raised
        ``ibapi.ClientError`` here would force the domain to import a broker
        library to handle it — which contract 4 forbids, and which would differ per
        runtime anyway, so the handling code could not be shared either.

        Written as a broad catch rather than ``pytest.raises(QRPError)``
        deliberately. Under ``pytest.raises`` a vendor exception simply propagates,
        and the reader is left with a raw ``VendorTimeoutError`` traceback that
        says nothing about *why* it is a contract breach. Catching and classifying
        turns the same defect into an explanation.
        """
        unapproved = build_order(state=OrderState.CREATED)

        raised: Exception | None = None
        try:
            execution_port.submit(unapproved)
        except Exception as exc:
            raised = exc

        assert raised is not None, (
            "submitting an order that has not passed the Risk Engine must raise; "
            "accepting it silently is the bypass the veto exists to prevent "
            "(architecture.md 9.1)"
        )
        assert isinstance(raised, QRPError), (
            f"submit raised {type(raised).__name__}, which is not a "
            f"qrp.core.exceptions.QRPError. An adapter-native exception forces the "
            f"domain to import the adapter to handle it, and the exception type "
            f"then differs per runtime — so the handling code cannot be shared "
            f"either. Wrap it in a core exception at the adapter boundary."
        )

    # --- 6. the port is structurally satisfied ------------------------------

    def test_is_accepted_where_the_port_is_expected(
        self, execution_port: ExecutionPort
    ) -> None:
        """A function typed against the port accepts the implementation.

        The structural check that makes the other five meaningful: they constrain
        the shape, and this confirms the shape is the port's.
        """

        def domain_call(port: ExecutionPort, order: Order) -> OrderAck:
            return port.submit(order)

        ack = domain_call(execution_port, build_order())

        assert isinstance(ack, OrderAck)

    def test_submit_is_not_a_coroutine(self, execution_port: ExecutionPort) -> None:
        """Submission is synchronous in every runtime.

        A backtest that awaits and a live path that does not are not the same
        abstraction, whatever the signatures say.
        """
        assert not inspect.iscoroutinefunction(execution_port.submit)
