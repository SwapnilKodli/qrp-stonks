"""The guarded arm: costs from QRP's event-driven replay, verdicts from its gates.

Each currency's weekly trades become :class:`~qrp.backtesting.conversion.Prediction`
objects, pass through M-CONV.1's converter, are replayed by
:func:`~qrp.backtesting.golden.run_reference` (the Rust event engine, fills and
the nine-component cost model), and are netted by
:func:`~qrp.optimization.returns.net_of_cost`. Nothing here computes a cost.

Sizing convention
-----------------

The converter's realised return is a fraction of capital, so an event carries
``weight x period return``. Its order quantity is the **trade** -- the change in
weight times capital -- quoted at a normalised price of 100 so that notional is
exactly ``|change in weight| x capital`` whatever the currency's quote level. A
period whose weight did not change still needs an event to carry its return
through the event-driven tier, so it is booked as a one-unit ticket: its cost is
below 1e-8 of capital and is stated rather than hidden.

Portfolio series
----------------

One run per currency, because spreads differ by currency and ``run_reference``
takes one cost model. The portfolio's weekly net return is the **sum** of that
week's net event returns across currencies. Every summand came out of
``net_of_cost``; the sum is re-wrapped with the runs' total cost drag and event
count so the provenance stamp travels with it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from math import comb
from typing import Final

import numpy as np

from experiments.bias_ablation.data import FloatArray, WeeklyPanel
from qrp.backtesting.conversion import BarWindow, Prediction, convert, gross_returns
from qrp.backtesting.costs import CostModel, CostSchedule
from qrp.backtesting.golden import run_reference
from qrp.backtesting.impact import (
    LinearPermanentImpact,
    SquareRootImpact,
    TemporaryImpactExponent,
)
from qrp.core.money import Currency, Money
from qrp.ml.validation.cpcv import PathDistribution
from qrp.ml.validation.splitters import Embargo, LabelHorizon
from qrp.optimization.returns import NetReturnSeries, net_of_cost

#: The capital base. Costs and returns are fractions of it.
CAPITAL: Final = Money.of("1000000", Currency("USD"))
#: Normalised quote, so notional = quantity x 100 = |change in weight| x capital.
PRICE: Final = Decimal(100)

#: Currencies with institutional-size, tight-spread markets (G10 plus the
#: pegged or deep Asian and Nordic crosses). Everything else is priced wider.
LIQUID: Final = frozenset(
    {"USD", "JPY", "GBP", "CHF", "AUD", "CAD", "NZD", "SEK", "NOK", "DKK", "HKD", "SGD"}
)
#: Half-spreads, as fractions of mid. 1 bp for liquid crosses, 5 bp otherwise.
HALF_SPREAD_LIQUID: Final = Decimal("0.0001")
HALF_SPREAD_OTHER: Final = Decimal("0.0005")
#: Weekly traded volume assumed available, in euro, by liquidity tier.
WEEKLY_VOLUME_LIQUID: Final = Decimal("10000000000")
WEEKLY_VOLUME_OTHER: Final = Decimal("500000000")


def cost_model(currency: str) -> CostModel:
    """Return the FX cost model for one currency.

    Square-root temporary impact and linear permanent impact, as the reference
    model; FX-appropriate rates: no transaction tax, no exchange or regulatory
    fee, a 0.2 bp prime-broker commission, 1 bp slippage. Financing is set to
    zero **and so is carry**: the ECB file has no interest rates, so neither the
    cost of nor the income from holding a currency is modelled.

    Args:
        currency: ISO code.

    Returns:
        The model.
    """
    return CostModel(
        temporary=SquareRootImpact(
            coefficient=Decimal("1"), exponent=TemporaryImpactExponent(Decimal("0.5"))
        ),
        permanent=LinearPermanentImpact(coefficient=Decimal("0.1")),
        schedule=CostSchedule(
            half_spread=HALF_SPREAD_LIQUID if currency in LIQUID else HALF_SPREAD_OTHER,
            commission_rate=Decimal("0.00002"),
            exchange_fee_rate=Decimal(0),
            regulatory_fee_rate=Decimal(0),
            tax_rate=Decimal(0),
            tax_on_sells_only=False,
            financing_rate_annual=Decimal(0),
            slippage_rate=Decimal("0.0001"),
        ),
    )


def _volatility(returns: FloatArray, t: int) -> str:
    """Return the trailing 52-week volatility known at week ``t``.

    Args:
        returns: One currency's weekly returns.
        t: Decision index.

    Returns:
        Weekly standard deviation as a decimal string, floored at 0.1%.
    """
    window = returns[max(0, t - 52) : t]
    window = window[~np.isnan(window)]
    sigma = float(window.std(ddof=1)) if window.size > 2 else 0.01
    return f"{max(sigma, 0.001):.6f}"


def currency_predictions(
    panel: WeeklyPanel, weights: FloatArray, returns: FloatArray, column: int
) -> list[Prediction]:
    """Turn one currency's weekly positions into converter predictions.

    Args:
        panel: The weekly panel.
        weights: Portfolio weights, ``(weeks, currencies)``.
        returns: Next-bar returns, ``(weeks, currencies)``.
        column: The currency's column.

    Returns:
        One prediction per week the currency was held or traded.
    """
    code = panel.currencies[column]
    capital = CAPITAL.amount
    volume = (WEEKLY_VOLUME_LIQUID if code in LIQUID else WEEKLY_VOLUME_OTHER) / PRICE
    out: list[Prediction] = []
    previous = 0.0
    for t in range(1, panel.weeks):
        weight = float(weights[t, column])
        realised = returns[t, column]
        if (weight == 0.0 and previous == 0.0) or np.isnan(realised):
            previous = weight if not np.isnan(realised) else 0.0
            continue
        change = Decimal(repr(weight - previous))
        units = max((abs(change) * capital / PRICE).quantize(Decimal(1)), Decimal(1))
        bar_open = int(panel.decision_available[t - 1].timestamp())
        bar_close = int(panel.decision_available[t].timestamp())
        out.append(
            Prediction(
                bar=BarWindow(
                    open_ts=bar_open, close_ts=bar_close, available_ts=bar_close
                ),
                feature_available_ts=bar_close,
                available_ts=bar_close + 60,
                instrument=f"EUR{code}",
                side="BUY" if change >= 0 else "SELL",
                quantity=str(units),
                price=str(PRICE),
                depth=str(units * 10),
                queue_ahead="0",
                volatility=_volatility(returns[:, column], t),
                market_volume=str(volume),
                financed_days="0",
                realised_return=f"{weight * float(realised):.12f}",
            )
        )
        previous = weight
    return out


@dataclass(frozen=True)
class GuardedResult:
    """One configuration's event-driven, net-of-cost portfolio series.

    Attributes:
        series: Weekly net returns, wrapped with cost drag and event count.
        weekly: The same values as floats, aligned to the panel's weeks.
    """

    series: NetReturnSeries
    weekly: FloatArray


def event_driven(
    panel: WeeklyPanel, weights: FloatArray, returns: FloatArray
) -> GuardedResult:
    """Replay a configuration through the event-driven tier, one run per currency.

    Args:
        panel: The weekly panel.
        weights: Portfolio weights.
        returns: Next-bar returns.

    Returns:
        The portfolio's weekly net series.
    """
    # The converter stamps each event at the end of its knowability chain, which
    # is the prediction's available_ts: the decision's publication instant + 60 s.
    week_of: dict[int, int] = {
        int(stamp.timestamp()) + 60: t
        for t, stamp in enumerate(panel.decision_available)
    }
    totals = [Decimal(0)] * panel.weeks
    drag = Decimal(0)
    events = 0
    for column, code in enumerate(panel.currencies):
        predictions = currency_predictions(panel, weights, returns, column)
        if not predictions:
            continue
        stream = convert(predictions)
        run = run_reference(stream.events, model=cost_model(code))
        net = net_of_cost(gross_returns(run, stream), run, CAPITAL)
        drag += net.cost_drag
        events += net.events_delivered
        for row, value in zip(run.rows, net.values, strict=True):
            totals[week_of[row.event_ts]] += value
    # The first week has no position (it needs a trailing return), so it is dropped.
    values = tuple(totals[1:])
    return GuardedResult(
        series=NetReturnSeries(values=values, cost_drag=drag, events_delivered=events),
        weekly=np.array([float(v) for v in values], dtype=np.float64),
    )


def group_sharpes(weekly: FloatArray, groups: int) -> tuple[Decimal, ...]:
    """Return the per-period Sharpe in each of ``groups`` contiguous blocks.

    Args:
        weekly: Weekly returns.
        groups: Number of blocks.

    Returns:
        One score per block.
    """
    scores: list[Decimal] = []
    for block in np.array_split(weekly, groups):
        deviation = float(block.std(ddof=1))
        scores.append(
            Decimal(repr(float(block.mean()) / deviation if deviation else 0.0))
        )
    return tuple(scores)


def path_distribution(weekly: FloatArray, groups: int) -> PathDistribution:
    """Wrap a configuration's block scores as a CPCV path distribution.

    Args:
        weekly: Weekly returns.
        groups: Number of blocks.

    Returns:
        The distribution PBO consumes.
    """
    return PathDistribution(
        scores=group_sharpes(weekly, groups),
        horizon=LabelHorizon(1),
        embargo=Embargo(Decimal("0.01")),
    )


def expected_out_of_sample(
    scores: dict[str, tuple[Decimal, ...]],
) -> tuple[float, float]:
    """CSCV: the out-of-sample Sharpe of whichever configuration won in-sample.

    Mirrors :func:`~qrp.optimization.pbo.probability_of_backtest_overfitting`'s
    partition, and reports what that function does not: how good the selected
    configuration actually was on the half it was not selected on.

    Args:
        scores: Per-configuration block scores.

    Returns:
        Mean in-sample and mean out-of-sample per-period Sharpe of the selected
        configuration, averaged over every half/half split.
    """
    names = sorted(scores)
    paths = len(scores[names[0]])
    positions = tuple(range(paths))
    in_total = 0.0
    out_total = 0.0
    for in_sample in combinations(positions, paths // 2):
        out_sample = tuple(p for p in positions if p not in in_sample)

        def mean(name: str, chosen: tuple[int, ...]) -> float:
            return sum(float(scores[name][p]) for p in chosen) / len(chosen)

        best = max(names, key=lambda name: (mean(name, in_sample), name))
        in_total += mean(best, in_sample)
        out_total += mean(best, out_sample)
    splits = comb(paths, paths // 2)
    return in_total / splits, out_total / splits
