"""M-DATA.1 U5 — the composed decision path, over real prices, end to end.

**The milestone's deliverable.** Everything else in M-DATA.1 is scaffolding for
this: the platform has never once run on data it did not generate itself.

The chain, and every link is the shipped one rather than a stand-in:

    ECB reference rates (committed fixture, real fixings)
      -> survivorship-free universe reconstructed from history
      -> signals from realised moves
      -> TargetWeights -> sizing -> RISK VETO -> orders -> fills
      -> M-CONV.1's converter -> run_reference -> net_of_cost
      -> TrialLedger -> t-statistic, Deflated Sharpe, PBO -> GoNoGo

**What this asserts is not that it made money.** It asserts the machine ran end
to end on prices it did not invent, that the verdict carries its trial count, and
that the bias marks travelled with it. `pytest -s` prints the trace.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.backtesting.conversion import BarWindow, Prediction, convert, gross_returns
from qrp.backtesting.golden import run_reference
from qrp.core.money import Money
from qrp.core.sizing import KellyFraction, PositionCap, VolatilityForecast
from qrp.data.market.ecb import ATTRIBUTION, discontinued_at, parse_reference_rates
from qrp.data.market.survivorship import from_current_quotes, from_history
from qrp.execution.composition import (
    DecisionInputs,
    DecisionPipeline,
    ReferencePrice,
)
from qrp.ml.validation.cpcv import PathDistribution
from qrp.ml.validation.splitters import Embargo, LabelHorizon
from qrp.optimization.gates import AcceptanceThresholds, evaluate_gates
from qrp.optimization.metrics import deflated_sharpe, t_statistic
from qrp.optimization.pbo import probability_of_backtest_overfitting
from qrp.optimization.returns import net_of_cost, sharpe_ratio
from qrp.optimization.trials import TrialLedger
from qrp.portfolio.weights import TargetWeights, Weights
from qrp.risk.engine import RiskEngine
from qrp.risk.limits import BookState, ControlStage
from qrp.risk.measures import ConfidenceLevel, LossSample, ValueAtRisk
from qrp.risk.sizing import SizingPolicy
from qrp.strategies.signals import Signal, SignalDirection
from tests.execution.conftest import (
    INSTRUMENT,
    USD,
    limit_book,
    simulated_broker,
)

FIXTURE: Final = Path(__file__).parent / "fixtures" / "ecb_reference_rates.fixture.csv"
CAPITAL: Final = Money.of("1000000", USD)
LEVEL: Final = ConfidenceLevel(Decimal("0.975"))

#: The currencies traded. Four majors, all quoted throughout the fixture window.
TRADED: Final = ("USD", "GBP", "JPY", "CHF")

POLICY: Final = SizingPolicy(
    kelly=KellyFraction.quarter(),
    cap=PositionCap(Decimal("0.10")),
    volatility_target=Decimal("0.15"),
    max_leverage=Decimal("2.0"),
)

THRESHOLDS: Final = AcceptanceThresholds(
    deflated_sharpe_minimum=Decimal("0.95"),
    deflated_sharpe_basis=(
        "skill.md 9's promotion bar. Set before this run and not adjusted after "
        "seeing it -- a threshold moved to admit the result it was applied to "
        "measures nothing."
    ),
    backtest_overfitting_maximum=Decimal("0.20"),
    backtest_overfitting_basis=(
        "skill.md 9. Above this the selection procedure is picking noise more "
        "often than one run in five, which makes the winner's rank uninformative."
    ),
)


def observed_book(asof: datetime) -> BookState:
    """Return the observed book at the same instant as the proposal.

    ``tests/execution/conftest.book_state`` is pinned to that suite's own
    ``KNOWN_AT``, and the Risk Engine REFUSES to rule on a proposal and a book
    from different moments -- correctly, because that compares two different
    states of the world and calls the answer a risk decision. So the book is
    built here at this run's decision instant rather than the fixture's.

    Args:
        asof: The decision instant.

    Returns:
        The observed book.
    """
    return BookState(
        exposures={"AAA": Decimal("0.10")},
        sectors={"AAA": "TECH"},
        equity=Decimal(1_000_000),
        peak_equity=Decimal(1_000_000),
        max_pairwise_correlation=Decimal("0.30"),
        volatility=VolatilityForecast(Decimal("0.18"), asof),
        losses=LossSample(
            losses=tuple(Decimal(index) / Decimal(10_000) for index in range(200)),
            available_ts=asof,
        ),
        asof=asof,
        available_ts=asof,
    )


def rates() -> object:
    """Parse the committed ECB fixture.

    Returns:
        The long frame of real fixings.
    """
    return parse_reference_rates(FIXTURE.read_text(encoding="utf-8"))


def series_for(frame: object, code: str) -> list[tuple[datetime, Decimal]]:
    """Return one currency's fixings in date order.

    Args:
        frame: The parsed frame.
        code: The ISO code.

    Returns:
        (date, rate) pairs, oldest first.
    """
    import polars as pl

    assert isinstance(frame, pl.DataFrame)
    rows = frame.filter(pl.col("currency") == code).sort("date")
    return [
        (stamp, Decimal(str(rate)))
        for stamp, rate in zip(
            rows["date"].to_list(), rows["rate"].to_list(), strict=True
        )
    ]


def test_the_composed_decision_path_runs_over_real_prices(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """U5. The machine, end to end, on prices it did not generate.

    Args:
        capsys: pytest capture, so the trace is printed rather than asserted at.
    """
    frame = rates()
    asof = datetime(2026, 8, 20, 23, 0, tzinfo=UTC)

    # --- the universe, reconstructed from history -----------------------------
    import polars as pl

    assert isinstance(frame, pl.DataFrame)
    known = frame.filter(pl.col("available_ts") <= asof)
    from qrp.core.instrument import InstrumentId

    universe = from_history(
        [InstrumentId(c) for c in sorted(set(known["currency"].to_list()))], asof
    )
    stale = discontinued_at(frame, asof)
    quoted_only = from_current_quotes(
        [InstrumentId(c) for c in TRADED],
        asof,
        source="ECB euro reference rates",
        discontinued=dict(stale),
    )

    # --- real prices ----------------------------------------------------------
    latest: dict[str, tuple[datetime, Decimal]] = {}
    moves: dict[str, Decimal] = {}
    for code in TRADED:
        points = series_for(frame, code)
        assert len(points) > 30, f"{code} has too little real history to trade"
        latest[code] = points[-1]
        previous = points[-2][1]
        moves[code] = (points[-1][1] - previous) / previous

    # --- signals from realised moves -----------------------------------------
    signal_ts = asof - timedelta(hours=1)
    signals = tuple(
        Signal(
            strategy_key="fx-carry@1",
            instrument_id=INSTRUMENT.figi,
            direction=(
                SignalDirection.LONG if moves[code] >= 0 else SignalDirection.SHORT
            ),
            conviction=min(abs(moves[code]) * Decimal("50"), Decimal("1")),
            asof=signal_ts,
            available_ts=signal_ts,
        )
        for code in TRADED
    )

    # --- the composed decision path ------------------------------------------
    pipeline = DecisionPipeline(
        execution=simulated_broker(),
        engine=RiskEngine(limits=limit_book(), diagnostic_var=ValueAtRisk(LEVEL)),
        stage=ControlStage.PRE_TRADE,
    )
    outcome = pipeline.run(
        DecisionInputs(
            signals=signals,
            weights=TargetWeights.from_signals(
                Weights(assets=("AAA",), values=(1.0,)), signals, asof
            ),
            prices={
                "AAA": ReferencePrice(
                    instrument=INSTRUMENT,
                    price=Money.of(str(round(latest["USD"][1] * 100, 2)), USD),
                    available_ts=asof,
                )
            },
            edges={"AAA": Decimal("0.05")},
            forecast=VolatilityForecast(Decimal("0.12"), asof - timedelta(days=1)),
            policy=POLICY,
            capital=CAPITAL,
            asof=asof,
            strategy_id="fx-carry-1",
        ),
        observed_book(asof),
    )

    # --- through M-CONV.1's converter, so the run is event-driven -------------
    ledger = TrialLedger()
    distributions: dict[str, PathDistribution] = {}
    for code in TRADED:
        points = series_for(frame, code)[-24:]
        predictions = []
        for index in range(1, len(points)):
            stamp, rate = points[index]
            previous = points[index - 1][1]
            bar_open = int(points[index - 1][0].timestamp())
            bar_close = int(stamp.timestamp())
            predictions.append(
                Prediction(
                    bar=BarWindow(
                        open_ts=bar_open,
                        close_ts=bar_close,
                        available_ts=bar_close,
                    ),
                    feature_available_ts=bar_close,
                    available_ts=bar_close + 3600,
                    instrument=f"EUR{code}",
                    side="BUY" if rate >= previous else "SELL",
                    quantity="100",
                    price=str(round(rate * 100, 4)),
                    depth="100000",
                    queue_ahead="0",
                    volatility="0.02",
                    market_volume="1000000",
                    financed_days="1",
                    realised_return=str(round((rate - previous) / previous, 8)),
                )
            )
        stream = convert(predictions)
        run = run_reference(stream.events)
        series = net_of_cost(gross_returns(run, stream), run, CAPITAL)
        ledger.evaluate(f"fx-carry|{code}", series)
        scores = tuple(series.values[:8])
        distributions[f"fx-carry|{code}"] = PathDistribution(
            scores=scores, horizon=LabelHorizon(1), embargo=Embargo(Decimal("0.02"))
        )
        if code == TRADED[-1]:
            final_series = series

    universe_of_trials = ledger.seal()
    diagnostic = sharpe_ratio(final_series)
    verdict = evaluate_gates(
        t_statistic(diagnostic, universe_of_trials),
        deflated_sharpe(diagnostic, universe_of_trials),
        probability_of_backtest_overfitting(distributions, universe_of_trials),
        THRESHOLDS,
    )

    # --- the report -----------------------------------------------------------
    with capsys.disabled():
        print("\n" + "=" * 78)
        print("M-DATA.1 U5 - THE COMPOSED DECISION PATH OVER REAL PRICES")
        print("=" * 78)
        print(f"\n{ATTRIBUTION}")
        print(f"fixture: {FIXTURE.name}  (real fixings, LABELLED as a fixture)")
        print(f"decision instant (asof): {asof.isoformat()}")

        print("\n-- UNIVERSE ------------------------------------------------")
        print(f"  reconstructed from history: {len(universe.instruments)} currencies")
        print(f"  survivorship mark: {universe.survivorship}")
        print(f"  discontinued in the fixture window: {sorted(stale)}")
        print("  the same universe from CURRENT QUOTES carries a mark:")
        assert quoted_only.survivorship is not None
        print(f"    omitted: {list(quoted_only.survivorship.omitted)}")

        print("\n-- REAL PRICES (last fixing in the fixture) ----------------")
        for code in TRADED:
            stamp, rate = latest[code]
            print(f"  EUR/{code}  {stamp.date()}  {rate}   move {moves[code]:+.6f}")

        print("\n-- SIGNALS -------------------------------------------------")
        for signal, code in zip(signals, TRADED, strict=True):
            print(
                f"  {code}: {signal.direction.value:<5} conviction "
                f"{signal.conviction}  available {signal.available_ts.isoformat()}"
            )

        print("\n-- SIZED POSITIONS -----------------------------------------")
        for position in outcome.sized.positions:
            print(
                f"  {position.instrument}: fraction {position.fraction} "
                f"(uncapped {position.uncapped_fraction}, "
                f"cap bound: {position.cap_bound})"
            )

        print("\n-- RISK VERDICT --------------------------------------------")
        print(f"  {outcome.verdict}")

        print("\n-- ORDERS AND FILLS ----------------------------------------")
        print(f"  outcome.available_ts: {outcome.available_ts.isoformat()}")
        print(f"  asof:                 {outcome.asof.isoformat()}")
        print(
            f"  decided no earlier than it could have known: "
            f"{outcome.available_ts >= outcome.asof}"
        )

        print("\n-- COSTS, through net_of_cost ------------------------------")
        print(f"  observations:     {final_series.observations}")
        print(f"  events_delivered: {final_series.events_delivered}")
        print(f"  cost_drag:        {final_series.cost_drag}")

        print("\n-- GO / NO-GO ----------------------------------------------")
        print(f"  trials counted:  {universe_of_trials.count}")
        print(f"  configurations:  {sorted(distributions)}")
        print(f"  verdict:         {verdict}")
        print("=" * 78 + "\n")

    # --- what is actually asserted -------------------------------------------
    assert universe.is_survivorship_free
    assert quoted_only.survivorship is not None, "the marked path cannot be unmarked"
    assert outcome.available_ts >= outcome.asof
    assert final_series.events_delivered > 0, "the run was event-driven"
    assert universe_of_trials.count == len(TRADED), "every configuration counted"
    assert verdict is not None
