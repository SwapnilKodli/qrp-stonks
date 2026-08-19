"""The combined verdict: all three gates, no override, no partial pass."""

from __future__ import annotations

import dataclasses
import inspect
from decimal import Decimal

import pytest

from qrp.backtesting.golden import ReferenceRun
from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import PathDistribution
from qrp.optimization import (
    T_STATISTIC_HURDLE,
    AcceptanceThresholds,
    GateOutcome,
    GoNoGo,
    NetReturnSeries,
    SharpeDiagnostic,
    TrialLedger,
    TrialUniverse,
    deflated_sharpe,
    evaluate_gates,
    net_of_cost,
    probability_of_backtest_overfitting,
    sharpe_ratio,
    t_statistic,
)
from tests.optimization.conftest import CAPITAL, EMBARGO, HORIZON, wave


def verdict(
    series: NetReturnSeries,
    universe: TrialUniverse,
    distributions: dict[str, PathDistribution],
    thresholds: AcceptanceThresholds,
) -> GoNoGo:
    """Run the full chain for one candidate.

    Args:
        series: The candidate's net-of-cost returns.
        universe: The study's trials.
        distributions: One path distribution per configuration.
        thresholds: The acceptance levels.

    Returns:
        The verdict.
    """
    diagnostic = sharpe_ratio(series)
    return evaluate_gates(
        t_statistic(diagnostic, universe),
        deflated_sharpe(diagnostic, universe),
        probability_of_backtest_overfitting(distributions, universe),
        thresholds,
    )


def test_the_hurdle_is_three_and_the_comparison_is_strict() -> None:
    """Harvey, Liu & Zhu say *greater than* 3.0."""
    assert Decimal("3.0") == T_STATISTIC_HURDLE


def test_a_candidate_clearing_all_three_advances(
    series: NetReturnSeries,
    universe: TrialUniverse,
    distributions: dict[str, PathDistribution],
    thresholds: AcceptanceThresholds,
) -> None:
    """The positive control: without it the gate could refuse everything.

    Args:
        series: The candidate's returns.
        universe: The study's trials.
        distributions: The path distributions.
        thresholds: The acceptance levels.
    """
    ruling = verdict(series, universe, distributions, thresholds)

    assert ruling.advances
    assert ruling.refusals == ()
    assert all(outcome.passed for outcome in ruling.outcomes)


def test_failing_the_t_hurdle_alone_blocks_the_advance(
    run: ReferenceRun,
    universe: TrialUniverse,
    distributions: dict[str, PathDistribution],
    thresholds: AcceptanceThresholds,
) -> None:
    """All three or nothing: two passes do not carry a candidate.

    Args:
        run: The event-driven run.
        universe: The study's trials.
        distributions: The path distributions.
        thresholds: The acceptance levels.
    """
    weak = net_of_cost(
        wave(len(run.rows), Decimal("0.0009"), Decimal("0.004"), 0), run, CAPITAL
    )

    ruling = verdict(weak, universe, distributions, thresholds)

    assert not ruling.advances
    assert "t-statistic" in [outcome.name for outcome in ruling.refusals]
    assert not ruling.t_statistic.passed
    assert ruling.t_statistic.observed <= T_STATISTIC_HURDLE
    assert ruling.backtest_overfitting.passed


def test_failing_pbo_alone_blocks_the_advance(
    series: NetReturnSeries,
    universe: TrialUniverse,
    thresholds: AcceptanceThresholds,
) -> None:
    """A candidate with a superb t and a selection procedure picking noise.

    Args:
        series: The candidate's returns.
        universe: The study's trials.
        thresholds: The acceptance levels.
    """
    mirrored = {
        "config-0": PathDistribution(
            scores=tuple(Decimal(v) for v in ("9", "9", "9", "0", "0", "0")),
            horizon=HORIZON,
            embargo=EMBARGO,
        ),
        "config-1": PathDistribution(
            scores=tuple(Decimal(v) for v in ("5", "5", "5", "5", "5", "5")),
            horizon=HORIZON,
            embargo=EMBARGO,
        ),
        "config-2": PathDistribution(
            scores=tuple(Decimal(v) for v in ("0", "0", "0", "9", "9", "9")),
            horizon=HORIZON,
            embargo=EMBARGO,
        ),
    }

    ruling = verdict(series, universe, mirrored, thresholds)

    assert ruling.t_statistic.passed
    assert not ruling.backtest_overfitting.passed
    assert not ruling.advances


def test_the_verdict_type_has_no_override_of_any_kind() -> None:
    """No ``force``, no ``waive``, no partial-pass state, no settable advance."""
    fields = {field.name for field in dataclasses.fields(GoNoGo)}

    assert fields == {
        "t_statistic",
        "deflated_sharpe",
        "backtest_overfitting",
        "universe",
    }
    assert isinstance(GoNoGo.advances, property)
    assert GoNoGo.advances.fset is None
    for name in ("force", "waive", "override", "approve", "bypass", "with_exception"):
        assert not hasattr(GoNoGo, name)
    assert not any(
        "force" in name or "override" in name or "waive" in name
        for name in inspect.signature(evaluate_gates).parameters
    )


def test_the_verdict_cannot_represent_a_partial_pass(
    series: NetReturnSeries,
    universe: TrialUniverse,
    distributions: dict[str, PathDistribution],
    thresholds: AcceptanceThresholds,
) -> None:
    """``advances`` is ``all``; there is no third value between pass and fail.

    Args:
        series: The candidate's returns.
        universe: The study's trials.
        distributions: The path distributions.
        thresholds: The acceptance levels.
    """
    ruling = verdict(series, universe, distributions, thresholds)
    blocked = dataclasses.replace(
        ruling,
        deflated_sharpe=dataclasses.replace(ruling.deflated_sharpe, passed=False),
    )

    assert blocked.advances is False
    assert len(blocked.refusals) == 1


def test_a_frozen_verdict_cannot_be_flipped_in_place(
    series: NetReturnSeries,
    universe: TrialUniverse,
    distributions: dict[str, PathDistribution],
    thresholds: AcceptanceThresholds,
) -> None:
    """Frozen and slotted: no attribute assignment reaches it.

    Args:
        series: The candidate's returns.
        universe: The study's trials.
        distributions: The path distributions.
        thresholds: The acceptance levels.
    """
    ruling = verdict(series, universe, distributions, thresholds)
    assign = setattr

    with pytest.raises(dataclasses.FrozenInstanceError):
        assign(ruling, "t_statistic", ruling.deflated_sharpe)
    # A read-only property on a frozen, slotted dataclass: the assignment is
    # refused, and which exception the interpreter reaches for depends on the
    # slots rebuild. Both are refusals; neither is a write.
    with pytest.raises((AttributeError, TypeError)):
        assign(ruling, "advances", True)
    assert ruling.advances is True


def test_every_outcome_names_the_number_and_the_level_it_met(
    series: NetReturnSeries,
    universe: TrialUniverse,
    distributions: dict[str, PathDistribution],
    thresholds: AcceptanceThresholds,
) -> None:
    """A gate that reports only pass or fail gets argued with.

    Args:
        series: The candidate's returns.
        universe: The study's trials.
        distributions: The path distributions.
        thresholds: The acceptance levels.
    """
    ruling = verdict(series, universe, distributions, thresholds)

    for outcome in ruling.outcomes:
        assert isinstance(outcome, GateOutcome)
        assert outcome.basis.strip()
    assert "Harvey, Liu & Zhu" in ruling.t_statistic.basis
    assert ruling.t_statistic.threshold == T_STATISTIC_HURDLE


def test_the_verdict_carries_the_trial_universe(
    series: NetReturnSeries,
    universe: TrialUniverse,
    distributions: dict[str, PathDistribution],
    thresholds: AcceptanceThresholds,
) -> None:
    """`skill.md` §13: never a metric without the trials that produced it.

    Args:
        series: The candidate's returns.
        universe: The study's trials.
        distributions: The path distributions.
        thresholds: The acceptance levels.
    """
    assert verdict(series, universe, distributions, thresholds).universe is universe


def test_statistics_from_different_studies_cannot_be_combined(
    series: NetReturnSeries,
    universe: TrialUniverse,
    distributions: dict[str, PathDistribution],
    thresholds: AcceptanceThresholds,
    run: ReferenceRun,
) -> None:
    """Deflating by one search and reporting another is the back-door inflation.

    Args:
        series: The candidate's returns.
        universe: The study's trials.
        distributions: The path distributions.
        thresholds: The acceptance levels.
        run: The event-driven run.
    """
    other = TrialLedger()
    other.evaluate(
        "elsewhere",
        net_of_cost(
            wave(len(run.rows), Decimal("0.004"), Decimal("0.0009"), 1), run, CAPITAL
        ),
    )
    diagnostic = sharpe_ratio(series)

    with pytest.raises(InvariantViolationError, match="different trial universes"):
        evaluate_gates(
            t_statistic(diagnostic, universe),
            deflated_sharpe(diagnostic, other.seal()),
            probability_of_backtest_overfitting(distributions, universe),
            thresholds,
        )


def test_the_thresholds_have_no_defaults() -> None:
    """`governance.md` §9 reserves them to the Founder."""
    assert all(
        field.default is dataclasses.MISSING
        and field.default_factory is dataclasses.MISSING
        for field in dataclasses.fields(AcceptanceThresholds)
    )
    for name in ("default", "defaults", "from_defaults", "recommended", "standard"):
        assert not hasattr(AcceptanceThresholds, name)


def test_a_deflated_sharpe_level_outside_the_unit_interval_is_refused() -> None:
    """Above one it was mistaken for a Sharpe ratio."""
    with pytest.raises(InvariantViolationError, match="PROBABILITY"):
        AcceptanceThresholds(
            deflated_sharpe_minimum=Decimal("1.5"),
            deflated_sharpe_basis="mistaken for a ratio",
            backtest_overfitting_maximum=Decimal("0.2"),
            backtest_overfitting_basis="anything",
        )


def test_a_pbo_level_of_one_is_refused() -> None:
    """It would accept a procedure that picks below-median every single time."""
    with pytest.raises(InvariantViolationError, match=r"\[0, 1\)"):
        AcceptanceThresholds(
            deflated_sharpe_minimum=Decimal("0.95"),
            deflated_sharpe_basis="anything",
            backtest_overfitting_maximum=Decimal(1),
            backtest_overfitting_basis="anything",
        )


def test_a_threshold_without_a_written_basis_is_refused() -> None:
    """A number with no recorded reason is indistinguishable from a guess."""
    with pytest.raises(InvariantViolationError, match="is blank"):
        AcceptanceThresholds(
            deflated_sharpe_minimum=Decimal("0.95"),
            deflated_sharpe_basis="   ",
            backtest_overfitting_maximum=Decimal("0.2"),
            backtest_overfitting_basis="anything",
        )


def test_the_t_hurdle_is_reachable_by_no_configuration_path(
    series: NetReturnSeries,
    universe: TrialUniverse,
    distributions: dict[str, PathDistribution],
    thresholds: AcceptanceThresholds,
) -> None:
    """``AcceptanceThresholds`` carries two levels, and the hurdle is not one.

    Args:
        series: The candidate's returns.
        universe: The study's trials.
        distributions: The path distributions.
        thresholds: The acceptance levels.
    """
    names = {field.name for field in dataclasses.fields(AcceptanceThresholds)}

    assert not any("t_statistic" in name or "hurdle" in name for name in names)
    assert verdict(
        series, universe, distributions, thresholds
    ).t_statistic.threshold == (Decimal("3.0"))


def test_the_raw_sharpe_is_not_a_field_of_any_verdict_type(
    series: NetReturnSeries,
    universe: TrialUniverse,
    distributions: dict[str, PathDistribution],
    thresholds: AcceptanceThresholds,
) -> None:
    """The number is reportable; the diagnostic type does not enter the verdict.

    Args:
        series: The candidate's returns.
        universe: The study's trials.
        distributions: The path distributions.
        thresholds: The acceptance levels.
    """
    ruling = verdict(series, universe, distributions, thresholds)

    for value in dataclasses.asdict(ruling).values():
        assert not isinstance(value, SharpeDiagnostic)
    for field in (*dataclasses.fields(GoNoGo), *dataclasses.fields(GateOutcome)):
        assert field.type != "SharpeDiagnostic"
