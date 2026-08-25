"""The whole decision path, run as one thing.

The backtest wiring lives **here**, not in the composition: pricing a fill is
P8.1b's cost model, which sits in ``qrp.backtesting`` and is deliberately out of
:mod:`qrp.execution.composition`'s reach. A test can see both layers; the
composition cannot see one of them, and that asymmetry is the guarantee.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.backtesting.costs import CostModel, CostSchedule, Side
from qrp.backtesting.impact import (
    LinearPermanentImpact,
    SquareRootImpact,
    TemporaryImpactExponent,
)
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import Instrument
from qrp.core.money import Money
from qrp.core.order import OrderState
from qrp.core.ports.trading import RiskVerdict
from qrp.core.sizing import KellyFraction, PositionCap, VolatilityForecast
from qrp.execution.composition import (
    TRACE_VERSION,
    CycleRiskPort,
    DecisionInputs,
    DecisionOutcome,
    DecisionPipeline,
    ReferencePrice,
    as_risk_port,
    canonical,
    digest,
    to_relative_allocation,
)
from qrp.portfolio.weights import TargetWeights, Weights
from qrp.risk.engine import RiskEngine
from qrp.risk.limits import BookState, ControlStage
from qrp.risk.measures import ConfidenceLevel, ValueAtRisk
from qrp.risk.sizing import SizingPolicy
from qrp.strategies.signals import Signal, SignalDirection
from tests.execution.conftest import (
    INSTRUMENT,
    KNOWN_AT,
    USD,
    book_state,
    limit_book,
    simulated_broker,
)

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
LEVEL: Final = ConfidenceLevel(Decimal("0.975"))
CAPITAL: Final = Money.of("1000000", USD)

POLICY: Final = SizingPolicy(
    kelly=KellyFraction.quarter(),
    cap=PositionCap(Decimal("0.10")),
    volatility_target=Decimal("0.15"),
    max_leverage=Decimal("2.0"),
)


def signal(
    conviction: str = "0.6",
    *,
    available_ts: datetime | None = None,
    direction: SignalDirection = SignalDirection.LONG,
) -> Signal:
    """Return one strategy signal.

    Args:
        conviction: Strength in ``[0, 1]``.
        available_ts: When it became actionable. Defaults to the decision instant.
        direction: Long, short or flat.

    Returns:
        The signal.
    """
    return Signal(
        strategy_key="momentum@1",
        instrument_id=INSTRUMENT.figi,
        direction=direction,
        conviction=Decimal(conviction),
        asof=KNOWN_AT,
        available_ts=available_ts if available_ts is not None else KNOWN_AT,
    )


def target(signals: tuple[Signal, ...]) -> TargetWeights:
    """Return the allocation bound to those signals.

    Args:
        signals: What the strategies emitted.

    Returns:
        The bound allocation, whose knowability is the maximum over theirs.
    """
    return TargetWeights.from_signals(
        Weights(assets=("AAA",), values=(1.0,)), signals, KNOWN_AT
    )


def price(available_ts: datetime | None = None) -> ReferencePrice:
    """Return the reference price a quantity is computed from.

    Args:
        available_ts: When it became knowable.

    Returns:
        The quote.
    """
    return ReferencePrice(
        instrument=INSTRUMENT,
        price=Money.of("100", USD),
        available_ts=available_ts if available_ts is not None else KNOWN_AT,
    )


#: The volatility forecast's own knowability. Held well before the decision so a
#: test varying a signal or a price sees *that* input bind the chain -- `size()`
#: takes the maximum over the allocation AND the forecast, so a forecast at the
#: decision instant would mask every earlier link.
FORECAST_AT: Final = KNOWN_AT - timedelta(days=1)


def inputs(
    signals: tuple[Signal, ...] | None = None,
    *,
    quote: ReferencePrice | None = None,
) -> DecisionInputs:
    """Return one cycle's inputs.

    Args:
        signals: What the strategies emitted.
        quote: The reference price.

    Returns:
        The inputs.
    """
    emitted = signals if signals is not None else (signal(),)
    return DecisionInputs(
        signals=emitted,
        weights=target(emitted),
        prices={"AAA": quote if quote is not None else price()},
        edges={"AAA": Decimal("0.08")},
        forecast=VolatilityForecast(Decimal("0.18"), FORECAST_AT),
        policy=POLICY,
        capital=CAPITAL,
        asof=KNOWN_AT,
        strategy_id="momentum-1",
    )


def pipeline(position: str = "0.15") -> DecisionPipeline:
    """Return a pipeline over P8.1c's simulated broker.

    Args:
        position: The risk gate's position ceiling. Tighten it below the observed
            exposure to make the veto fire.

    Returns:
        The pipeline.
    """
    return DecisionPipeline(
        execution=simulated_broker(position),
        engine=RiskEngine(
            limits=limit_book(position), diagnostic_var=ValueAtRisk(LEVEL)
        ),
        stage=ControlStage.PRE_TRADE,
    )


def test_the_whole_path_runs_and_the_order_reaches_the_venue(
    portfolio: BookState,
) -> None:
    """Signal -> weights -> size -> Risk -> order, once, end to end.

    Args:
        portfolio: The observed book.
    """
    outcome = pipeline().run(inputs(), portfolio)

    assert outcome.verdict.verdict is RiskVerdict.APPROVED
    assert len(outcome.placements) == 1
    placement = outcome.placements[0]
    assert placement.order.state is OrderState.SUBMITTED
    assert placement.order.order.instrument == INSTRUMENT
    assert placement.order.order.quantity > 0
    assert outcome.orders_submitted == outcome.placements
    assert outcome.orders_vetoed == ()


def test_a_veto_stops_the_order_and_produces_no_fill(portfolio: BookState) -> None:
    """`architecture.md` §9.1: the veto is invoked around **every** order.

    Args:
        portfolio: The observed book.
    """
    driver = pipeline(position="0.001")

    outcome = driver.run(inputs(), portfolio)

    assert outcome.verdict.verdict is RiskVerdict.VETOED
    assert outcome.verdict.reasons
    assert outcome.orders_vetoed == outcome.placements
    assert outcome.orders_submitted == ()
    assert driver.manager.veto_rate() == Decimal(1)
    with pytest.raises(InvariantViolationError, match="is VETOED and cannot take"):
        driver.apply_execution_report(
            outcome.placements[0].order.client_order_id, Decimal(1)
        )


def test_the_veto_names_the_control_that_bound(portfolio: BookState) -> None:
    """A refusal nobody can attribute to a control cannot be reviewed.

    Args:
        portfolio: The observed book.
    """
    outcome = pipeline(position="0.001").run(inputs(), portfolio)

    assert any("position" in reason.lower() for reason in outcome.verdict.reasons)


def test_knowability_propagates_as_a_chain(portfolio: BookState) -> None:
    """Feature -> signal -> weight -> size -> price, each taking the maximum.

    The first time the chain is testable in one place. Each link is tested as a
    link, not as an isolated property: the late signal's knowability has to
    surface in the allocation, the allocation's in the sizing, and the whole
    thing has to reach the outcome.

    Args:
        portfolio: The observed book.
    """
    early = signal(available_ts=KNOWN_AT - timedelta(hours=3))
    late = signal(available_ts=KNOWN_AT - timedelta(minutes=5))
    both = (early, late)
    # The price is held earlier than either signal so the LATE SIGNAL is the
    # binding input; a price at the decision instant would mask the whole chain.
    quoted = price(available_ts=KNOWN_AT - timedelta(hours=12))

    outcome = pipeline().run(inputs(both, quote=quoted), portfolio)

    assert outcome.target.available_ts == late.available_ts, "the maximum, not the min"
    assert outcome.target.available_ts != early.available_ts
    assert outcome.sized.available_ts == late.available_ts, (
        "the allocation's knowability did not reach the sizing"
    )
    assert outcome.available_ts == late.available_ts, (
        "the sizing's knowability did not reach the outcome"
    )
    assert outcome.available_ts <= outcome.asof


def test_a_late_price_moves_the_outcome_but_never_past_the_decision(
    portfolio: BookState,
) -> None:
    """The last link: a price is an input like any other.

    No earlier link sees a price, so a quantity computed from one that was not
    yet knowable is a look-ahead nothing upstream would have caught.

    Args:
        portfolio: The observed book.
    """
    stale = signal(available_ts=KNOWN_AT - timedelta(hours=6))
    quoted = price(available_ts=KNOWN_AT - timedelta(minutes=1))
    # The price is the LATEST input, so the chain's maximum has to land on it.

    outcome = pipeline().run(inputs((stale,), quote=quoted), portfolio)

    assert outcome.available_ts == quoted.available_ts
    assert outcome.available_ts > outcome.sized.available_ts
    assert outcome.available_ts <= outcome.asof


def test_an_outcome_cannot_claim_to_predate_its_inputs() -> None:
    """The chain's closing assertion, at the type."""
    driver = pipeline()
    outcome = driver.run(inputs(), book_state())

    with pytest.raises(InvariantViolationError, match="after the instant it was"):
        DecisionOutcome(
            asof=outcome.asof,
            available_ts=outcome.asof + timedelta(seconds=1),
            target=outcome.target,
            sized=outcome.sized,
            verdict=outcome.verdict,
            placements=outcome.placements,
        )


def test_a_price_knowable_after_the_decision_is_refused(
    portfolio: BookState,
) -> None:
    """Which is the look-ahead this link exists to catch.

    Args:
        portfolio: The observed book.
    """
    future = price(available_ts=KNOWN_AT + timedelta(seconds=1))

    with pytest.raises(InvariantViolationError, match="after the instant it was"):
        pipeline().run(inputs(quote=future), portfolio)


def test_the_run_is_deterministic_across_repeated_calls(
    portfolio: BookState,
) -> None:
    """Same inputs, same trace. No clock, no RNG, no call-order dependence.

    Args:
        portfolio: The observed book.
    """
    first = digest(pipeline().run(inputs(), portfolio))
    second = digest(pipeline().run(inputs(), portfolio))

    assert first == second


def test_the_canonical_trace_orders_by_content(portfolio: BookState) -> None:
    """P8.1d's lesson: an ordering from iteration is unstable across processes.

    Args:
        portfolio: The observed book.
    """
    form = canonical(pipeline().run(inputs(), portfolio))
    lines = form.splitlines()

    assert lines[0] == f"trace_version\x1f{TRACE_VERSION}"
    assert form.endswith("\n")
    orders = [line for line in lines if line.startswith("order\x1f")]
    assert orders == sorted(orders)


def test_the_composed_run_reproduces_across_three_hash_seeds() -> None:
    """Across **processes**, not merely across calls.

    CPython randomises ``str`` hashing per process, so an in-process repeat runs
    under exactly one seed and cannot catch a set- or dict-iteration dependency.
    Three seeds: zero disables randomisation, the other two enable it with
    different tables — the set P8.1d pinned.
    """
    worker = (
        "import sys;"
        "sys.path.insert(0, sys.argv[1]);"
        "from tests.execution.test_composition import inputs, pipeline;"
        "from qrp.execution.composition import digest;"
        "from tests.execution.conftest import book_state;"
        "sys.stdout.write(digest(pipeline().run(inputs(), book_state())))"
    )
    obtained = {}
    for seed in ("0", "1", "524287"):
        completed = subprocess.run(  # noqa: S603
            [sys.executable, "-c", worker, str(REPO_ROOT)],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            env=dict(os.environ, PYTHONHASHSEED=seed),
            check=True,
        )
        obtained[seed] = completed.stdout.strip()

    assert len(set(obtained.values())) == 1, obtained
    assert len(next(iter(obtained.values()))) == 64


def test_the_bridge_carries_and_does_not_recompute() -> None:
    """The one conversion this layer performs, and it changes nothing."""
    bound = target((signal(),))

    allocation = to_relative_allocation(bound)

    assert allocation.asof == bound.asof
    assert allocation.available_ts == bound.available_ts
    assert allocation.weights == {"AAA": Decimal("1.0")}


def test_the_bridge_goes_through_str_not_through_float() -> None:
    """``Decimal(float)`` carries binary error into a type that looks exact."""
    bound = TargetWeights.from_signals(
        Weights(assets=("AAA", "BBB"), values=(0.1, 0.9)), (signal(),), KNOWN_AT
    )

    allocation = to_relative_allocation(bound)

    binary = 0.1

    assert allocation.weights["AAA"] == Decimal("0.1")
    assert allocation.weights["AAA"] != Decimal(binary), (
        "Decimal(float) carries the binary representation's error into a type "
        "that looks exact"
    )


def test_a_cycle_with_no_signals_is_refused() -> None:
    """An allocation attributed to no signal has no knowability to inherit."""
    with pytest.raises(InvariantViolationError, match="at least one signal"):
        DecisionInputs(
            signals=(),
            weights=target((signal(),)),
            prices={"AAA": price()},
            edges={"AAA": Decimal("0.08")},
            forecast=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
            policy=POLICY,
            capital=CAPITAL,
            asof=KNOWN_AT,
            strategy_id="momentum-1",
        )


def test_an_unpriced_instrument_is_refused() -> None:
    """Substituting any other price would be inventing one."""
    with pytest.raises(InvariantViolationError, match="allocated to and unpriced"):
        DecisionInputs(
            signals=(signal(),),
            weights=target((signal(),)),
            prices={},
            edges={"AAA": Decimal("0.08")},
            forecast=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
            policy=POLICY,
            capital=CAPITAL,
            asof=KNOWN_AT,
            strategy_id="momentum-1",
        )


def test_an_unnamed_strategy_is_refused() -> None:
    """The identifier is part of the deterministic client order id."""
    with pytest.raises(InvariantViolationError, match="strategy identifier"):
        DecisionInputs(
            signals=(signal(),),
            weights=target((signal(),)),
            prices={"AAA": price()},
            edges={"AAA": Decimal("0.08")},
            forecast=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
            policy=POLICY,
            capital=CAPITAL,
            asof=KNOWN_AT,
            strategy_id="  ",
        )


def test_a_non_positive_capital_base_is_refused() -> None:
    """Every position is a fraction of it."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        DecisionInputs(
            signals=(signal(),),
            weights=target((signal(),)),
            prices={"AAA": price()},
            edges={"AAA": Decimal("0.08")},
            forecast=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
            policy=POLICY,
            capital=Money.of("0", USD),
            asof=KNOWN_AT,
            strategy_id="momentum-1",
        )


def test_a_non_positive_reference_price_is_refused() -> None:
    """Quantity is capital over price."""
    with pytest.raises(InvariantViolationError, match="Quantity is capital over"):
        ReferencePrice(
            instrument=INSTRUMENT, price=Money.of("0", USD), available_ts=KNOWN_AT
        )


def test_the_quantity_rounds_down_to_the_lot(portfolio: BookState) -> None:
    """Rounding up would size above the fraction the cap permitted.

    `skill.md` §9's cap is a hard constraint, not a target.

    Args:
        portfolio: The observed book.
    """
    outcome = pipeline().run(inputs(), portfolio)
    placement = outcome.placements[0]
    position = outcome.sized.positions[0]

    ceiling = CAPITAL.amount * position.fraction / Decimal(100)

    assert placement.order.order.quantity <= ceiling
    assert placement.order.order.quantity % INSTRUMENT.lot_size == 0


def test_a_price_in_another_currency_is_refused(portfolio: BookState) -> None:
    """Converting silently folds an exchange rate into a position size.

    Args:
        portfolio: The observed book.
    """
    from qrp.core.money import Currency

    foreign = ReferencePrice(
        instrument=Instrument(
            figi=INSTRUMENT.figi,
            symbol=INSTRUMENT.symbol,
            asset_class=INSTRUMENT.asset_class,
            currency=Currency("EUR"),
            tick_size=INSTRUMENT.tick_size,
            lot_size=INSTRUMENT.lot_size,
        ),
        price=Money.of("100", Currency("EUR")),
        available_ts=KNOWN_AT,
    )

    with pytest.raises(InvariantViolationError, match="fold an exchange rate"):
        pipeline().run(inputs(quote=foreign), portfolio)


def test_the_risk_port_refuses_to_rule_outside_a_cycle() -> None:
    """A veto answering about nothing is not a veto."""
    port = CycleRiskPort(
        engine=RiskEngine(limits=limit_book(), diagnostic_var=ValueAtRisk(LEVEL)),
        stage=ControlStage.PRE_TRADE,
    )

    with pytest.raises(InvariantViolationError, match="no sized allocation bound"):
        port.evaluate((), book_state())


def test_the_risk_port_is_released_after_a_cycle(portfolio: BookState) -> None:
    """Even when the cycle raises, so a later call cannot inherit a proposal.

    Args:
        portfolio: The observed book.
    """
    driver = pipeline()
    driver.run(inputs(), portfolio)

    with pytest.raises(InvariantViolationError, match="no sized allocation bound"):
        driver.risk.evaluate((), portfolio)


def test_the_pipeline_holds_one_manager_so_idempotency_spans_cycles(
    portfolio: BookState,
) -> None:
    """The same intent placed in two cycles submits once.

    Args:
        portfolio: The observed book.
    """
    driver = pipeline()

    first = driver.run(inputs(), portfolio)
    second = driver.run(inputs(), portfolio)

    assert (
        first.placements[0].order.client_order_id
        == second.placements[0].order.client_order_id
    )
    assert not first.placements[0].was_duplicate
    assert second.placements[0].was_duplicate
    assert driver.manager.duplicate_submissions == 1
    assert len(driver.manager.orders) == 1


def test_an_execution_report_completes_the_lifecycle(portfolio: BookState) -> None:
    """The composition applies fills; it does not produce them.

    Args:
        portfolio: The observed book.
    """
    driver = pipeline()
    outcome = driver.run(inputs(), portfolio)
    identifier = outcome.placements[0].order.client_order_id
    quantity = outcome.placements[0].order.order.quantity

    driver.apply_execution_report(identifier, quantity / 2)
    driver.apply_execution_report(identifier, quantity / 2)

    assert driver.manager.orders[identifier].state is OrderState.FILLED
    assert driver.manager.orders[identifier].filled_quantity == quantity


def test_an_execution_report_for_an_unknown_order_is_refused(
    portfolio: BookState,
) -> None:
    """A message for somebody else's book.

    Args:
        portfolio: The observed book.
    """
    driver = pipeline()
    driver.run(inputs(), portfolio)

    with pytest.raises(InvariantViolationError, match="no record of order"):
        driver.apply_execution_report("f" * 64, Decimal(1))


def cost_model() -> CostModel:
    """Return P8.1b's cost model, built here rather than in the composition.

    The composition cannot construct one -- contract 2 puts ``execution`` below
    ``backtesting`` -- and that is the point of the test below.

    Returns:
        The model: square-root temporary impact, linear permanent.
    """
    return CostModel(
        temporary=SquareRootImpact(
            coefficient=Decimal(1), exponent=TemporaryImpactExponent.square_root()
        ),
        permanent=LinearPermanentImpact(coefficient=Decimal("0.1")),
        schedule=CostSchedule(
            half_spread=Decimal("0.0005"),
            commission_rate=Decimal("0.0002"),
            exchange_fee_rate=Decimal("0.00003"),
            regulatory_fee_rate=Decimal("0.0000229"),
            tax_rate=Decimal("0.005"),
            tax_on_sells_only=False,
            financing_rate_annual=Decimal("0.05"),
            slippage_rate=Decimal("0.0001"),
        ),
    )


def test_the_composition_prices_nothing_and_the_backtest_does(
    portfolio: BookState,
) -> None:
    """The layering, exercised: the test can see both sides and the pipeline one.

    P8.1b's cost model lives in ``qrp.backtesting`` and is out of the
    composition's reach. This test wires the two together — which is exactly what
    a backtest does, and what paper and live will do with a different port.

    Args:
        portfolio: The observed book.
    """
    model = cost_model()
    driver = pipeline()
    outcome = driver.run(inputs(), portfolio)
    placement = outcome.placements[0]
    quantity = placement.order.order.quantity

    cost = model.evaluate(
        side=Side.BUY,
        quantity=quantity,
        price=Money.of("100", USD),
        volatility=Decimal("0.02"),
        market_volume=Decimal(1_000_000),
        financed_days=Decimal(1),
    )

    assert cost.total.amount > 0
    assert "CostModel" not in canonical(outcome)


def test_a_signal_later_than_its_allocation_is_refused(portfolio: BookState) -> None:
    """The chain link between signal and weight, asserted where it is consumed.

    ``TargetWeights.from_signals`` takes the maximum over its signals, so an
    allocation whose knowability precedes one of them was not built from them.
    The pipeline says so rather than sizing an allocation that does not describe
    its own inputs.

    Args:
        portfolio: The observed book.
    """
    early = signal(available_ts=KNOWN_AT - timedelta(hours=6))
    late = signal(available_ts=KNOWN_AT - timedelta(minutes=1))
    mismatched = DecisionInputs(
        signals=(early, late),
        weights=target((early,)),
        prices={"AAA": price(available_ts=KNOWN_AT - timedelta(hours=12))},
        edges={"AAA": Decimal("0.08")},
        forecast=VolatilityForecast(Decimal("0.18"), FORECAST_AT),
        policy=POLICY,
        capital=CAPITAL,
        asof=KNOWN_AT,
        strategy_id="momentum-1",
    )

    with pytest.raises(InvariantViolationError, match="after the allocation that"):
        pipeline().run(mismatched, portfolio)


def test_a_cycle_that_places_no_order_has_no_verdict(portfolio: BookState) -> None:
    """An approval over nothing would read as "the veto looked and was content".

    Every sized fraction rounds to less than one lot at this capital base, so no
    order is placed. Reporting an approval there is the vacuous pass this
    repository has shipped before.

    Args:
        portfolio: The observed book.
    """
    tiny = DecisionInputs(
        signals=(signal(),),
        weights=target((signal(),)),
        prices={"AAA": price()},
        edges={"AAA": Decimal("0.08")},
        forecast=VolatilityForecast(Decimal("0.18"), FORECAST_AT),
        policy=POLICY,
        capital=Money.of("10", USD),
        asof=KNOWN_AT,
        strategy_id="momentum-1",
    )

    with pytest.raises(InvariantViolationError, match="placed no orders"):
        pipeline().run(tiny, portfolio)


def test_the_cycle_port_satisfies_the_risk_protocol() -> None:
    """Where the structural conformance is actually checked.

    ``RiskPort`` is a Protocol, so nothing verifies conformance until something
    asks for the narrower type. ``as_risk_port`` is that ask, and it is also what
    makes this module's reference to ``RiskPort`` executable code rather than
    prose — which is what the standing no-order guard requires.
    """
    port = CycleRiskPort(
        engine=RiskEngine(limits=limit_book(), diagnostic_var=ValueAtRisk(LEVEL)),
        stage=ControlStage.PRE_TRADE,
    )

    assert as_risk_port(port) is port
