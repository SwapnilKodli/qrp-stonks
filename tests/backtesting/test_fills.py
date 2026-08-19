"""Fills, queue position and latency — and the determinism they must not break."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Final

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.backtesting.fills import (
    BookDepth,
    FillPolicy,
    Latency,
    QueuePosition,
    SimulatedFill,
    content_draw,
    is_marketable,
    simulate_fill,
)
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency, Money
from qrp.core.order import ClientOrderId, Order, OrderSide, OrderType, TimeInForce

USD: Final = Currency("USD")
MICROSECOND: Final = 1_000

#: Fills what the depth allows, taking at most a quarter of it.
POLICY: Final = FillPolicy(
    latency=Latency(nanoseconds=250 * MICROSECOND),
    marketable_fill_probability=Decimal(1),
    participation_cap=Decimal("0.25"),
)


def _instrument() -> Instrument:
    """Return a test instrument.

    Returns:
        A single equity.
    """
    return Instrument(
        figi=InstrumentId("BBG000B9XRY4"),
        symbol="AAPL",
        asset_class=AssetClass.EQUITY,
        currency=USD,
        tick_size=Decimal("0.01"),
        lot_size=Decimal(1),
    )


def order(
    quantity: int = 100,
    *,
    identifier: str = "a" * 64,
    order_type: OrderType = OrderType.MARKET,
    side: OrderSide = OrderSide.BUY,
    limit_price: Money | None = None,
) -> Order:
    """Build an order.

    Args:
        quantity: Order size.
        identifier: The idempotency key.
        order_type: Market or limit.
        side: Buy or sell.
        limit_price: The limit, for a limit order.

    Returns:
        The order.
    """
    return Order(
        client_order_id=ClientOrderId(identifier),
        instrument=_instrument(),
        side=side,
        quantity=Decimal(quantity),
        order_type=order_type,
        time_in_force=TimeInForce.DAY,
        limit_price=limit_price,
    )


def depth(available: int = 1_000, price: str = "100") -> BookDepth:
    """Build a depth snapshot.

    Args:
        available: Quantity at the touch.
        price: The price at the touch.

    Returns:
        The snapshot.
    """
    return BookDepth(price=Money.of(price, USD), available=Decimal(available))


def test_a_full_fill_must_be_earned_from_the_depth() -> None:
    """`skill.md` §12: you will not get full size at the top of book.

    A hundred shares against a thousand at the touch, with a 25% participation
    cap, fills 100 — the order's own size, because that is below the cap. The
    fill is the minimum of what is wanted, permitted and reachable, never an
    assumption.
    """
    fill = simulate_fill(order(100), depth(1_000), QueuePosition(Decimal(0)), POLICY, 0)

    assert fill.quantity == Decimal(100)
    assert fill.residual == Decimal(0)
    assert fill.is_complete


def test_an_order_larger_than_the_participation_cap_fills_partially() -> None:
    """The residual is carried, so completion cannot be inferred from silence."""
    fill = simulate_fill(order(500), depth(1_000), QueuePosition(Decimal(0)), POLICY, 0)

    assert fill.quantity == Decimal(250)
    assert fill.residual == Decimal(250)
    assert not fill.is_complete


def test_a_queue_ahead_reduces_what_is_reachable() -> None:
    """Only what is left after the queue can be taken."""
    fill = simulate_fill(
        order(500), depth(1_000), QueuePosition(Decimal(900)), POLICY, 0
    )

    assert fill.quantity == Decimal(100)
    assert fill.residual == Decimal(400)
    assert fill.queue_ahead == Decimal(900)


def test_zero_available_depth_produces_no_fill() -> None:
    """An empty book is a real state, not an error."""
    fill = simulate_fill(order(100), depth(0), QueuePosition(Decimal(0)), POLICY, 0)

    assert fill.quantity == Decimal(0)
    assert fill.residual == Decimal(100)


def test_a_probability_below_the_draw_produces_no_fill() -> None:
    """Fill probability is real: a low enough probability refuses the fill."""
    never = FillPolicy(
        latency=Latency(nanoseconds=0),
        marketable_fill_probability=Decimal("0.0000000001"),
        participation_cap=Decimal(1),
    )

    fill = simulate_fill(order(100), depth(1_000), QueuePosition(Decimal(0)), never, 0)

    assert fill.quantity == Decimal(0)
    assert fill.residual == Decimal(100)


def test_latency_shifts_the_fill_forward_and_never_backward() -> None:
    """`skill.md` §12: budget and measure every hop."""
    fill = simulate_fill(order(100), depth(), QueuePosition(Decimal(0)), POLICY, 1_000)

    assert fill.filled_at == 1_000 + 250 * MICROSECOND
    assert fill.filled_at > 1_000


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    decision_ts=st.integers(min_value=0, max_value=10**15),
    delay=st.integers(min_value=0, max_value=10**9),
)
def test_latency_never_moves_a_fill_backward(decision_ts: int, delay: int) -> None:
    """Over the whole input space.

    Args:
        decision_ts: The decision instant.
        delay: The configured latency.
    """
    assert Latency(nanoseconds=delay).shift(decision_ts) >= decision_ts


def test_a_negative_latency_is_refused() -> None:
    """A fill arriving before its decision is look-ahead as a parameter."""
    with pytest.raises(InvariantViolationError, match="non-negative"):
        Latency(nanoseconds=-1)


def test_zero_latency_is_a_configured_choice_not_an_unset_one() -> None:
    """A daily-frequency study may legitimately model no latency."""
    assert Latency(nanoseconds=0).shift(500) == 500


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    ahead=st.integers(min_value=0, max_value=100_000),
    consumed=st.integers(min_value=0, max_value=100_000),
)
def test_queue_position_is_monotone(ahead: int, consumed: int) -> None:
    """The queue only ever shrinks; nothing joins ahead of a resting order.

    Args:
        ahead: What rests ahead.
        consumed: What trades or cancels ahead.
    """
    start = QueuePosition(Decimal(ahead))
    advanced = start.advance(Decimal(consumed))

    assert advanced.ahead <= start.ahead
    assert advanced.ahead >= 0


def test_advancing_past_the_front_floors_at_zero() -> None:
    """More consumed than rests ahead leaves the order at the front."""
    assert QueuePosition(Decimal(50)).advance(Decimal(500)).ahead == Decimal(0)
    assert QueuePosition(Decimal(50)).advance(Decimal(500)).is_at_front


def test_a_negative_advance_is_refused() -> None:
    """Price-time priority does not permit losing position to later arrivals."""
    with pytest.raises(InvariantViolationError, match="BACKWARD"):
        QueuePosition(Decimal(10)).advance(Decimal(-1))


def test_a_negative_queue_is_unconstructible() -> None:
    """Trading before liquidity that has not arrived."""
    with pytest.raises(InvariantViolationError, match="non-negative"):
        QueuePosition(Decimal(-1))


def test_a_limit_order_that_does_not_cross_is_refused_rather_than_filled() -> None:
    """Filling it at the touch would be a fill at a price it never offered."""
    away = order(100, order_type=OrderType.LIMIT, limit_price=Money.of("99", USD))

    assert not is_marketable(away, depth(price="100"))
    with pytest.raises(InvariantViolationError, match="does not cross depth"):
        simulate_fill(away, depth(price="100"), QueuePosition(Decimal(0)), POLICY, 0)


def test_a_limit_order_that_crosses_is_marketable() -> None:
    """The negative control, both sides."""
    buy = order(100, order_type=OrderType.LIMIT, limit_price=Money.of("101", USD))
    sell = order(
        100,
        order_type=OrderType.LIMIT,
        side=OrderSide.SELL,
        limit_price=Money.of("99", USD),
    )

    assert is_marketable(buy, depth(price="100"))
    assert is_marketable(sell, depth(price="100"))


def test_the_kernel_refuses_a_limit_order_without_a_limit_price() -> None:
    """The invariant lives in ``Order``, and this records where.

    ``fills`` does not re-enforce it; it narrows the ``Money | None`` type the
    kernel guarantees is populated.
    """
    with pytest.raises(InvariantViolationError, match="require a limit_price"):
        order(100, order_type=OrderType.LIMIT)


def test_the_type_narrowing_reports_rather_than_crashing() -> None:
    """The narrowing branch, exercised by forcing the state the kernel prevents.

    A real ``Order`` cannot reach it, so the state is forced past the frozen
    dataclass. Without this the branch would be unreachable — and an unreachable
    guard is dead code claiming to protect something.
    """
    forced = order(100, order_type=OrderType.LIMIT, limit_price=Money.of("101", USD))
    object.__setattr__(forced, "limit_price", None)

    with pytest.raises(InvariantViolationError, match=r"no\s+limit price"):
        is_marketable(forced, depth())


def test_a_market_order_is_always_marketable() -> None:
    """It crosses whatever the book offers, by definition."""
    assert is_marketable(order(100), depth(price="9999"))


def test_the_kernel_refuses_a_zero_quantity_order() -> None:
    """Which is why ``simulate_fill`` carries no quantity guard of its own.

    A second check here would be a branch no real order can reach.
    """
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        order(0)


def test_the_draw_is_a_pure_function_of_its_content() -> None:
    """No clock, no global state, no call counter."""
    assert content_draw("a", "b") == content_draw("a", "b")
    assert content_draw("a", "b") != content_draw("b", "a")
    assert Decimal(0) <= content_draw("x") < Decimal(1)


def test_a_draw_from_nothing_is_refused() -> None:
    """A constant fill probability is not a model."""
    with pytest.raises(InvariantViolationError, match="not a model"):
        content_draw()


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(parts=st.lists(st.text(min_size=0, max_size=12), min_size=1, max_size=6))
def test_the_draw_always_lies_in_the_unit_interval(parts: list[str]) -> None:
    """For any content at all.

    Args:
        parts: Arbitrary content.
    """
    draw = content_draw(*parts)

    assert Decimal(0) <= draw < Decimal(1)


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    quantity=st.integers(min_value=1, max_value=10_000),
    available=st.integers(min_value=0, max_value=10_000),
    ahead=st.integers(min_value=0, max_value=10_000),
)
def test_a_fill_never_exceeds_what_is_available(
    quantity: int, available: int, ahead: int
) -> None:
    """Nor what the order asked for.

    Args:
        quantity: Order size.
        available: Depth at the touch.
        ahead: Queue ahead.
    """
    fill = simulate_fill(
        order(quantity), depth(available), QueuePosition(Decimal(ahead)), POLICY, 0
    )

    assert fill.quantity <= Decimal(quantity)
    assert fill.quantity <= Decimal(available)
    assert fill.quantity + fill.residual == Decimal(quantity)


def fill_digest(fills: list[SimulatedFill]) -> str:
    """Hash a sequence of fills.

    Args:
        fills: The fills to hash.

    Returns:
        A hexadecimal SHA-256 digest.
    """
    running = hashlib.sha256()
    for fill in fills:
        running.update(
            f"{fill.client_order_id}|{fill.quantity}|{fill.price.amount}|"
            f"{fill.residual}|{fill.filled_at}|{fill.queue_ahead}\n".encode()
        )
    return running.hexdigest()


def _stream() -> list[tuple[str, int, int, int]]:
    """Return a deterministic set of fill decisions.

    Returns:
        ``(identifier, quantity, available, decision_ts)`` tuples.
    """
    return [
        (f"{index:064d}", 100 + index * 37, 500 + index * 11, index * MICROSECOND)
        for index in range(12)
    ]


def replay(decisions: list[tuple[str, int, int, int]]) -> list[SimulatedFill]:
    """Simulate every decision in the order given.

    Args:
        decisions: The decisions to simulate.

    Returns:
        The fills, in decision order.
    """
    return [
        simulate_fill(
            order(quantity, identifier=identifier),
            depth(available),
            QueuePosition(Decimal(0)),
            POLICY,
            decision_ts,
        )
        for identifier, quantity, available, decision_ts in decisions
    ]


def test_repeated_replay_is_bit_identical() -> None:
    """`skill.md` §17: a run twice must be bit-identical."""
    assert fill_digest(replay(_stream())) == fill_digest(replay(_stream()))


def test_a_shuffled_arrival_order_produces_the_same_fills() -> None:
    """The HRP lesson carried into fills.

    Each decision's draw is derived from its own content, so evaluating them in
    a different order gives the same per-decision answers. The *sequence* is
    re-sorted for comparison, because the caller chose the order, not the model.
    """
    forward = {fill.client_order_id: fill for fill in replay(_stream())}
    backward = {
        fill.client_order_id: fill for fill in replay(list(reversed(_stream())))
    }

    assert forward.keys() == backward.keys()
    assert all(forward[key] == backward[key] for key in forward)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(rotation=st.integers(min_value=0, max_value=11))
def test_every_rotation_of_the_stream_replays_identically(rotation: int) -> None:
    """Over arbitrary arrival permutations, not three chosen ones.

    Args:
        rotation: How far to rotate the arrival order.
    """
    base = _stream()
    rotated = base[rotation:] + base[:rotation]

    by_id = {fill.client_order_id: fill for fill in replay(base)}
    rotated_by_id = {fill.client_order_id: fill for fill in replay(rotated)}

    assert by_id == rotated_by_id


@pytest.mark.parametrize("value", ["0", "1.5", "-0.1"])
def test_a_fill_probability_outside_the_unit_interval_is_refused(value: str) -> None:
    """At zero no order ever fills, which is a halted venue.

    Args:
        value: The rejected probability.
    """
    with pytest.raises(InvariantViolationError, match="must lie in"):
        FillPolicy(
            latency=Latency(nanoseconds=0),
            marketable_fill_probability=Decimal(value),
            participation_cap=Decimal("0.25"),
        )


@pytest.mark.parametrize("value", ["0", "1.5", "-0.1"])
def test_a_participation_cap_outside_the_unit_interval_is_refused(value: str) -> None:
    """Above one it would take more depth than exists.

    Args:
        value: The rejected cap.
    """
    with pytest.raises(InvariantViolationError, match="must lie in"):
        FillPolicy(
            latency=Latency(nanoseconds=0),
            marketable_fill_probability=Decimal(1),
            participation_cap=Decimal(value),
        )


def test_a_negative_depth_is_refused() -> None:
    """Direction is the side of the book being read, not the sign of the size."""
    with pytest.raises(InvariantViolationError, match="negative"):
        BookDepth(price=Money.of("100", USD), available=Decimal(-1))


def test_a_non_positive_book_price_is_refused() -> None:
    """A fill at zero is not a fill."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        BookDepth(price=Money.of("0", USD), available=Decimal(100))


def test_a_negative_fill_quantity_is_unconstructible() -> None:
    """A fill record cannot claim negative size."""
    with pytest.raises(InvariantViolationError, match="negative"):
        SimulatedFill(
            client_order_id="x",
            quantity=Decimal(-1),
            price=Money.of("100", USD),
            residual=Decimal(0),
            filled_at=0,
            queue_ahead=Decimal(0),
        )
