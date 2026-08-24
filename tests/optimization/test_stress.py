"""Stress: crisis definitions, the fixture boundary, and the correlation shock."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import BlockBootstrap, BlockLength
from qrp.optimization import (
    HISTORICAL_CRISES,
    Leverage,
    Provenance,
    RuinThreshold,
    ScenarioReturns,
    ShockIntensity,
    StressTolerance,
    StressVerdict,
    assess,
    correlation_shock,
    load_scenarios,
    require_historical,
    scenario_tail,
    simulate,
)
from qrp.optimization.montecarlo import SimulatedPaths
from qrp.optimization.returns import NetReturnSeries
from qrp.risk.evt import TailFraction
from qrp.risk.measures import ConfidenceLevel

FIXTURE: Final = Path("tests/optimization/fixtures/stress_scenarios.json")
BLOCK: Final = BlockLength(
    bars=4, threshold=Decimal("0.2"), measured_autocorrelation=Decimal("0.5")
)
BOOTSTRAP: Final = BlockBootstrap(block=BLOCK, resamples=200)
LEVEL: Final = ConfidenceLevel(value=Decimal("0.95"))
TAIL: Final = TailFraction(value=Decimal("0.25"))
THRESHOLD: Final = RuinThreshold(fraction=Decimal("0.5"))
UNIT: Final = Leverage(value=Decimal(1))
STAMP: Final = datetime(2026, 8, 19, tzinfo=UTC)

#: A tolerance for exercising the verdict. **A test fixture, not a
#: recommendation**: `governance.md` §9 reserves both levels to the Founder and
#: no value is set anywhere outside this suite.
TOLERANCE: Final = StressTolerance(
    max_conditional_loss=Decimal("0.08"),
    conditional_loss_basis="test fixture only; the real level is the Founder's",
    max_ruin_probability=Decimal("0.05"),
    ruin_basis="test fixture only; the real level is the Founder's",
)


def paths_for(sample: ScenarioReturns) -> SimulatedPaths:
    """Simulate over a scenario's returns.

    Args:
        sample: The scenario.

    Returns:
        The simulated paths.
    """
    return simulate(
        NetReturnSeries(
            values=sample.returns,
            cost_drag=Decimal(0),
            events_delivered=len(sample.returns),
        ),
        BOOTSTRAP,
    )


def test_the_four_crises_skill_md_names_are_defined() -> None:
    """`skill.md` §10 names 1987, 1998, 2008 and 2020 by year."""
    names = [window.name for window in HISTORICAL_CRISES]

    assert len(HISTORICAL_CRISES) == 4
    assert any("1987" in name for name in names)
    assert any("1998" in name for name in names)
    assert any("2008" in name for name in names)
    assert any("2020" in name for name in names)
    for window in HISTORICAL_CRISES:
        assert window.start < window.end
        assert len(window.description) > 80


def test_the_committed_fixture_declares_itself_a_fixture() -> None:
    """**The data gap.** Nothing in this repository is historical market data."""
    scenarios = load_scenarios(FIXTURE)

    assert len(scenarios) == 4
    assert all(item.provenance is Provenance.FIXTURE for item in scenarios)
    assert all("SYNTHETIC FIXTURE" in item.source for item in scenarios)


def test_every_fixture_scenario_names_a_defined_crisis_window() -> None:
    """So the mechanism is exercised against the definitions, not beside them."""
    defined = {window.name for window in HISTORICAL_CRISES}

    assert {item.scenario for item in load_scenarios(FIXTURE)} == defined


def test_a_fixture_cannot_be_reported_as_a_historical_replay() -> None:
    """The seam. A synthesised series labelled 1987 is worse than no replay."""
    fixture = load_scenarios(FIXTURE)[0]

    with pytest.raises(InvariantViolationError, match="cannot be reported as a"):
        require_historical(fixture)


def test_the_refusal_names_the_scenario_and_its_source() -> None:
    """A refusal a reader can act on rather than argue with."""
    fixture = load_scenarios(FIXTURE)[0]

    with pytest.raises(InvariantViolationError) as raised:
        require_historical(fixture)

    assert "black-monday-1987" in str(raised.value)
    assert "SYNTHETIC FIXTURE" in str(raised.value)


def test_a_historical_sample_passes_the_seam() -> None:
    """The positive control, without which the refusal proves nothing.

    The sample below is labelled ``HISTORICAL`` **to test the label**, not to
    assert anything about a market. Its source says so.
    """
    labelled = ScenarioReturns(
        scenario="label-mechanism-check",
        returns=(Decimal("-0.01"), Decimal("0.02")),
        provenance=Provenance.HISTORICAL,
        source="exercises require_historical's accepting branch; not market data",
        available_ts=STAMP,
    )

    assert require_historical(labelled) is labelled


def test_a_scenario_without_a_source_is_refused() -> None:
    """A stress result whose input nobody can locate cannot be reproduced."""
    with pytest.raises(InvariantViolationError, match="no recorded source"):
        ScenarioReturns(
            scenario="anonymous",
            returns=(Decimal("-0.01"),),
            provenance=Provenance.FIXTURE,
            source="  ",
            available_ts=STAMP,
        )


def test_an_unknown_provenance_fails_to_parse(tmp_path: Path) -> None:
    """An unrecognised marker cannot be resolved to 'probably real'.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "bad.json"
    path.write_text(
        '{"scenarios": [{"scenario": "x", "returns": ["-0.01"], '
        '"provenance": "probably-real", "source": "s", '
        '"available_ts": "2026-08-19T00:00:00+00:00"}]}',
        encoding="utf-8",
    )

    with pytest.raises(InvariantViolationError, match="is not one of"):
        load_scenarios(path)


def correlation(x: tuple[Decimal, ...], y: tuple[Decimal, ...]) -> Decimal:
    """Return the Pearson correlation of two series.

    Args:
        x: The first series.
        y: The second.

    Returns:
        The correlation.
    """
    size = Decimal(len(x))
    mx = sum(x, Decimal(0)) / size
    my = sum(y, Decimal(0)) / size
    covariance = sum(
        ((a - mx) * (b - my) for a, b in zip(x, y, strict=True)), Decimal(0)
    )
    vx = sum(((a - mx) ** 2 for a in x), Decimal(0))
    vy = sum(((b - my) ** 2 for b in y), Decimal(0))
    return covariance / (vx * vy).sqrt()


def dispersion(values: tuple[Decimal, ...]) -> Decimal:
    """Return a series' population standard deviation.

    Args:
        values: The series.

    Returns:
        The standard deviation.
    """
    size = Decimal(len(values))
    mean = sum(values, Decimal(0)) / size
    return (sum(((value - mean) ** 2 for value in values), Decimal(0)) / size).sqrt()


def diversified() -> dict[str, tuple[Decimal, ...]]:
    """Return a genuinely diversified book: three phases of one pattern.

    Returns:
        The book.
    """
    shape = (
        Decimal("0.02"),
        Decimal("-0.05"),
        Decimal("0.01"),
        Decimal("-0.03"),
        Decimal("0.04"),
        Decimal("-0.06"),
        Decimal("0.015"),
        Decimal("-0.02"),
    )
    return {
        f"name-{phase}": tuple(
            shape[(index + phase * 3) % len(shape)] * (Decimal(1) + Decimal(phase) / 4)
            for index in range(24)
        )
        for phase in range(3)
    }


def test_the_correlation_shock_drives_every_pair_toward_one() -> None:
    """`skill.md` §4: correlations rise toward 1 exactly when you need them not to."""
    book = diversified()

    before = correlation(book["name-0"], book["name-1"])
    after = correlation(
        *(
            correlation_shock(book, ShockIntensity(value=Decimal(1)))[name]
            for name in ("name-0", "name-1")
        )
    )

    assert abs(before) < Decimal("0.9"), "the book was not diversified to begin with"
    assert abs(after - Decimal(1)) < Decimal("1e-20")


def test_the_shock_preserves_each_name_s_volatility() -> None:
    """**The whole shock.** Blending alone would make every name look safer.

    The cross-sectional mean is less volatile than its constituents precisely
    because they were diversified, so a shock that only blended would report a
    book as calmer as its correlations rose — the opposite of §4.
    """
    book = diversified()

    for intensity in ("0.25", "0.5", "0.75", "1"):
        shocked = correlation_shock(book, ShockIntensity(value=Decimal(intensity)))
        for name, original in book.items():
            assert abs(dispersion(shocked[name]) - dispersion(original)) < Decimal(
                "1e-20"
            )


def test_the_shock_raises_the_risk_of_an_equally_weighted_book() -> None:
    """The consequence that matters: diversification stops working.

    Without the volatility rescaling this assertion fails in the **opposite**
    direction, which is how the defect was found.
    """
    book = diversified()
    periods = len(next(iter(book.values())))

    spreads = []
    for intensity in ("0", "0.25", "0.5", "0.75", "1"):
        shocked = correlation_shock(book, ShockIntensity(value=Decimal(intensity)))
        portfolio = tuple(
            sum((shocked[name][index] for name in shocked), Decimal(0))
            / Decimal(len(shocked))
            for index in range(periods)
        )
        spreads.append(dispersion(portfolio))

    assert spreads == sorted(spreads)
    assert spreads[-1] > spreads[0]


def test_a_blend_that_flattens_a_volatile_name_is_refused() -> None:
    """Its original volatility cannot be restored, so the risk would change."""
    book = {
        "a": (Decimal("0.1"), Decimal("-0.1")),
        "b": (Decimal("-0.1"), Decimal("0.1")),
    }

    with pytest.raises(InvariantViolationError, match="cannot be restored"):
        correlation_shock(book, ShockIntensity(value=Decimal(1)))


def test_a_zero_intensity_shock_changes_nothing() -> None:
    """The other end of the interval, so the parameter is doing the work."""
    book = {
        "a": (Decimal("0.02"), Decimal("-0.01")),
        "b": (Decimal("-0.03"), Decimal("0.04")),
    }

    assert correlation_shock(book, ShockIntensity(value=Decimal(0))) == book


def test_an_empty_book_cannot_be_shocked() -> None:
    """A green light over an empty room."""
    with pytest.raises(InvariantViolationError, match="needs a book to shock"):
        correlation_shock({}, ShockIntensity(value=Decimal(1)))


def test_a_ragged_book_is_refused() -> None:
    """A cross-sectional mean over ragged series averages different periods."""
    book = {"a": (Decimal("0.01"), Decimal("0.02")), "b": (Decimal("0.01"),)}

    with pytest.raises(InvariantViolationError, match="differ in length"):
        correlation_shock(book, ShockIntensity(value=Decimal(1)))


def test_an_intensity_outside_the_unit_interval_is_refused() -> None:
    """The severity of a stress test is the whole content of the test."""
    with pytest.raises(InvariantViolationError, match=r"\[0, 1\]"):
        ShockIntensity(value=Decimal("1.5"))


def test_the_evt_tail_is_the_risk_package_s_estimator() -> None:
    """`skill.md` §10: never the estimated covariance. And never a second fit."""
    sample = load_scenarios(FIXTURE)[3]

    tail = scenario_tail(sample, TAIL)

    assert tail.scale > 0
    assert tail.excess_count >= 2
    assert Decimal(0) < tail.exceedance_rate <= Decimal(1)


def test_a_scenario_too_short_for_evt_is_refused_not_fitted() -> None:
    """The refusal comes from `qrp.risk.evt` unchanged; nothing works around it."""
    short = ScenarioReturns(
        scenario="too-short",
        returns=(Decimal("-0.01"), Decimal("-0.02")),
        provenance=Provenance.FIXTURE,
        source="exercises the EVT estimator's own refusal",
        available_ts=STAMP,
    )

    with pytest.raises(InvariantViolationError, match="at least two are needed"):
        scenario_tail(short, TailFraction(value=Decimal("0.25")))


def test_a_scenario_produces_a_verdict_rather_than_an_exception() -> None:
    """A stress test that throws under stress tells an operator nothing."""
    sample = load_scenarios(FIXTURE)[0]

    outcome = assess(
        sample,
        paths_for(sample),
        scenario_tail(sample, TAIL),
        TOLERANCE,
        LEVEL,
        THRESHOLD,
        UNIT,
    )

    assert outcome.scenario == sample.scenario
    assert outcome.provenance is Provenance.FIXTURE
    assert isinstance(outcome.withstood, bool)
    assert outcome.ruin_resolution == Decimal(1) / Decimal(200)


def test_a_book_destroyed_by_the_scenario_reports_rather_than_raises() -> None:
    """The case the requirement is really about."""
    ruinous = ScenarioReturns(
        scenario="ruinous",
        returns=(
            *(Decimal("-0.30") for _ in range(12)),
            Decimal("0.05"),
            Decimal("-0.4"),
            Decimal("0.02"),
            Decimal("-0.25"),
        ),
        provenance=Provenance.FIXTURE,
        source="a book that does not survive; exercises the failing verdict",
        available_ts=STAMP,
    )

    outcome = assess(
        ruinous,
        paths_for(ruinous),
        scenario_tail(ruinous, TAIL),
        TOLERANCE,
        LEVEL,
        THRESHOLD,
        UNIT,
    )

    assert not outcome.withstood
    assert outcome.ruin_probability > Decimal(0)


def test_the_verdict_is_all_scenarios_or_none() -> None:
    """The same shape as the go/no-go verdict, and with no override either."""
    scenarios = load_scenarios(FIXTURE)
    outcomes = tuple(
        assess(
            sample,
            paths_for(sample),
            scenario_tail(sample, TAIL),
            TOLERANCE,
            LEVEL,
            THRESHOLD,
            UNIT,
        )
        for sample in scenarios
    )

    verdict = StressVerdict(outcomes=outcomes, tolerance=TOLERANCE)

    assert verdict.withstands == all(outcome.withstood for outcome in outcomes)
    assert len(verdict.breaches) == sum(
        1 for outcome in outcomes if not outcome.withstood
    )
    assert verdict.fixture_backed == tuple(sample.scenario for sample in scenarios)


def test_the_verdict_has_no_override_of_any_kind() -> None:
    """No ``force``, no ``waive``, no settable ``withstands``."""
    assert isinstance(StressVerdict.withstands, property)
    assert StressVerdict.withstands.fset is None
    for name in ("force", "waive", "override", "approve", "bypass"):
        assert not hasattr(StressVerdict, name)


def test_a_verdict_over_no_scenarios_is_refused() -> None:
    """It reports that the book withstood everything, having tested nothing."""
    with pytest.raises(InvariantViolationError, match="at least one scenario"):
        StressVerdict(outcomes=(), tolerance=TOLERANCE)


def test_a_tolerance_without_a_written_basis_is_refused() -> None:
    """`governance.md` §9: production safety is the Founder's, with reasons."""
    with pytest.raises(InvariantViolationError, match="is blank"):
        StressTolerance(
            max_conditional_loss=Decimal("0.08"),
            conditional_loss_basis="   ",
            max_ruin_probability=Decimal("0.05"),
            ruin_basis="anything",
        )


def test_a_ruin_tolerance_of_one_is_refused() -> None:
    """It would accept a book certain to be destroyed."""
    with pytest.raises(InvariantViolationError, match=r"\[0, 1\)"):
        StressTolerance(
            max_conditional_loss=Decimal("0.08"),
            conditional_loss_basis="anything",
            max_ruin_probability=Decimal(1),
            ruin_basis="anything",
        )


def test_a_non_positive_shortfall_tolerance_is_refused() -> None:
    """It would require the book to profit in every crisis."""
    with pytest.raises(InvariantViolationError, match="strictly positive loss"):
        StressTolerance(
            max_conditional_loss=Decimal(0),
            conditional_loss_basis="anything",
            max_ruin_probability=Decimal("0.05"),
            ruin_basis="anything",
        )


def test_a_scenario_without_a_name_is_refused() -> None:
    """A stress outcome nobody can attribute to a scenario is not a result."""
    with pytest.raises(InvariantViolationError, match="needs a name"):
        ScenarioReturns(
            scenario="   ",
            returns=(Decimal("-0.01"),),
            provenance=Provenance.FIXTURE,
            source="anything",
            available_ts=STAMP,
        )


def test_a_scenario_with_no_returns_is_refused() -> None:
    """There is nothing to stress."""
    with pytest.raises(InvariantViolationError, match="no returns to stress"):
        ScenarioReturns(
            scenario="empty",
            returns=(),
            provenance=Provenance.FIXTURE,
            source="anything",
            available_ts=STAMP,
        )


def test_an_empty_scenario_file_is_refused(tmp_path: Path) -> None:
    """A verdict over nothing reports that the book withstood everything.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "empty.json"
    path.write_text('{"scenarios": []}', encoding="utf-8")

    with pytest.raises(InvariantViolationError, match="declares no scenarios"):
        load_scenarios(path)


def test_a_name_with_no_volatility_of_its_own_is_blended_unscaled() -> None:
    """There is nothing to preserve, so the rescaling step does not apply.

    A cash line, or an instrument that did not trade in the window, has zero
    dispersion. Rescaling it to its original volatility would mean multiplying by
    zero over zero; passing the blend through is the honest answer, and it is the
    only case where the shocked series does not keep its input dispersion.
    """
    book = {
        "cash": (Decimal(0),) * 8,
        "equity": tuple(
            (Decimal("0.03"), Decimal("-0.02"), Decimal("0.01"), Decimal("-0.04"))[
                index % 4
            ]
            for index in range(8)
        ),
    }

    shocked = correlation_shock(book, ShockIntensity(value=Decimal("0.5")))

    assert dispersion(book["cash"]) == Decimal(0)
    assert dispersion(shocked["cash"]) > Decimal(0), (
        "the constant name took on the common factor's movement, which is what "
        "a correlation shock does to a line that was previously uncorrelated "
        "with everything"
    )
    assert abs(dispersion(shocked["equity"]) - dispersion(book["equity"])) < Decimal(
        "1e-20"
    )
