"""Reality Check and SPA, and the consistency check that guards both."""

from __future__ import annotations

from decimal import Decimal
from typing import Final

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.backtesting.golden import ReferenceRun
from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import BlockBootstrap, BlockLength
from qrp.optimization import (
    Benchmark,
    NetReturnSeries,
    TrialLedger,
    TrialUniverse,
    aligned_returns,
    net_of_cost,
    reality_check,
    superior_predictive_ability,
)
from tests.optimization.conftest import CAPITAL, wave

BLOCK: Final = BlockLength(
    bars=4, threshold=Decimal("0.2"), measured_autocorrelation=Decimal("0.5")
)
BOOTSTRAP: Final = BlockBootstrap(block=BLOCK, resamples=200)

#: Levels close enough to the fixture's cost drag that the p-values land
#: strictly inside (0, 1). At the stronger levels used elsewhere both tests
#: return zero, and a comparison of two zeros passes while measuring nothing.
MARGINAL: Final = {"a": "0.00075", "b": "0.00070"}


def study(
    run: ReferenceRun, levels: dict[str, str]
) -> tuple[TrialUniverse, dict[str, NetReturnSeries]]:
    """Build a study and the matrix that describes it.

    Args:
        run: The event-driven run.
        levels: Configuration name to mean gross return.

    Returns:
        The sealed universe and the matching series.
    """
    ledger = TrialLedger()
    series: dict[str, NetReturnSeries] = {}
    for index, (name, level) in enumerate(sorted(levels.items())):
        series[name] = net_of_cost(
            wave(len(run.rows), Decimal(level), Decimal("0.0012"), index), run, CAPITAL
        )
        ledger.evaluate(name, series[name])
    return ledger.seal(), series


def cash(periods: int) -> Benchmark:
    """Return a zero benchmark, written rather than defaulted.

    Args:
        periods: How many periods.

    Returns:
        The benchmark.
    """
    return Benchmark(
        name="cash (zero return, costlessly held)",
        returns=tuple(Decimal(0) for _ in range(periods)),
    )


def test_a_matching_matrix_is_accepted(run: ReferenceRun) -> None:
    """The positive control, without which every refusal below proves nothing.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018", "c": "0.0024"})

    matrix = aligned_returns(series, universe, cash(len(run.rows)))

    assert matrix.names == ("a", "b", "c")
    assert matrix.observations == len(run.rows)
    assert len(matrix.excess) == 3


def test_a_subset_of_the_search_is_refused(run: ReferenceRun) -> None:
    """The load-bearing check: a correction over a subset corrects for nothing.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018", "c": "0.0024"})
    del series["b"]

    with pytest.raises(InvariantViolationError, match="does not describe this study"):
        aligned_returns(series, universe, cash(len(run.rows)))


def test_the_refusal_names_what_is_missing(run: ReferenceRun) -> None:
    """A refusal that does not say which configuration gets argued with.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018", "c": "0.0024"})
    del series["b"]

    with pytest.raises(InvariantViolationError) as raised:
        aligned_returns(series, universe, cash(len(run.rows)))

    assert "'b'" in str(raised.value)


def test_an_extra_configuration_is_refused(run: ReferenceRun) -> None:
    """The other direction: a matrix wider than the search it claims to describe.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018"})
    series["never-evaluated"] = series["a"]

    with pytest.raises(InvariantViolationError, match="never recorded"):
        aligned_returns(series, universe, cash(len(run.rows)))


def test_a_series_that_does_not_reproduce_its_recorded_sharpe_is_refused(
    run: ReferenceRun,
) -> None:
    """The subtlest disagreement: right names, wrong numbers.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018"})
    series["b"] = net_of_cost(
        wave(len(run.rows), Decimal("0.0009"), Decimal("0.0012"), 3), run, CAPITAL
    )

    with pytest.raises(InvariantViolationError, match="does not reproduce") as raised:
        aligned_returns(series, universe, cash(len(run.rows)))

    assert "'b'" in str(raised.value)


def test_a_study_that_repeats_a_configuration_is_refused(run: ReferenceRun) -> None:
    """A matrix keyed by name cannot represent two series under one name.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018"})
    ledger = TrialLedger()
    for trial in universe.trials:
        ledger.evaluate(trial.configuration, series[trial.configuration])
    ledger.evaluate("a", series["a"])

    with pytest.raises(InvariantViolationError, match="more than once"):
        aligned_returns(series, ledger.seal(), cash(len(run.rows)))


def test_a_misaligned_benchmark_is_refused(run: ReferenceRun) -> None:
    """Excess returns from misaligned series pair the wrong periods.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018"})

    with pytest.raises(InvariantViolationError, match="periods and the config"):
        aligned_returns(series, universe, cash(len(run.rows) - 1))


def test_a_benchmark_needs_a_name() -> None:
    """Beating cash and beating an index are different results."""
    with pytest.raises(InvariantViolationError, match="needs a name"):
        Benchmark(name="  ", returns=(Decimal(0),))


def test_both_tests_produce_a_p_value_in_the_unit_interval(
    run: ReferenceRun,
) -> None:
    """Neither can leave ``[0, 1]``: both are fractions of enumerated resamples.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018", "c": "0.0024"})
    matrix = aligned_returns(series, universe, cash(len(run.rows)))

    for result in (
        reality_check(matrix, BOOTSTRAP, universe),
        superior_predictive_ability(matrix, BOOTSTRAP, universe),
    ):
        assert Decimal(0) <= result.p_value <= Decimal(1)
        assert result.resamples == 200
        assert result.universe is universe
        assert result.best in matrix.names


def test_the_reality_check_never_recentres(run: ReferenceRun) -> None:
    """Which is the whole difference between the two tests.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "-0.0200", "c": "0.0024"})
    matrix = aligned_returns(series, universe, cash(len(run.rows)))

    assert reality_check(matrix, BOOTSTRAP, universe).recentred == 0


def test_spa_recentres_a_hopeless_configuration(run: ReferenceRun) -> None:
    """Hansen (2005): a model too poor to be the best stops shifting the null.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "-0.0200", "c": "0.0024"})
    matrix = aligned_returns(series, universe, cash(len(run.rows)))

    assert superior_predictive_ability(matrix, BOOTSTRAP, universe).recentred >= 1


def test_adding_a_hopeless_model_moves_the_reality_check_and_not_spa(
    run: ReferenceRun,
) -> None:
    """`skill.md` §11: SPA is *less sensitive to inclusion of poor models*.

    The measured statement of the preference rather than a citation of it. The
    same two real configurations are tested with and without a third that loses
    money in every period; the Reality Check's p-value rises and SPA's does not
    move at all.

    **The levels are marginal on purpose.** At the strong levels used elsewhere
    in this module both p-values saturate at zero, and a comparison of two zeros
    would pass while measuring nothing.

    Args:
        run: The event-driven run.
    """
    benchmark = cash(len(run.rows))
    without_universe, without_series = study(run, MARGINAL)
    with_universe, with_series = study(run, {**MARGINAL, "hopeless": "-0.0200"})
    before = aligned_returns(without_series, without_universe, benchmark)
    after = aligned_returns(with_series, with_universe, benchmark)

    rc_before = reality_check(before, BOOTSTRAP, without_universe).p_value
    rc_after = reality_check(after, BOOTSTRAP, with_universe).p_value
    spa_before = superior_predictive_ability(
        before, BOOTSTRAP, without_universe
    ).p_value
    spa_after = superior_predictive_ability(after, BOOTSTRAP, with_universe).p_value

    assert Decimal(0) < rc_before < Decimal(1), "the comparison would be vacuous"
    assert rc_after > rc_before
    assert spa_after == spa_before


def test_each_further_hopeless_model_raises_the_reality_check_again(
    run: ReferenceRun,
) -> None:
    """Monotone in the direction the paper states, not merely different once.

    Args:
        run: The event-driven run.
    """
    benchmark = cash(len(run.rows))
    values: list[Decimal] = []
    extras: dict[str, str] = {}
    for index, level in enumerate(("-0.0200", "-0.0150", "-0.0100")):
        universe, series = study(run, {**MARGINAL, **extras})
        matrix = aligned_returns(series, universe, benchmark)
        values.append(reality_check(matrix, BOOTSTRAP, universe).p_value)
        extras[f"hopeless-{index}"] = level

    assert values == sorted(values)
    assert values[0] < values[-1]


def test_spa_is_never_more_conservative_than_the_reality_check(
    run: ReferenceRun,
) -> None:
    """Re-centring can only lower the bootstrapped maximum, so p can only fall.

    That is the direction Hansen's paper states, and the reason `skill.md` §11
    calls SPA *less conservative*.

    Args:
        run: The event-driven run.
    """
    universe, series = study(
        run, {**MARGINAL, "h1": "-0.0200", "h2": "-0.0150", "h3": "-0.0100"}
    )
    matrix = aligned_returns(series, universe, cash(len(run.rows)))

    spa = superior_predictive_ability(matrix, BOOTSTRAP, universe).p_value
    rc = reality_check(matrix, BOOTSTRAP, universe).p_value

    assert spa < rc, "the two agree, so this asserts nothing"


def test_the_p_value_rests_on_as_many_distinct_resamples_as_were_requested(
    run: ReferenceRun,
) -> None:
    """The P8.3b regression, asserted where the number is consumed.

    The bootstrap's affine placement used to cap distinct resamples at the
    series length, so a p-value reported over 200 rested on 40 -- and that
    coarseness made the Reality Check and SPA return identical values on every
    fixture, which read as a design problem rather than a bootstrap defect.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, MARGINAL)
    matrix = aligned_returns(series, universe, cash(len(run.rows)))

    result = superior_predictive_ability(matrix, BOOTSTRAP, universe)

    assert result.distinct_resamples == result.resamples == 200


def test_a_single_configuration_study_has_no_reality_check(
    run: ReferenceRun,
) -> None:
    """With one candidate there is no search to correct for.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030"})

    with pytest.raises(InvariantViolationError, match="at least 2 configurations"):
        aligned_returns(series, universe, cash(len(run.rows)))


def test_a_constant_excess_series_is_refused(run: ReferenceRun) -> None:
    """Zero bootstrap dispersion makes the studentised statistic undefined.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018"})
    matrix = aligned_returns(series, universe, cash(len(run.rows)))
    flat = type(matrix)(
        names=matrix.names,
        excess=tuple(tuple(Decimal("0.001") for _ in row) for row in matrix.excess),
        benchmark=matrix.benchmark,
        observations=matrix.observations,
    )

    with pytest.raises(InvariantViolationError, match="zero bootstrap dispersion"):
        reality_check(flat, BOOTSTRAP, universe)


def test_both_tests_are_deterministic_across_calls(run: ReferenceRun) -> None:
    """No RNG anywhere: the bootstrap enumerates.

    Args:
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018", "c": "0.0024"})
    matrix = aligned_returns(series, universe, cash(len(run.rows)))

    assert (
        superior_predictive_ability(matrix, BOOTSTRAP, universe).p_value
        == superior_predictive_ability(matrix, BOOTSTRAP, universe).p_value
    )


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(resamples=st.integers(min_value=20, max_value=120))
def test_the_p_value_is_always_a_fraction_of_the_resamples(
    resamples: int, run: ReferenceRun
) -> None:
    """Over arbitrary resample counts.

    Args:
        resamples: How many resamples to draw.
        run: The event-driven run.
    """
    universe, series = study(run, {"a": "0.0030", "b": "0.0018", "c": "0.0024"})
    matrix = aligned_returns(series, universe, cash(len(run.rows)))
    bootstrap = BlockBootstrap(block=BLOCK, resamples=resamples)

    result = superior_predictive_ability(matrix, bootstrap, universe)

    assert result.resamples == resamples
    assert (result.p_value * Decimal(resamples)) == (
        result.p_value * Decimal(resamples)
    ).to_integral_value()


def test_a_benchmark_with_no_returns_is_refused() -> None:
    """There is nothing to compute an excess against."""
    with pytest.raises(InvariantViolationError, match="at least one period"):
        Benchmark(name="cash", returns=())


def test_series_of_different_lengths_are_refused(run: ReferenceRun) -> None:
    """The bootstrap resamples one shared time axis.

    Args:
        run: The event-driven run.
    """
    _, series = study(run, {"a": "0.0030", "b": "0.0018"})
    short = series["b"]
    series["b"] = NetReturnSeries(
        values=short.values[:-1],
        cost_drag=short.cost_drag,
        events_delivered=short.events_delivered,
    )
    ledger = TrialLedger()
    for name in sorted(series):
        ledger.evaluate(name, series[name])

    with pytest.raises(InvariantViolationError, match="differ in length"):
        aligned_returns(series, ledger.seal(), cash(len(run.rows)))
