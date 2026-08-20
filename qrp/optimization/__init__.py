"""Walk-forward orchestration and hyperparameter search that counts every trial.

`architecture.md` §4.14 gives this package its job — *"orchestrate walk-forward
and parameter studies while **counting every trial** (needed for DSR/PBO)"* — and
§4.15 names the failure it exists to prevent: **silent multiple testing.**

Why the go/no-go gates live here
---------------------------------

P8.2 reported a seam it could not close. `.importlinter` contract 2 places ``ml``
*below* ``backtesting``, so :mod:`qrp.ml.validation` cannot import
:class:`~qrp.backtesting.golden.ReferenceRun` and cannot express, at the type
level, that a path score came from the event-driven engine rather than the
vectorized screen.

**This package is above both.** Contract 2 puts ``optimization`` directly above
``backtesting``, which sits above ``ml``, so both result types are visible here at
once — and :func:`~qrp.optimization.returns.net_of_cost`, the sole constructor of
the series every metric is computed from, calls
:func:`~qrp.backtesting.golden.require_event_driven` on what it is handed. A
:class:`~qrp.backtesting.screen.ScreenResult` is refused by type.

`qrp.backtesting.screen` is not imported anywhere in this package, so the screen's
result type has no name here to be passed under.

**What that does and does not enforce** is stated exactly, because a provenance
claim that overreaches is worse than none:

* **Enforced.** No screen result can reach a gate. There is no annotation
  admitting one, no name for the type, and an isinstance check on the one
  constructor. The realistic failure — someone runs the fast screen for speed and
  feeds the result to a gate — is closed.
* **Not enforced.** A caller who hand-constructs a
  :class:`~qrp.optimization.returns.NetReturnSeries` with fabricated numbers.
  Python has no way to prevent that. What is worth noting is the difference from
  a provenance *flag*: there is no boolean to set and no ``trusted=True``, so
  forging provenance means forging the data, at which point the golden master and
  the trial chain are the defences and not the type system.

The trial count is not a parameter
-----------------------------------

No metric in this package can be constructed without a
:class:`~qrp.optimization.trials.TrialUniverse`, and the universe has no
``count`` field — the number is derived from the trials it holds. See
:mod:`qrp.optimization.trials` for what its hash chain detects and what it does
not.

What P8.3b added
----------------

**White's Reality Check and Hansen's SPA** (:mod:`qrp.optimization.reality`),
**Monte Carlo with drawdown and ruin as distributions**
(:mod:`qrp.optimization.montecarlo`), **crisis replay and constructed shocks**
(:mod:`qrp.optimization.stress`), and the **DSR/PBO half of the golden master**
(:mod:`qrp.optimization.reference`), which lives here rather than in
``qrp/backtesting`` because contract 2 forbids that layer from importing this one.

Both reality checks take the **whole** trial universe and refuse a return matrix
that disagrees with it; drawdown and ruin refuse a single path; the stress
scenarios are backed by **fixtures, never by history**, and
:func:`~qrp.optimization.stress.require_historical` is what stops a fixture being
reported as a replay.

What is still not here
----------------------

**Persistence.** `roadmap.md` M8.3 T7 requires the trial count to be recorded in
an immutable ``validation_history`` row. That table does not exist; creating it is
a stored-data schema change, which `governance.md` §4.2 makes Tier 3. It is filed
as **ADR-0032, `Proposed`**, and until it is ratified and the migration written,
**a trial count does not survive the process that produced it** and M8.3's
acceptance criterion is not fully met.

**Promotion.** `governance.md` §9 makes promotion to live capital non-delegable.
This package produces a verdict and stops. It writes no registry alias and moves
nothing.
"""

from __future__ import annotations

from qrp.optimization.gates import (
    BACKTEST_OVERFITTING_GATE,
    DEFLATED_SHARPE_GATE,
    T_STATISTIC_GATE,
    T_STATISTIC_HURDLE,
    AcceptanceThresholds,
    GateOutcome,
    GoNoGo,
    evaluate_gates,
)
from qrp.optimization.metrics import (
    EULER_MASCHERONI,
    DeflatedSharpe,
    TStatistic,
    deflated_sharpe,
    expected_maximum_sharpe,
    t_statistic,
)
from qrp.optimization.montecarlo import (
    MIN_SIMULATED_PATHS,
    DrawdownDistribution,
    Leverage,
    MetricPanel,
    PanelMetric,
    PeriodsPerYear,
    RuinDistribution,
    RuinThreshold,
    SimulatedPaths,
    drawdown_distribution,
    equity_curve,
    metric_panel,
    nearest_rank,
    ruin_distribution,
    simulate,
    source_digest,
    ulcer_index,
    unsurprising_underwater_bars,
)
from qrp.optimization.pbo import (
    MIN_CONFIGURATIONS,
    MIN_CSCV_PATHS,
    BacktestOverfitting,
    probability_of_backtest_overfitting,
)
from qrp.optimization.reality import (
    Benchmark,
    RealityCheckResult,
    ReturnMatrix,
    aligned_returns,
    reality_check,
    superior_predictive_ability,
)
from qrp.optimization.returns import (
    MIN_OBSERVATIONS,
    NetReturnSeries,
    SharpeDiagnostic,
    net_of_cost,
    sharpe_ratio,
)
from qrp.optimization.stress import (
    HISTORICAL_CRISES,
    CrisisWindow,
    Provenance,
    ScenarioOutcome,
    ScenarioReturns,
    ShockIntensity,
    StressTolerance,
    StressVerdict,
    assess,
    correlation_shock,
    load_scenarios,
    require_historical,
    scenario_tail,
)
from qrp.optimization.trials import (
    GENESIS_DIGEST,
    MIN_TRIALS,
    MIN_TRIALS_FOR_VARIANCE,
    TrialLedger,
    TrialRecord,
    TrialUniverse,
    trial_digest,
)

__all__ = [
    "BACKTEST_OVERFITTING_GATE",
    "DEFLATED_SHARPE_GATE",
    "EULER_MASCHERONI",
    "GENESIS_DIGEST",
    "HISTORICAL_CRISES",
    "MIN_CONFIGURATIONS",
    "MIN_CSCV_PATHS",
    "MIN_OBSERVATIONS",
    "MIN_SIMULATED_PATHS",
    "MIN_TRIALS",
    "MIN_TRIALS_FOR_VARIANCE",
    "T_STATISTIC_GATE",
    "T_STATISTIC_HURDLE",
    "AcceptanceThresholds",
    "BacktestOverfitting",
    "Benchmark",
    "CrisisWindow",
    "DeflatedSharpe",
    "DrawdownDistribution",
    "GateOutcome",
    "GoNoGo",
    "Leverage",
    "MetricPanel",
    "NetReturnSeries",
    "PanelMetric",
    "PeriodsPerYear",
    "Provenance",
    "RealityCheckResult",
    "ReturnMatrix",
    "RuinDistribution",
    "RuinThreshold",
    "ScenarioOutcome",
    "ScenarioReturns",
    "SharpeDiagnostic",
    "ShockIntensity",
    "SimulatedPaths",
    "StressTolerance",
    "StressVerdict",
    "TStatistic",
    "TrialLedger",
    "TrialRecord",
    "TrialUniverse",
    "aligned_returns",
    "assess",
    "correlation_shock",
    "deflated_sharpe",
    "drawdown_distribution",
    "equity_curve",
    "evaluate_gates",
    "expected_maximum_sharpe",
    "load_scenarios",
    "metric_panel",
    "nearest_rank",
    "net_of_cost",
    "probability_of_backtest_overfitting",
    "reality_check",
    "require_historical",
    "ruin_distribution",
    "scenario_tail",
    "sharpe_ratio",
    "simulate",
    "source_digest",
    "superior_predictive_ability",
    "t_statistic",
    "trial_digest",
    "ulcer_index",
    "unsurprising_underwater_bars",
]
