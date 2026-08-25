"""Fixtures for the tearsheet suite.

The trial universe is a **real** one: P8.1d's committed event stream, netted
through P8.3a's provenance seam and sealed by :class:`TrialLedger`. A hand-built
count would have let the renderer be tested against a number nothing produced,
which is the failure `skill.md` §13's standards line exists to prevent.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.backtesting.golden import ReferenceRun, load_events, run_reference
from qrp.core.money import Currency, Money
from qrp.optimization import (
    GateOutcome,
    GoNoGo,
    MetricPanel,
    PanelMetric,
    TrialLedger,
    TrialUniverse,
    net_of_cost,
)

#: The committed event stream P8.1d pinned the golden master over.
FIXTURE: Final = Path("tests/backtesting/fixtures/reference_stream.json")

CAPITAL: Final = Money.of(Decimal("1000000"), Currency.USD)


def wave(
    periods: int, level: Decimal, amplitude: Decimal, phase: int
) -> tuple[Decimal, ...]:
    """Return a deterministic return series with a mean and a dispersion.

    Args:
        periods: How many observations.
        level: The mean return.
        amplitude: The scale of the deviations.
        phase: Where in the repeating pattern to start.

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
    """Return the event-driven reference run.

    Returns:
        The run, replayed once for the session.
    """
    return run_reference(load_events(FIXTURE))


@pytest.fixture
def universe(run: ReferenceRun) -> TrialUniverse:
    """Return a sealed universe of three genuinely different configurations.

    Args:
        run: The event-driven run.

    Returns:
        The universe. Its ``count`` is three, and it is three because three
        trials are in it.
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
    return book.seal()


@pytest.fixture
def panel() -> MetricPanel:
    """Return a small `skill.md` §13 panel.

    Returns:
        Two figures, each with a blind spot — including one whose blind spot
        contains a pipe, so the Markdown escaping is exercised by the ordinary
        path rather than only by a test written for it.
    """
    return MetricPanel(
        metrics=(
            PanelMetric(
                name="max-drawdown (worst path)",
                value=Decimal("0.184"),
                blind_spot=(
                    "depth only, and driven by a single worst event | read it "
                    "beside the Ulcer Index."
                ),
            ),
            PanelMetric(
                name="risk-of-ruin",
                value=Decimal("0.002"),
                blind_spot=(
                    "resolution is 1/500; a reported zero means 'below that', "
                    "never 'impossible'."
                ),
            ),
        ),
        path_count=500,
    )


@pytest.fixture
def verdict(universe: TrialUniverse) -> GoNoGo:
    """Return a go/no-go that refuses on one gate.

    A refusal rather than a pass, because the refusal is the branch an operator
    reads under pressure and the one a renderer is likeliest to get wrong.

    Args:
        universe: The trials the study ran.

    Returns:
        The verdict.
    """
    return GoNoGo(
        t_statistic=GateOutcome(
            name="t-statistic",
            passed=True,
            observed=Decimal("3.4"),
            threshold=Decimal("3.0"),
            basis="Harvey, Liu & Zhu (2016). Not ours to choose.",
        ),
        deflated_sharpe=GateOutcome(
            name="deflated-sharpe",
            passed=False,
            observed=Decimal("0.81"),
            threshold=Decimal("0.95"),
            basis="test fixture only; the real level is the Founder's",
        ),
        backtest_overfitting=GateOutcome(
            name="backtest-overfitting",
            passed=True,
            observed=Decimal("0.12"),
            threshold=Decimal("0.20"),
            basis="test fixture only; the real level is the Founder's",
        ),
        universe=universe,
    )
