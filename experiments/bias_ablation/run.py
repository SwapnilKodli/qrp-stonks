"""Run the bias-inflation ablation and write ``results.json``.

Usage::

    uv run python -m experiments.bias_ablation.run --out results/bias_ablation

Stages are cumulative. Each one fixes one shortcut on top of the previous stage,
re-runs the whole 25-configuration search, and records the Sharpe the pipeline
would have **reported** for its best configuration. The final step stops
reporting the in-sample winner and asks what that winner earned out of sample
(CSCV), deflated by the number of trials (DSR), with the probability that the
selection picked noise (PBO).

``--no-costs`` skips the event-driven stages so the data, strategy and ML parts
can be exercised on a machine without the compiled event engine.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

import numpy as np

from experiments.bias_ablation.data import (
    PERIODS_PER_YEAR,
    BoolArray,
    FloatArray,
    WeeklyPanel,
    load_text,
    universe_mask,
    weekly_panel,
)
from experiments.bias_ablation.ml import ml_weights, out_of_fold
from experiments.bias_ablation.strategies import (
    annualised_sharpe,
    buy_and_hold,
    period_returns,
    search_space,
)
from qrp.data.market import ecb

#: CSCV blocks. C(16, 8) = 12,870 half/half splits.
CSCV_GROUPS: Final = 16
ML_NAME: Final = "ml|random-forest"
ANNUAL: Final = float(np.sqrt(PERIODS_PER_YEAR))


@dataclass(frozen=True)
class Stage:
    """One cumulative step of the ablation.

    Attributes:
        key: Stable identifier.
        label: What this stage fixes, in plain words.
        detail: The shortcut it removes and what replaces it.
        next_bar: Credit positions with the next period's return.
        costs: Net returns through the event-driven tier.
        point_in_time: Trade the universe as it was, not as it is.
        purged: Validate the ML model with purged rather than shuffled k-fold.
    """

    key: str
    label: str
    detail: str
    next_bar: bool
    costs: bool
    point_in_time: bool
    purged: bool


STAGES: Final = (
    Stage(
        "naive",
        "Naive backtest",
        "Same-bar fills, no costs, today's currencies only, shuffled k-fold, "
        "best of 25 reported as found.",
        next_bar=False,
        costs=False,
        point_in_time=False,
        purged=False,
    ),
    Stage(
        "timing",
        "Trade on the next bar",
        "A position is entered after the ECB publishes the fixing it was decided "
        "on, not credited with the move that produced its own signal.",
        next_bar=True,
        costs=False,
        point_in_time=False,
        purged=False,
    ),
    Stage(
        "costs",
        "Charge trading costs",
        "Spread, commission, slippage and square-root impact from QRP's "
        "event-driven replay.",
        next_bar=True,
        costs=True,
        point_in_time=False,
        purged=False,
    ),
    Stage(
        "universe",
        "Point-in-time universe",
        "Currencies later discontinued (pre-euro legacy currencies, RUB, HRK, "
        "BGN, ...) are traded while they were quoted.",
        next_bar=True,
        costs=True,
        point_in_time=True,
        purged=False,
    ),
    Stage(
        "purged",
        "Purged cross-validation",
        "The ML model is validated with QRP's purged, embargoed k-fold instead "
        "of a shuffled k-fold that leaks overlapping labels.",
        next_bar=True,
        costs=True,
        point_in_time=True,
        purged=True,
    ),
)


def stage_series(
    panel: WeeklyPanel,
    stage: Stage,
    *,
    ml_cache: dict[tuple[bool, bool, bool], FloatArray],
) -> dict[str, Any]:
    """Evaluate every configuration under one stage's conventions.

    Args:
        panel: The weekly panel.
        stage: The stage.
        ml_cache: Out-of-fold predictions, keyed by (next_bar, point_in_time,
            purged), so identical ML fits are not repeated.

    Returns:
        ``weekly`` (name -> float series), ``net`` (name -> NetReturnSeries, cost
        stages only) and ``drag`` (name -> cost drag).
    """
    mask: BoolArray = universe_mask(panel, point_in_time=stage.point_in_time)
    returns = panel.next_bar if stage.next_bar else panel.same_bar
    weights: dict[str, FloatArray] = {
        config.name: config.weights(panel, mask) for config in search_space()
    }
    key = (stage.next_bar, stage.point_in_time, stage.purged)
    if key not in ml_cache:
        ml_cache[key] = out_of_fold(panel, mask, returns, purged=stage.purged)
    weights[ML_NAME] = ml_weights(ml_cache[key], mask)

    weekly: dict[str, FloatArray] = {}
    net: dict[str, Any] = {}
    drag: dict[str, float] = {}
    if stage.costs:
        from experiments.bias_ablation.guarded import event_driven

        for name, matrix in weights.items():
            result = event_driven(panel, matrix, returns)
            weekly[name] = result.weekly
            net[name] = result.series
            drag[name] = float(result.series.cost_drag)
    else:
        for name, matrix in weights.items():
            weekly[name] = period_returns(matrix, returns)[1:]
    return {"weekly": weekly, "net": net, "drag": drag}


def selection(evaluated: dict[str, Any]) -> dict[str, Any]:
    """Run the platform's verdict on the final stage's search.

    Args:
        evaluated: The final stage's ``stage_series`` output.

    Returns:
        The selected configuration with its trial count, out-of-sample Sharpe,
        Deflated Sharpe, PBO, t-statistic and go/no-go outcome.
    """
    from experiments.bias_ablation.guarded import (
        expected_out_of_sample,
        group_sharpes,
        path_distribution,
    )
    from qrp.optimization.gates import AcceptanceThresholds, evaluate_gates
    from qrp.optimization.metrics import deflated_sharpe, t_statistic
    from qrp.optimization.pbo import probability_of_backtest_overfitting
    from qrp.optimization.returns import sharpe_ratio
    from qrp.optimization.trials import TrialLedger

    ledger = TrialLedger()
    for name in sorted(evaluated["net"]):
        ledger.evaluate(name, evaluated["net"][name])
    universe = ledger.seal()
    best = universe.best.configuration
    diagnostic = sharpe_ratio(evaluated["net"][best])
    weekly: dict[str, FloatArray] = evaluated["weekly"]
    distributions = {
        name: path_distribution(weekly[name], CSCV_GROUPS) for name in weekly
    }
    overfitting = probability_of_backtest_overfitting(distributions, universe)
    thresholds = AcceptanceThresholds(
        deflated_sharpe_minimum=Decimal("0.95"),
        deflated_sharpe_basis="skill.md 9, fixed before the run.",
        backtest_overfitting_maximum=Decimal("0.20"),
        backtest_overfitting_basis="skill.md 9, fixed before the run.",
    )
    t = t_statistic(diagnostic, universe)
    deflated = deflated_sharpe(diagnostic, universe)
    verdict = evaluate_gates(t, deflated, overfitting, thresholds)
    in_sample, out_sample = expected_out_of_sample(
        {name: group_sharpes(weekly[name], CSCV_GROUPS) for name in weekly}
    )
    return {
        "best": best,
        "trials": universe.count,
        "in_sample_sharpe": float(diagnostic.value) * ANNUAL,
        "cscv_in_sample_sharpe": in_sample * ANNUAL,
        "cscv_out_of_sample_sharpe": out_sample * ANNUAL,
        "deflated_sharpe": float(deflated.value),
        "expected_max_sharpe_under_null": float(deflated.expected_maximum) * ANNUAL,
        "pbo": float(overfitting.value),
        "cscv_splits": overfitting.combination_count,
        "t_statistic": float(t.value),
        "cost_drag": evaluated["drag"][best],
        "advances": verdict.advances,
        "gates": [
            {
                "name": outcome.name,
                "passed": outcome.passed,
                "observed": float(outcome.observed),
                "threshold": float(outcome.threshold),
            }
            for outcome in verdict.outcomes
        ],
    }


def curve(series: FloatArray) -> list[float]:
    """Return a growth-of-1 curve, rounded for the dashboard.

    Args:
        series: Weekly returns.

    Returns:
        Cumulative wealth.
    """
    return [round(float(v), 5) for v in np.cumprod(1.0 + series)]


def git_commit() -> str:
    """Return the commit the run was made from, or ``unknown``.

    Returns:
        A short hash.
    """
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return result.stdout.strip()


def main() -> None:
    """Run the ablation and write ``results.json``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("results/bias_ablation"))
    parser.add_argument(
        "--cache", type=Path, default=Path("data/ecb/eurofxref-hist.csv")
    )
    parser.add_argument("--no-costs", action="store_true")
    args = parser.parse_args()

    # Read before the run, not after: a commit made while it runs is not its code.
    commit = git_commit()
    panel = weekly_panel(load_text(args.cache))
    stages = [s for s in STAGES if not (args.no_costs and s.costs)]
    ml_cache: dict[tuple[bool, bool, bool], FloatArray] = {}
    reports: list[dict[str, Any]] = []
    evaluated: dict[str, dict[str, Any]] = {}
    for stage in stages:
        result = stage_series(panel, stage, ml_cache=ml_cache)
        evaluated[stage.key] = result
        sharpes = {name: annualised_sharpe(s) for name, s in result["weekly"].items()}
        best = max(sorted(sharpes), key=lambda name: sharpes[name])
        reports.append(
            {
                "key": stage.key,
                "label": stage.label,
                "detail": stage.detail,
                "best": best,
                "reported_sharpe": sharpes[best],
                "sharpes": sharpes,
                "cost_drag": result["drag"],
            }
        )
        print(f"{stage.label:<28} best {best:<22} Sharpe {sharpes[best]:+.3f}")

    final_key = stages[-1].key
    final = evaluated[final_key]
    pit = universe_mask(panel, point_in_time=True)
    benchmark_weights = buy_and_hold().weights(panel, pit)
    dates = [d.date().isoformat() for d in panel.decision_dates[1:]]
    output: dict[str, Any] = {
        "meta": {
            "source": ecb.HISTORICAL_URL,
            "attribution": ecb.ATTRIBUTION,
            "modification": (
                "Daily ECB reference rates were resampled to the last fixing of "
                "each ISO week and converted to returns of holding each currency "
                "against the euro."
            ),
            "first_week": dates[0],
            "last_week": dates[-1],
            "weeks": len(dates),
            "currencies": len(panel.currencies),
            "survivors": int(panel.survivors.sum()),
            "discontinued": {
                code: panel.last_quote[i].date().isoformat()
                for i, code in enumerate(panel.currencies)
                if not panel.survivors[i]
            },
            "configurations": len(final["weekly"]),
            "commit": commit,
        },
        "stages": reports,
    }
    curves: dict[str, Any] = {"dates": dates}
    curves["naive_best"] = curve(evaluated["naive"]["weekly"][reports[0]["best"]])
    if not args.no_costs:
        from experiments.bias_ablation.guarded import event_driven

        output["selection"] = selection(final)
        benchmark = event_driven(panel, benchmark_weights, panel.next_bar)
        output["benchmark"] = {
            "sharpe": annualised_sharpe(benchmark.weekly),
            "cost_drag": float(benchmark.series.cost_drag),
        }
        curves["final_best"] = curve(final["weekly"][output["selection"]["best"]])
        curves["benchmark"] = curve(benchmark.weekly)
        print(
            f"Out-of-sample (CSCV)          best {output['selection']['best']:<22} "
            f"Sharpe {output['selection']['cscv_out_of_sample_sharpe']:+.3f}  "
            f"DSR {output['selection']['deflated_sharpe']:.3f}  "
            f"PBO {output['selection']['pbo']:.3f}"
        )
    output["curves"] = curves
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(
        json.dumps(output, indent=1), encoding="utf-8"
    )
    print(f"wrote {args.out / 'results.json'}")


if __name__ == "__main__":
    main()
