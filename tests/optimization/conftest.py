"""Shared fixtures for the statistical-gate suite.

Every return series here is **deterministic** — a fixed recurrence, never an RNG
and never a seed. `skill.md` §17 requires a run twice to be bit-identical, and a
test whose evidence depends on a seed is a test whose evidence moves when the
seed does.

The acceptance thresholds in :func:`thresholds` are **test fixtures, not
recommendations**. `governance.md` §9 makes promotion non-delegable, so the real
values are the Founder's; these exist so the gate can be exercised, and
``docs/statistical_gates.md`` records that no value is set anywhere in the tree.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.backtesting.golden import ReferenceRun, load_events, run_reference
from qrp.core.money import Currency, Money
from qrp.ml.validation import Embargo, LabelHorizon, PathDistribution
from qrp.optimization import (
    AcceptanceThresholds,
    NetReturnSeries,
    TrialLedger,
    TrialUniverse,
    net_of_cost,
)

#: The committed event stream P8.1d pinned the golden master over.
FIXTURE: Final = Path("tests/backtesting/fixtures/reference_stream.json")

#: A capital base large enough that the fixture's costs are a realistic drag
#: rather than the whole return. Chosen for legibility, not calibrated.
CAPITAL: Final = Money.of(Decimal("1000000"), Currency.USD)

#: The label horizon and embargo every CPCV distribution in this suite carries.
HORIZON: Final = LabelHorizon(bars=3)
EMBARGO: Final = Embargo(Decimal("0.02"))


def wave(
    periods: int, level: Decimal, amplitude: Decimal, phase: int
) -> tuple[Decimal, ...]:
    """Return a deterministic return series with a mean and a dispersion.

    A repeating pattern of five offsets, so the mean and the variance are
    properties of the construction rather than of a seed. The phase shifts which
    offset a series starts on, which is how two configurations get genuinely
    different samples without either becoming random.

    Args:
        periods: How many observations.
        level: The mean return.
        amplitude: The scale of the deviations.
        phase: Where in the pattern to start.

    Returns:
        The series.
    """
    offsets = (Decimal(2), Decimal(-1), Decimal(3), Decimal(-4), Decimal(0))
    return tuple(
        level + amplitude * offsets[(index + phase) % len(offsets)]
        for index in range(periods)
    )


@pytest.fixture(scope="session")
def run() -> ReferenceRun:
    """Return the event-driven reference run every series is netted against.

    Returns:
        The run, replayed once for the whole session: it is deterministic, so a
        second replay would produce an identical object at real cost.
    """
    return run_reference(load_events(FIXTURE))


@pytest.fixture
def series(run: ReferenceRun) -> NetReturnSeries:
    """Return one candidate's net-of-cost returns.

    Args:
        run: The event-driven run.

    Returns:
        The net series.
    """
    return net_of_cost(
        wave(len(run.rows), Decimal("0.0040"), Decimal("0.0009"), 0), run, CAPITAL
    )


@pytest.fixture
def ledger(run: ReferenceRun) -> TrialLedger:
    """Return a ledger with three genuinely different configurations recorded.

    Args:
        run: The event-driven run.

    Returns:
        The ledger.
    """
    book = TrialLedger()
    for index, level in enumerate(("0.0040", "0.0022", "0.0031")):
        book.evaluate(
            f"config-{index}",
            net_of_cost(
                wave(len(run.rows), Decimal(level), Decimal("0.0009"), index),
                run,
                CAPITAL,
            ),
        )
    return book


@pytest.fixture
def universe(ledger: TrialLedger) -> TrialUniverse:
    """Return the sealed universe over that ledger.

    Args:
        ledger: The ledger.

    Returns:
        The universe.
    """
    return ledger.seal()


@pytest.fixture
def distributions() -> dict[str, PathDistribution]:
    """Return one six-path CPCV distribution per recorded configuration.

    ``config-0`` is uniformly the strongest, so the selection procedure picks it
    both in and out of sample and PBO is low. Tests that need a high PBO build
    their own.

    Returns:
        The distributions, keyed by configuration name.
    """
    shapes = {
        "config-0": ("1.4", "1.1", "1.6", "1.2", "1.5", "1.3"),
        "config-1": ("0.2", "0.4", "0.1", "0.3", "0.2", "0.5"),
        "config-2": ("0.7", "0.6", "0.9", "0.8", "0.6", "0.7"),
    }
    return {
        name: PathDistribution(
            scores=tuple(Decimal(value) for value in scores),
            horizon=HORIZON,
            embargo=EMBARGO,
        )
        for name, scores in shapes.items()
    }


@pytest.fixture
def thresholds() -> AcceptanceThresholds:
    """Return acceptance levels for exercising the gate.

    **Fixture values, not recommendations.** `governance.md` §9 reserves these to
    the Founder and no value is set anywhere outside this suite.

    Returns:
        The thresholds.
    """
    return AcceptanceThresholds(
        deflated_sharpe_minimum=Decimal("0.95"),
        deflated_sharpe_basis="test fixture only; the real level is the Founder's",
        backtest_overfitting_maximum=Decimal("0.20"),
        backtest_overfitting_basis="test fixture only; the real level is the Founder's",
    )
