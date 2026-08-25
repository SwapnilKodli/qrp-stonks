"""Attribution over a book U1's composition actually produced. SV-3.3.

Not over a hand-written weight vector. The portfolio weights here come out of
:class:`~qrp.execution.composition.DecisionPipeline` — signal → target weights →
sizing → Risk → order — so the decomposition is measured against a book the
platform decided on rather than one a test invented to be convenient.

The seam that makes this possible is the same one U1 relied on: a test can see
both layers. ``qrp.execution`` sits below ``qrp.backtesting`` in contract 2 and
beside ``qrp.reporting`` in contract 5, so the composition cannot reach the
attribution and the attribution cannot reach the composition. This file reaches
both.

**Cash is the second segment.** The composition sizes one instrument, and
Brinson needs at least two buckets with weights summing to one — so the book is
*AAA plus the cash it did not deploy*, which is exactly what the sizing decision
produced. The benchmark is a fixed 50/50, stated in the basis, and the numbers
below move if that choice moves. That is the point of requiring it to be stated.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

from qrp.analytics.brinson import Segment, SegmentedBook, brinson_attribution
from qrp.analytics.factors import FactorExposure, factor_attribution
from qrp.core.money import Money
from qrp.core.ports.trading import RiskVerdict
from qrp.core.sizing import KellyFraction, PositionCap, VolatilityForecast
from qrp.execution.composition import (
    DecisionInputs,
    DecisionOutcome,
    DecisionPipeline,
    ReferencePrice,
)
from qrp.portfolio.weights import TargetWeights, Weights
from qrp.risk.engine import RiskEngine
from qrp.risk.limits import ControlStage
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

LEVEL: Final = ConfidenceLevel(Decimal("0.975"))
CAPITAL: Final = Money.of("1000000", USD)
FORECAST_AT: Final = KNOWN_AT - timedelta(days=1)
PERIOD_END: Final = datetime(2026, 2, 1, tzinfo=UTC)

POLICY: Final = SizingPolicy(
    kelly=KellyFraction.quarter(),
    cap=PositionCap(Decimal("0.10")),
    volatility_target=Decimal("0.15"),
    max_leverage=Decimal("2.0"),
)

BENCHMARK_BASIS: Final = (
    "a fixed 50/50 split between AAA and cash, chosen before the cycle ran. "
    "Every number in this decomposition moves if that choice moves, which is "
    "why SegmentedBook refuses to be built without it."
)

FACTORS_NOTE: Final = (
    "one factor -- the AAA price itself. A single-name book has no cross-section "
    "to span, so this decomposition says only 'how much of the return was the "
    "instrument moving', and the residual is execution and sizing rather than "
    "anything that could be called skill."
)


def composed_outcome() -> DecisionOutcome:
    """Run one decision cycle through U1's composition.

    Returns:
        The outcome, whose ``sized`` allocation is the book being attributed.
    """
    signals = (
        Signal(
            strategy_key="momentum@1",
            instrument_id=INSTRUMENT.figi,
            direction=SignalDirection.LONG,
            conviction=Decimal("0.6"),
            asof=KNOWN_AT,
            available_ts=KNOWN_AT,
        ),
    )
    pipeline = DecisionPipeline(
        execution=simulated_broker(),
        engine=RiskEngine(limits=limit_book(), diagnostic_var=ValueAtRisk(LEVEL)),
        stage=ControlStage.PRE_TRADE,
    )
    return pipeline.run(
        DecisionInputs(
            signals=signals,
            weights=TargetWeights.from_signals(
                Weights(assets=("AAA",), values=(1.0,)), signals, KNOWN_AT
            ),
            prices={
                "AAA": ReferencePrice(
                    instrument=INSTRUMENT,
                    price=Money.of("100", USD),
                    available_ts=KNOWN_AT,
                )
            },
            edges={"AAA": Decimal("0.08")},
            forecast=VolatilityForecast(Decimal("0.18"), FORECAST_AT),
            policy=POLICY,
            capital=CAPITAL,
            asof=KNOWN_AT,
            strategy_id="momentum-1",
        ),
        book_state(),
    )


def composed_book(outcome: DecisionOutcome) -> SegmentedBook:
    """Turn a composed cycle into a two-segment book: the position, and cash.

    Args:
        outcome: What the pipeline decided.

    Returns:
        The book, whose AAA weight is the fraction the sizing produced.
    """
    deployed = outcome.sized.positions[0].fraction
    return SegmentedBook(
        segments=(
            Segment(
                name="AAA",
                portfolio_weight=deployed,
                benchmark_weight=Decimal("0.50"),
                portfolio_return=Decimal("0.09"),
                benchmark_return=Decimal("0.08"),
            ),
            Segment(
                name="cash",
                portfolio_weight=Decimal(1) - deployed,
                benchmark_weight=Decimal("0.50"),
                portfolio_return=Decimal("0.001"),
                benchmark_return=Decimal("0.001"),
            ),
        ),
        basis=BENCHMARK_BASIS,
        asof=KNOWN_AT,
    )


def test_the_composed_cycle_produces_a_book_worth_attributing() -> None:
    """The precondition, measured: the pipeline approved and sized something."""
    outcome = composed_outcome()

    assert outcome.verdict.verdict is RiskVerdict.APPROVED
    assert len(outcome.sized.positions) == 1
    assert outcome.sized.positions[0].instrument == "AAA"
    assert Decimal(0) < outcome.sized.positions[0].fraction < Decimal(1)


def test_brinson_decomposes_the_composed_book_and_the_identity_holds() -> None:
    """SV-3.3: allocation, selection and interaction over a real decision."""
    outcome = composed_outcome()
    result = brinson_attribution(composed_book(outcome))

    assert (
        result.allocation + result.selection + result.interaction
        == result.active_return
    )
    assert {item.name for item in result.per_segment} == {"AAA", "cash"}


def test_the_under_deployment_shows_up_as_negative_allocation() -> None:
    """The sizing cap held AAA below the benchmark's 50%, and it costs.

    `skill.md` §9's cap is a hard constraint, so the book is under-weight the
    winner by construction. Allocation is the component that says so, and this
    is the reading the decomposition exists to produce.
    """
    outcome = composed_outcome()
    deployed = outcome.sized.positions[0].fraction
    result = brinson_attribution(composed_book(outcome))
    allocation = next(item for item in result.per_segment if item.name == "AAA")

    assert deployed < Decimal("0.50")
    assert allocation.allocation < Decimal(0)


def test_factor_attribution_over_the_same_composed_book() -> None:
    """The other half of §19.3, over the return that book realised.

    The exposure is the deployed fraction — a single-name book's loading on its
    own instrument is exactly what the sizing decided — and it was knowable at
    the decision instant, which is the start of the period it explains.
    """
    outcome = composed_outcome()
    deployed = outcome.sized.positions[0].fraction
    realised = deployed * Decimal("0.09")

    result = factor_attribution(
        realised=realised,
        exposures=(
            FactorExposure(
                factor="AAA",
                exposure=deployed,
                factor_return=Decimal("0.09"),
                estimated_asof=KNOWN_AT,
                estimation_note=(
                    "the fraction qrp.risk.sizing produced for this cycle, known "
                    "at the decision instant and not re-estimated afterwards."
                ),
            ),
        ),
        period_start=KNOWN_AT,
        period_end=PERIOD_END,
        factors_note=FACTORS_NOTE,
    )

    assert result.explained == realised
    assert result.specific == Decimal(0)
    assert result.explained + result.specific == result.realised


def test_the_residual_appears_when_the_book_did_something_the_factor_misses() -> None:
    """And it is named specific, not alpha.

    Half a basis point of the realised return is not spanned by the one factor,
    and the decomposition puts it in the residual rather than distributing it
    into a loading nobody estimated.
    """
    outcome = composed_outcome()
    deployed = outcome.sized.positions[0].fraction
    unexplained = Decimal("0.00005")

    result = factor_attribution(
        realised=deployed * Decimal("0.09") + unexplained,
        exposures=(
            FactorExposure(
                factor="AAA",
                exposure=deployed,
                factor_return=Decimal("0.09"),
                estimated_asof=KNOWN_AT,
                estimation_note="the sizing fraction, known at the decision.",
            ),
        ),
        period_start=KNOWN_AT,
        period_end=PERIOD_END,
        factors_note=FACTORS_NOTE,
    )

    assert result.specific == unexplained
    residual = next(m for m in result.panel() if m.name == "specific-return")
    assert "NOT alpha" in residual.blind_spot


def test_both_panels_carry_a_blind_spot_on_every_figure() -> None:
    """Nothing leaves this file as a bare number."""
    outcome = composed_outcome()
    deployed = outcome.sized.positions[0].fraction
    brinson = brinson_attribution(composed_book(outcome)).panel()
    factors = factor_attribution(
        realised=deployed * Decimal("0.09"),
        exposures=(
            FactorExposure(
                factor="AAA",
                exposure=deployed,
                factor_return=Decimal("0.09"),
                estimated_asof=KNOWN_AT,
                estimation_note="the sizing fraction, known at the decision.",
            ),
        ),
        period_start=KNOWN_AT,
        period_end=PERIOD_END,
        factors_note=FACTORS_NOTE,
    ).panel()

    assert len(brinson) == 4
    assert len(factors) == 3
    for metric in (*brinson, *factors):
        assert metric.blind_spot.strip()
