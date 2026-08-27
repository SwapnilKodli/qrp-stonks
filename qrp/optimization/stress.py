"""Stress testing: historical crisis replay and constructed shocks.

`skill.md` §10: *"replay historical crises (1987, 1998, 2008, 2020) and construct
scenario shocks; **do not rely on the estimated covariance in the tail**."* The
second clause is why the tail here is a **Generalised Pareto fit from
:mod:`qrp.risk.evt`** — reused, not re-implemented — rather than anything derived
from a covariance matrix.

`skill.md` §4 supplies the shock that matters most: *"correlations rise toward 1
in crises — the diversification you counted on disappears exactly when you need
it."* :func:`correlation_shock` blends every series toward the cross-sectional
mean, so at full intensity the book holds one position in many names. **The system
must still return a verdict at that point, not raise**: a stress test that throws
under stress has told the operator nothing they can act on.

The data gap, stated up front
------------------------------

**This repository holds no market data for 1987, 1998, 2008 or 2020**, and under
ADR-0030's zero-expenditure constraint it is not going to acquire any soon. The
crisis windows below are therefore **scenario definitions** — the dates, what
happened, and what a replay would need — and the mechanism is exercised against
committed fixtures.

**A fixture is never presented as history.** :class:`ScenarioReturns` carries a
required :class:`Provenance`, and :func:`require_historical` refuses anything
marked ``FIXTURE`` with the same shape of message
:func:`~qrp.backtesting.golden.require_event_driven` uses for the vectorized
screen. Synthesising a plausible-looking series and labelling it 1987 would be
worse than having no replay at all: it would produce a number that looks like
evidence and is not, which is the failure this whole platform is arranged to
prevent.

The verdict is a verdict
-------------------------

:class:`StressVerdict` is all-or-nothing over its scenarios, with no override and
no partial-pass state, the same shape as
:class:`~qrp.optimization.gates.GoNoGo`. :class:`StressTolerance`'s two levels are
the **Founder's** under `governance.md` §9, have no defaults, and each requires a
written basis.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.optimization.montecarlo import (
    Leverage,
    RuinThreshold,
    SimulatedPaths,
    ruin_distribution,
)
from qrp.risk.evt import GeneralisedParetoTail, TailFraction, fit_generalised_pareto
from qrp.risk.measures import ConditionalValueAtRisk, ConfidenceLevel, LossSample


class Provenance(StrEnum):
    """Where a scenario's returns came from.

    Two values, because there are two and a reader must be able to tell them
    apart at a glance in a report.
    """

    #: Real market data for the window named. Nothing in this repository
    #: currently produces one.
    HISTORICAL = "historical"

    #: A committed fixture, constructed to exercise the mechanism. **Not
    #: history**, and refused by :func:`require_historical`.
    FIXTURE = "fixture"


@dataclass(frozen=True, slots=True)
class CrisisWindow:
    """A historical crisis, as a **scenario definition**.

    The dates and the description are what a replay needs in order to request the
    right data. The data itself is not here.

    Attributes:
        name: A stable identifier.
        start: First day of the window.
        end: Last day of the window.
        description: What happened, and what makes it a stress case.
    """

    name: str
    start: date
    end: date
    description: str


#: `skill.md` §10's four named crises, as definitions. **No returns are attached
#: and none can be**: see this module's docstring on the data gap.
HISTORICAL_CRISES: Final = (
    CrisisWindow(
        name="black-monday-1987",
        start=date(1987, 10, 14),
        end=date(1987, 10, 26),
        description=(
            "The S&P 500 fell about 20% in a single session on 19 October 1987, "
            "the largest one-day percentage decline on record. A stress case for "
            "gap risk and for any model whose liquidity assumption survives only "
            "in an orderly market."
        ),
    ),
    CrisisWindow(
        name="ltcm-russia-1998",
        start=date(1998, 8, 17),
        end=date(1998, 10, 15),
        description=(
            "Russia's default and the collapse of Long-Term Capital Management. "
            "The canonical case for skill.md 4's warning that correlations rise "
            "toward one: convergence trades that were diversified on paper moved "
            "together, and leverage turned a wide drawdown into insolvency."
        ),
    ),
    CrisisWindow(
        name="global-financial-crisis-2008",
        start=date(2008, 9, 8),
        end=date(2008, 12, 31),
        description=(
            "Lehman's failure and the funding freeze that followed. A stress case "
            "for financing cost, for borrow availability on the short side, and "
            "for the assumption that a position can be exited at all."
        ),
    ),
    CrisisWindow(
        name="covid-crash-2020",
        start=date(2020, 2, 19),
        end=date(2020, 3, 23),
        description=(
            "A roughly 34% peak-to-trough decline in about five weeks, with "
            "record volatility and repeated circuit-breaker halts. The most "
            "recent case where an intraday-liquidity assumption failed outright."
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class ScenarioReturns:
    """A scenario's per-period returns, with where they came from attached.

    Attributes:
        scenario: Which scenario, matching a :class:`CrisisWindow` name for a
            replay or naming the constructed shock otherwise.
        returns: Per-period **net-of-cost** returns under the scenario.
        provenance: Real data, or a fixture. Required.
        source: What produced them — a dataset identifier for
            :attr:`Provenance.HISTORICAL`, or what the fixture is for. Required
            and non-blank.
        available_ts: When the platform could first have known this sample. No
            clock is read anywhere in this module; the caller supplies it, as
            :class:`~qrp.risk.measures.LossSample` requires.

    Raises:
        InvariantViolationError: If the scenario name or source is blank, if
            there are no returns, or if the timestamp is not UTC.
    """

    scenario: str
    returns: tuple[Decimal, ...]
    provenance: Provenance
    source: str
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the scenario sample.

        Raises:
            InvariantViolationError: If unnamed, unsourced, empty, or not UTC.
        """
        if not self.scenario.strip():
            raise InvariantViolationError("a scenario needs a name.")
        if not self.source.strip():
            raise InvariantViolationError(
                f"the scenario {self.scenario!r} has no recorded source. A "
                f"stress result whose input nobody can locate cannot be "
                f"reproduced, and a fixture with no stated purpose is "
                f"indistinguishable from data somebody could not find."
            )
        if not self.returns:
            raise InvariantViolationError(
                f"the scenario {self.scenario!r} has no returns to stress."
            )
        require_utc(self.available_ts, "available_ts")

    @property
    def losses(self) -> LossSample:
        """Return the scenario as a loss sample, sign-flipped.

        :class:`~qrp.risk.measures.LossSample`'s convention is **positive means
        loss**, stated there because it is the one thing that silently inverts a
        risk system.

        Returns:
            The losses.
        """
        return LossSample(
            losses=tuple(-value for value in self.returns),
            available_ts=self.available_ts,
        )


def load_scenarios(path: Path) -> tuple[ScenarioReturns, ...]:
    """Load a committed scenario file, mirroring P8.1d's event loader.

    The file states each scenario's provenance explicitly. **There is no default
    and no inference**: a file that omits it fails to parse rather than being read
    as history, which is the whole reason the field exists.

    Args:
        path: The scenario file.

    Returns:
        The scenarios, in the order the file lists them.

    Raises:
        InvariantViolationError: If the file declares no scenarios, or if a
            provenance value is not one this module knows.
    """
    payload = json.loads(path.read_text(encoding="utf-8"))
    scenarios: list[ScenarioReturns] = []
    for row in payload["scenarios"]:
        marker = row["provenance"]
        if marker not in {member.value for member in Provenance}:
            raise InvariantViolationError(
                f"{path} declares provenance {marker!r} for scenario "
                f"{row['scenario']!r}, which is not one of "
                f"{sorted(member.value for member in Provenance)}. An unknown "
                f"provenance cannot be resolved to 'probably real'."
            )
        scenarios.append(
            ScenarioReturns(
                scenario=row["scenario"],
                returns=tuple(Decimal(value) for value in row["returns"]),
                provenance=Provenance(marker),
                source=row["source"],
                available_ts=datetime.fromisoformat(row["available_ts"]),
            )
        )
    if not scenarios:
        raise InvariantViolationError(
            f"{path} declares no scenarios. A stress verdict over an empty file "
            f"reports that the book withstood everything it was tested against, "
            f"having tested it against nothing."
        )
    return tuple(scenarios)


def require_historical(sample: ScenarioReturns) -> ScenarioReturns:
    """Return the sample if it is real market data, else refuse.

    **The seam a real data feed must pass through**, and the reason a fixture can
    never be reported as a crisis replay. It is deliberately shaped like
    :func:`~qrp.backtesting.golden.require_event_driven`: the two guard the same
    class of error, where a cheaper stand-in acquires the authority of the
    expensive thing it stands in for.

    Args:
        sample: The scenario returns.

    Returns:
        The sample, unchanged.

    Raises:
        InvariantViolationError: If the provenance is not
            :attr:`Provenance.HISTORICAL`.
    """
    if sample.provenance is not Provenance.HISTORICAL:
        raise InvariantViolationError(
            f"the scenario {sample.scenario!r} is marked "
            f"{sample.provenance.value!r} and cannot be reported as a historical "
            f"replay. skill.md 10 asks for 1987, 1998, 2008 and 2020 to be "
            f"REPLAYED; this repository holds no market data for any of them, "
            f"and a synthesised series labelled with a crisis date produces a "
            f"number that looks like evidence and is not. Source: "
            f"{sample.source!r}."
        )
    return sample


@dataclass(frozen=True, slots=True)
class ShockIntensity:
    """How hard a constructed shock is applied, in ``[0, 1]``.

    Attributes:
        value: Zero leaves the series untouched; one drives the shock to its
            limit. **No default**: the severity of a stress test is the whole
            content of the test.

    Raises:
        InvariantViolationError: If outside ``[0, 1]``.
    """

    value: Decimal

    def __post_init__(self) -> None:
        """Refuse an intensity outside the unit interval.

        Raises:
            InvariantViolationError: If outside ``[0, 1]``.
        """
        if not (Decimal(0) <= self.value <= Decimal(1)):
            raise InvariantViolationError(
                f"a shock intensity must lie in [0, 1]; got {self.value}."
            )


def _dispersion(values: tuple[Decimal, ...]) -> tuple[Decimal, Decimal]:
    """Return a series' mean and its population standard deviation.

    Args:
        values: The series.

    Returns:
        ``(mean, standard deviation)``.
    """
    size = Decimal(len(values))
    mean = sum(values, Decimal(0)) / size
    variance = sum(((value - mean) ** 2 for value in values), Decimal(0)) / size
    return mean, variance.sqrt()


def correlation_shock(
    book: Mapping[str, tuple[Decimal, ...]], intensity: ShockIntensity
) -> dict[str, tuple[Decimal, ...]]:
    """Blend every series toward a common factor **at unchanged volatility**.

    `skill.md` §4: *"correlations rise toward 1 in crises — the diversification
    you counted on disappears exactly when you need it."* Each period's return
    becomes ``(1 - λ)·r + λ·mean(r across the book)``, and the result is then
    **rescaled to the series' original standard deviation**.

    !!! danger "The rescaling is the whole shock, not a refinement"
        Blending alone drives every name toward the cross-sectional mean, which
        is *less* volatile than its constituents precisely because they were
        diversified. A shock that stopped there would make each position look
        safer as correlations rose — the opposite of what §4 describes, and it
        would report a book as withstanding the exact scenario that destroys it.
        Rescaling to the original dispersion is what makes this a correlation
        shock rather than a volatility one: each name keeps its own risk and
        loses only its independence.

    At ``λ = 1`` every series is an affine function of the common factor, so
    every pairwise correlation is one, while each name's standard deviation is
    exactly what it started with.

    This is a **shock applied to a book**, not an estimate of a correlation
    matrix. `skill.md` §10 says not to rely on estimated covariance in the tail,
    and re-deriving one here to shock it would do exactly that.

    Args:
        book: One return series per instrument or configuration.
        intensity: How far toward the common factor to blend.

    Returns:
        The shocked book, same keys, same lengths, same per-name dispersion.

    Raises:
        InvariantViolationError: If the book is empty, if the series differ in
            length, or if a blend collapses a series that had dispersion to one
            that has none — in which case its original volatility cannot be
            restored and the shock would silently change the book's risk.
    """
    if not book:
        raise InvariantViolationError(
            "a correlation shock needs a book to shock. An empty book has no "
            "diversification to remove, and reporting it as withstanding the "
            "shock would be a green light over an empty room."
        )
    lengths = {len(values) for values in book.values()}
    if len(lengths) != 1:
        raise InvariantViolationError(
            f"the book's series differ in length: {sorted(lengths)}. A "
            f"cross-sectional mean over ragged series averages period five of "
            f"one name with period nine of another."
        )
    names = sorted(book)
    width = Decimal(len(names))
    periods = lengths.pop()
    common = tuple(
        sum((book[name][index] for name in names), Decimal(0)) / width
        for index in range(periods)
    )
    weight = intensity.value
    shocked: dict[str, tuple[Decimal, ...]] = {}
    for name in names:
        original = book[name]
        mean, spread = _dispersion(original)
        blended = tuple(
            (Decimal(1) - weight) * value + weight * factor
            for value, factor in zip(original, common, strict=True)
        )
        blended_mean, blended_spread = _dispersion(blended)
        if spread == 0:
            shocked[name] = blended
            continue
        if blended_spread == 0:
            raise InvariantViolationError(
                f"blending {name!r} toward the common factor at intensity "
                f"{weight} leaves it constant, so its original volatility "
                f"({spread}) cannot be restored. Returning the flat series would "
                f"report the name as riskless at exactly the moment the shock is "
                f"meant to make it dangerous."
            )
        scale = spread / blended_spread
        shocked[name] = tuple(
            mean + (value - blended_mean) * scale for value in blended
        )
    return shocked


@dataclass(frozen=True, slots=True)
class StressTolerance:
    """What the book is allowed to lose under stress — the Founder's to set.

    `governance.md` §9 makes production safety non-delegable. Both levels are
    required, neither has a default, and each carries a written basis that is
    refused when blank.

    Attributes:
        max_conditional_loss: The largest acceptable expected shortfall, as a
            positive loss fraction.
        conditional_loss_basis: Why that level.
        max_ruin_probability: The largest acceptable ruin probability, in
            ``[0, 1)``.
        ruin_basis: Why that level.

    Raises:
        InvariantViolationError: If a level is out of range or a basis is blank.
    """

    max_conditional_loss: Decimal
    conditional_loss_basis: str
    max_ruin_probability: Decimal
    ruin_basis: str

    def __post_init__(self) -> None:
        """Refuse an out-of-range or unjustified tolerance.

        Raises:
            InvariantViolationError: If a level is invalid or a basis is blank.
        """
        if self.max_conditional_loss <= 0:
            raise InvariantViolationError(
                f"the expected-shortfall tolerance must be a strictly positive "
                f"loss; got {self.max_conditional_loss}. At or below zero the "
                f"book is required to profit in every crisis, which no book does."
            )
        if not (Decimal(0) <= self.max_ruin_probability < Decimal(1)):
            raise InvariantViolationError(
                f"the ruin tolerance must lie in [0, 1); got "
                f"{self.max_ruin_probability}. At one every book passes, "
                f"including one certain to be destroyed. skill.md 10: survival "
                f"dominates growth."
            )
        for name, basis in (
            ("conditional_loss_basis", self.conditional_loss_basis),
            ("ruin_basis", self.ruin_basis),
        ):
            if not basis.strip():
                raise InvariantViolationError(
                    f"{name} is blank. governance.md 9 makes production safety "
                    f"non-delegable, so a stress tolerance is the Founder's "
                    f"decision and must arrive with the reasoning that produced "
                    f"it."
                )


@dataclass(frozen=True, slots=True)
class ScenarioOutcome:
    """One scenario's result, carrying its provenance so a report cannot lose it.

    Attributes:
        scenario: Which scenario.
        provenance: Real data or a fixture. **Travels with the number**, because
            a stress figure from a fixture and one from 2008 are different
            claims and look identical once separated from where they came from.
        conditional_loss: Empirical expected shortfall at the stated level.
        tail_expected_shortfall: The EVT fit's expected shortfall — the tail
            estimate that does not come from a covariance matrix.
        ruin_probability: From the simulated paths.
        ruin_resolution: The finest probability those paths can express.
        withstood: Whether both tolerances were met.
    """

    scenario: str
    provenance: Provenance
    conditional_loss: Decimal
    tail_expected_shortfall: Decimal
    ruin_probability: Decimal
    ruin_resolution: Decimal
    withstood: bool


def scenario_tail(
    sample: ScenarioReturns, fraction: TailFraction
) -> GeneralisedParetoTail:
    """Fit the scenario's loss tail by EVT, reusing the risk package's estimator.

    `skill.md` §10: *"do not rely on the estimated covariance in the tail"* and
    *"returns are fat-tailed; use EVT or empirical tails"*. This delegates to
    :func:`~qrp.risk.evt.fit_generalised_pareto` — **there is no second
    estimator here**, and the refusals it raises on a sample too short or too
    degenerate to fit are the honest outcome rather than something to work
    around.

    Args:
        sample: The scenario returns.
        fraction: The share of the sample treated as the tail.

    Returns:
        The fitted tail.
    """
    return fit_generalised_pareto(sample.losses, fraction)


def assess(
    sample: ScenarioReturns,
    paths: SimulatedPaths,
    tail: GeneralisedParetoTail,
    tolerance: StressTolerance,
    level: ConfidenceLevel,
    threshold: RuinThreshold,
    leverage: Leverage,
) -> ScenarioOutcome:
    """Assess one scenario against the tolerance and **return a verdict**.

    Nothing here raises on a bad outcome. A book that is destroyed by the
    scenario produces ``withstood=False`` with the figures that say why; an
    exception at that point would be a stress test that fails to report the
    stress.

    Args:
        sample: The scenario returns.
        paths: Simulated paths over those returns, for the ruin distribution.
        tail: The EVT fit, from :func:`scenario_tail`.
        tolerance: The Founder's levels.
        level: The confidence level for expected shortfall.
        threshold: What counts as ruin.
        leverage: The multiplier the paths are compounded at.

    Returns:
        The outcome.
    """
    shortfall = ConditionalValueAtRisk(level=level).evaluate(sample.losses)
    ruin = ruin_distribution(paths, threshold, leverage)
    return ScenarioOutcome(
        scenario=sample.scenario,
        provenance=sample.provenance,
        conditional_loss=shortfall,
        tail_expected_shortfall=tail.expected_shortfall(level),
        ruin_probability=ruin.probability,
        ruin_resolution=ruin.resolution,
        withstood=(
            shortfall <= tolerance.max_conditional_loss
            and ruin.probability <= tolerance.max_ruin_probability
        ),
    )


@dataclass(frozen=True, slots=True)
class StressVerdict:
    """Every scenario, or no advance — the same shape as the go/no-go verdict.

    :attr:`withstands` is a property over the outcomes. There is no ``force``, no
    ``waive`` and no partial-pass state, for the reason `skill.md` §14 gives:
    the system's rules are law, and a stress test with an override is a stress
    test that reports whatever the operator needed it to.

    Attributes:
        outcomes: One per scenario, in the order supplied.
        tolerance: The levels every outcome was measured against.

    Raises:
        InvariantViolationError: If no scenarios were assessed.
    """

    outcomes: tuple[ScenarioOutcome, ...]
    tolerance: StressTolerance

    def __post_init__(self) -> None:
        """Refuse a verdict over nothing.

        Raises:
            InvariantViolationError: If there are no outcomes.
        """
        if not self.outcomes:
            raise InvariantViolationError(
                "a stress verdict needs at least one scenario. A verdict over "
                "zero scenarios reports that the book withstood everything it "
                "was tested against, having tested it against nothing."
            )

    @property
    def withstands(self) -> bool:
        """Return whether every scenario was withstood.

        Returns:
            ``True`` only if all did.
        """
        return all(outcome.withstood for outcome in self.outcomes)

    @property
    def breaches(self) -> tuple[ScenarioOutcome, ...]:
        """Return the scenarios the book did not withstand.

        Returns:
            The failing outcomes, in order. Empty when the book withstands all.
        """
        return tuple(outcome for outcome in self.outcomes if not outcome.withstood)

    @property
    def fixture_backed(self) -> tuple[str, ...]:
        """Return the scenarios whose figures came from a fixture, not history.

        Reported so a reader cannot mistake the verdict for evidence about a
        real crisis. Under the data gap described in this module's docstring,
        this is currently **every** scenario.

        Returns:
            The scenario names, in order.
        """
        return tuple(
            outcome.scenario
            for outcome in self.outcomes
            if outcome.provenance is not Provenance.HISTORICAL
        )
