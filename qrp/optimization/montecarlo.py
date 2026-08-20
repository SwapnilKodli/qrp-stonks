"""Monte Carlo paths, and drawdown and ruin as **distributions**.

`skill.md` §10: *"simulate return paths (block bootstrap to preserve
autocorrelation) to build drawdown and risk-of-ruin distributions rather than
trusting a single historical path"*, and *"**Risk of Ruin**… is the master
constraint. Survival dominates growth — a blown-up account has zero future EV."*

So a single-path drawdown or ruin figure is **unconstructible** here.
:class:`DrawdownDistribution` and :class:`RuinDistribution` both refuse fewer than
:data:`MIN_SIMULATED_PATHS`, neither has a ``__float__`` or a ``.value``, and the
only things they expose are order statistics of a distribution that remains
available whole. The realised historical path is one draw from a heavy-tailed
distribution; reporting its drawdown as *the* drawdown is the shape of error
`skill.md` §18 calls *"a good live week is a sample of size one"*.

One bootstrap, reused
---------------------

The resampling is `roadmap.md` M8.2's :class:`~qrp.ml.validation.BlockBootstrap`.
No second implementation, no IID resampler, and **M8.2's stated bound carries
forward unchanged**: the resamples are a *deterministic enumeration* of the
resample space rather than a uniform random draw from it. Over a few hundred
paths that is immaterial for a median or a quantile in the body; for a claim
about the extreme tail of the resample distribution itself it is not, and this is
the wrong tool for that.

**There is no seed**, so what identifies a run is its content:
:attr:`SimulatedPaths.source_digest` together with the block length and the
resample count. Those three reproduce it exactly, on any machine, under any hash
seed.

The panel and its blind spots
------------------------------

`skill.md` §13: *"No single number is trustworthy; report a panel and understand
each metric's blind spot."* :class:`PanelMetric` therefore requires a
``blind_spot`` and refuses a blank one — a metric cannot enter the panel without
the caveat that belongs to it.

!!! Calmar is deliberately absent
    `skill.md` §13 defines Calmar over a ≈3-year window. A bootstrapped path has
    no calendar, so the window would have to be invented. **MAR is reported
    instead** — §13's own description is *"similar to Calmar, longer window"* —
    computed over the full track from a required
    :class:`PeriodsPerYear`, which the caller must state because this module has
    no way to know a bar's frequency. Both metrics carry §13's blind spot
    verbatim: driven by a single worst event, window-sensitive.

The underwater heuristic is a floor, not a threshold
-----------------------------------------------------

:func:`unsurprising_underwater_bars` implements ``1 / S²``. `skill.md`'s own
appendix flags it as *"a Brownian-approximation rule of thumb, not a theorem for
real (fat-tailed, autocorrelated) return streams"*, and notes that in leptokurtic
markets drawdown-duration estimators imply a **lower** effective Sharpe (Challet
2015). It is therefore named, documented and reported as a floor on what would be
*unsurprising* — never as a threshold a strategy has breached.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import BlockBootstrap, BlockLength
from qrp.optimization.returns import NetReturnSeries, SharpeDiagnostic

#: Separator for the source digest's preimage.
_FIELD_SEPARATOR: Final = "\x1f"

#: The fewest simulated paths a distribution may hold. **Two.** One path is the
#: point estimate the whole simulation exists to replace, and a type that could
#: hold one would be handed to a report expecting a number.
MIN_SIMULATED_PATHS: Final = 2

#: Equity is floored here. A book at zero is ruined; letting it go negative and
#: recover would model a strategy trading on capital it does not have.
_BANKRUPT: Final = Decimal(0)


@dataclass(frozen=True, slots=True)
class Leverage:
    """A gross leverage multiplier applied to every period's return.

    Attributes:
        value: The multiplier, at least zero. **No default**: `governance.md` §9
            makes sizing non-delegable and a leverage that arrived without anyone
            choosing it is a sizing decision nobody made.

    Raises:
        InvariantViolationError: If negative.
    """

    value: Decimal

    def __post_init__(self) -> None:
        """Refuse negative leverage.

        Raises:
            InvariantViolationError: If below zero.
        """
        if self.value < 0:
            raise InvariantViolationError(
                f"leverage cannot be negative; got {self.value}. A negative "
                f"multiplier is not deleveraging, it is running the strategy "
                f"backwards, and reporting its ruin probability as this "
                f"strategy's would be a different book's answer."
            )


@dataclass(frozen=True, slots=True)
class RuinThreshold:
    """The loss that is unrecoverable — where *ruin* is declared.

    Attributes:
        fraction: The fraction of initial capital whose loss ends the strategy,
            in ``(0, 1]``. **No default**, and not a round number chosen here:
            `skill.md` §10 makes ruin the master constraint and `governance.md`
            §9 makes that non-delegable.

    Raises:
        InvariantViolationError: If outside ``(0, 1]``.
    """

    fraction: Decimal

    def __post_init__(self) -> None:
        """Refuse a threshold outside the half-open unit interval.

        Raises:
            InvariantViolationError: If not in ``(0, 1]``.
        """
        if not (Decimal(0) < self.fraction <= Decimal(1)):
            raise InvariantViolationError(
                f"a ruin threshold must lie in (0, 1]; got {self.fraction}. At "
                f"zero every path is ruined before it starts; above one the "
                f"account would have to lose more than it had."
            )


@dataclass(frozen=True, slots=True)
class PeriodsPerYear:
    """How many observations make a year — required, because nothing knows it.

    A daily bar series and a five-minute bar series annualise by factors that
    differ by more than twenty. Defaulting to 252 would silently assume one of
    them.

    Attributes:
        value: Observations per year, strictly positive.

    Raises:
        InvariantViolationError: If not strictly positive.
    """

    value: Decimal

    def __post_init__(self) -> None:
        """Refuse a non-positive frequency.

        Raises:
            InvariantViolationError: If at or below zero.
        """
        if self.value <= 0:
            raise InvariantViolationError(
                f"periods per year must be strictly positive; got {self.value}."
            )


@dataclass(frozen=True, slots=True)
class SimulatedPaths:
    """Bootstrapped return paths — plural, and never one.

    Attributes:
        paths: One resampled return series per path.
        block: The block length the resampling preserved autocorrelation with.
        source_observations: Length of the series that was resampled.
        source_digest: A SHA-256 over the source series. **This is what
            identifies the run.** There is no seed to record, so a result is
            reproduced by the triple (digest, block length, path count).

    Raises:
        InvariantViolationError: If fewer than :data:`MIN_SIMULATED_PATHS`.
    """

    paths: tuple[tuple[Decimal, ...], ...]
    block: BlockLength
    source_observations: int
    source_digest: str

    def __post_init__(self) -> None:
        """Refuse a simulation that is not one.

        Raises:
            InvariantViolationError: If fewer than :data:`MIN_SIMULATED_PATHS`.
        """
        if len(self.paths) < MIN_SIMULATED_PATHS:
            raise InvariantViolationError(
                f"a Monte Carlo simulation needs at least "
                f"{MIN_SIMULATED_PATHS} paths; got {len(self.paths)}. skill.md "
                f"10 asks for drawdown and ruin DISTRIBUTIONS rather than trust "
                f"in a single historical path, and one simulated path is the "
                f"same object with a different provenance."
            )

    @property
    def path_count(self) -> int:
        """Return how many paths were simulated.

        Returns:
            The path count.
        """
        return len(self.paths)

    @property
    def resolution(self) -> Decimal:
        """Return the finest probability these paths can express.

        A ruin probability from 200 paths cannot distinguish 0.004 from 0.001,
        and reading it as though it could is how a survivable-looking number is
        manufactured.

        Returns:
            ``1 / path_count``.
        """
        return Decimal(1) / Decimal(self.path_count)


def source_digest(series: NetReturnSeries) -> str:
    """Return the content digest that identifies a simulation's input.

    Args:
        series: The series being resampled.

    Returns:
        A hexadecimal SHA-256 digest, derived from content and nothing else --
        not the built-in ``hash``, whose string seed is randomised per process.
    """
    preimage = _FIELD_SEPARATOR.join(str(value) for value in series.values)
    return hashlib.sha256(preimage.encode("utf-8")).hexdigest()


def simulate(series: NetReturnSeries, bootstrap: BlockBootstrap) -> SimulatedPaths:
    """Resample a return series into many paths, preserving autocorrelation.

    Args:
        series: The net-of-cost returns to resample.
        bootstrap: M8.2's block bootstrap. **Reused, never re-implemented**, and
            with its deterministic-enumeration bound carried forward.

    Returns:
        The simulated paths.
    """
    draws = bootstrap.indices(series.observations)
    return SimulatedPaths(
        paths=tuple(
            tuple(series.values[position] for position in draw) for draw in draws
        ),
        block=bootstrap.block,
        source_observations=series.observations,
        source_digest=source_digest(series),
    )


def equity_curve(path: tuple[Decimal, ...], leverage: Leverage) -> tuple[Decimal, ...]:
    """Return the compounded equity of one path, starting at one.

    Equity is floored at zero: a book that has lost everything is ruined and does
    not participate in the next period. Letting it go negative and recover would
    model a strategy trading capital it does not have, which is the arithmetic
    that makes a ruin probability look survivable.

    Args:
        path: One period-return series.
        leverage: The gross multiplier.

    Returns:
        One equity level per period, after that period's return.
    """
    equity = Decimal(1)
    curve: list[Decimal] = []
    for value in path:
        if equity <= _BANKRUPT:
            curve.append(_BANKRUPT)
            continue
        equity = max(_BANKRUPT, equity * (Decimal(1) + leverage.value * value))
        curve.append(equity)
    return tuple(curve)


def _drawdown_series(curve: tuple[Decimal, ...]) -> tuple[Decimal, ...]:
    """Return the fractional drawdown at each period.

    Args:
        curve: The equity curve.

    Returns:
        ``(peak - equity) / peak`` per period, in ``[0, 1]``.
    """
    peak = Decimal(1)
    drawdowns: list[Decimal] = []
    for equity in curve:
        peak = max(peak, equity)
        drawdowns.append((peak - equity) / peak)
    return tuple(drawdowns)


def _longest_underwater(curve: tuple[Decimal, ...]) -> int:
    """Return the longest run of consecutive periods below the running peak.

    Args:
        curve: The equity curve.

    Returns:
        The longest underwater run, in bars.
    """
    peak = Decimal(1)
    longest = 0
    current = 0
    for equity in curve:
        if equity >= peak:
            peak = equity
            current = 0
        else:
            current += 1
            longest = max(longest, current)
    return longest


def ulcer_index(curve: tuple[Decimal, ...]) -> Decimal:
    """Return the Ulcer Index: the RMS drawdown over the path.

    Peter Martin (1987). `skill.md` §10: it is what captures **depth x duration**
    where maximum drawdown captures depth alone — a book that spent three years
    down 15% and one that touched -40% for a week are not the same experience,
    and MDD reports the second as worse.

    Args:
        curve: The equity curve.

    Returns:
        The root-mean-square fractional drawdown.
    """
    drawdowns = _drawdown_series(curve)
    mean = sum((value**2 for value in drawdowns), Decimal(0)) / Decimal(len(drawdowns))
    return mean.sqrt()


@dataclass(frozen=True, slots=True)
class DrawdownDistribution:
    """Drawdown across simulated paths, and **never a single figure**.

    There is no ``__float__``, no ``.value`` and no method collapsing this to one
    number. :meth:`worst` and :meth:`median` are order statistics of a
    distribution that stays available whole; neither is *the* drawdown, because
    there is no such thing.

    Attributes:
        maximum_drawdowns: The deepest fractional drawdown on each path.
        underwater_bars: The longest underwater run on each path.
        ulcer_indices: The Ulcer Index of each path.
        leverage: The multiplier every path was compounded at.

    Raises:
        InvariantViolationError: If fewer than :data:`MIN_SIMULATED_PATHS` paths.
    """

    maximum_drawdowns: tuple[Decimal, ...]
    underwater_bars: tuple[int, ...]
    ulcer_indices: tuple[Decimal, ...]
    leverage: Leverage

    def __post_init__(self) -> None:
        """Refuse a distribution that is a point estimate.

        Raises:
            InvariantViolationError: If fewer than :data:`MIN_SIMULATED_PATHS`.
        """
        if len(self.maximum_drawdowns) < MIN_SIMULATED_PATHS:
            raise InvariantViolationError(
                f"a drawdown distribution needs at least "
                f"{MIN_SIMULATED_PATHS} paths; got "
                f"{len(self.maximum_drawdowns)}. skill.md 10 asks for a "
                f"distribution precisely because the realised path is ONE draw "
                f"from a heavy-tailed distribution: reporting its drawdown as "
                f"the drawdown is the error the simulation exists to remove, and "
                f"a single-path 'distribution' is that error with a new name."
            )

    @property
    def path_count(self) -> int:
        """Return how many paths the distribution covers.

        Returns:
            The path count.
        """
        return len(self.maximum_drawdowns)

    @property
    def worst(self) -> Decimal:
        """Return the deepest drawdown across all paths.

        The one an operator reads first: `skill.md` §10 makes survival the master
        constraint, and the median path is not the one that ruins you.

        Returns:
            The maximum of the per-path maxima.
        """
        return max(self.maximum_drawdowns)

    @property
    def median(self) -> Decimal:
        """Return the median maximum drawdown.

        Returns:
            The median of the per-path maxima.
        """
        return nearest_rank(self.maximum_drawdowns, Decimal("0.5"))

    @property
    def longest_underwater(self) -> int:
        """Return the longest underwater run seen on any path.

        Returns:
            The maximum, in bars.
        """
        return max(self.underwater_bars)

    @property
    def median_ulcer_index(self) -> Decimal:
        """Return the median Ulcer Index across paths.

        Returns:
            The median.
        """
        return nearest_rank(self.ulcer_indices, Decimal("0.5"))

    def quantile(self, fraction: Decimal) -> Decimal:
        """Return the maximum drawdown at a quantile of the distribution.

        Args:
            fraction: The quantile, in ``[0, 1]``.

        Returns:
            The drawdown at that position, by nearest rank.

        Raises:
            InvariantViolationError: If the fraction is outside ``[0, 1]``.
        """
        return nearest_rank(self.maximum_drawdowns, fraction)


def nearest_rank(values: tuple[Decimal, ...], fraction: Decimal) -> Decimal:
    """Return the nearest-rank quantile of a sample.

    Args:
        values: The sample. Non-empty.
        fraction: The quantile, in ``[0, 1]``.

    Returns:
        The value at that position.

    Raises:
        InvariantViolationError: If the fraction is outside ``[0, 1]``.
    """
    if not (Decimal(0) <= fraction <= Decimal(1)):
        raise InvariantViolationError(f"a quantile must lie in [0, 1]; got {fraction}.")
    ordered = sorted(values)
    position = int((fraction * Decimal(len(ordered) - 1)).to_integral_value())
    return ordered[position]


def drawdown_distribution(
    paths: SimulatedPaths, leverage: Leverage
) -> DrawdownDistribution:
    """Build the drawdown distribution over every simulated path.

    Args:
        paths: The simulated paths.
        leverage: The multiplier to compound at.

    Returns:
        The distribution.
    """
    curves = tuple(equity_curve(path, leverage) for path in paths.paths)
    return DrawdownDistribution(
        maximum_drawdowns=tuple(max(_drawdown_series(curve)) for curve in curves),
        underwater_bars=tuple(_longest_underwater(curve) for curve in curves),
        ulcer_indices=tuple(ulcer_index(curve) for curve in curves),
        leverage=leverage,
    )


@dataclass(frozen=True, slots=True)
class RuinDistribution:
    """Risk of ruin across simulated paths — the master constraint, as a rate.

    Attributes:
        ruined: Whether each path ever fell to or below the threshold.
        threshold: The loss level declared unrecoverable.
        leverage: The multiplier every path was compounded at.

    Raises:
        InvariantViolationError: If fewer than :data:`MIN_SIMULATED_PATHS` paths.
    """

    ruined: tuple[bool, ...]
    threshold: RuinThreshold
    leverage: Leverage

    def __post_init__(self) -> None:
        """Refuse a ruin estimate from a single path.

        Raises:
            InvariantViolationError: If fewer than :data:`MIN_SIMULATED_PATHS`.
        """
        if len(self.ruined) < MIN_SIMULATED_PATHS:
            raise InvariantViolationError(
                f"a risk-of-ruin estimate needs at least "
                f"{MIN_SIMULATED_PATHS} paths; got {len(self.ruined)}. skill.md "
                f"10 makes ruin the MASTER constraint, and a one-path estimate "
                f"of it is a coin flip reported to three decimal places: it can "
                f"only ever say zero or one."
            )

    @property
    def path_count(self) -> int:
        """Return how many paths the estimate rests on.

        Returns:
            The path count.
        """
        return len(self.ruined)

    @property
    def probability(self) -> Decimal:
        """Return the fraction of paths that reached ruin.

        Returns:
            The ruin probability, in ``[0, 1]``.
        """
        return Decimal(sum(self.ruined)) / Decimal(self.path_count)

    @property
    def resolution(self) -> Decimal:
        """Return the finest probability this many paths can express.

        Reported alongside the probability, because `skill.md` §10 asks for ruin
        to be *negligible* and a figure of zero from 200 paths means only "below
        one in two hundred".

        Returns:
            ``1 / path_count``.
        """
        return Decimal(1) / Decimal(self.path_count)


def ruin_distribution(
    paths: SimulatedPaths, threshold: RuinThreshold, leverage: Leverage
) -> RuinDistribution:
    """Build the risk-of-ruin distribution over every simulated path.

    A path is ruined if its equity ever touches or falls below
    ``1 - threshold.fraction``. **Ever**, not at the end: a book that hit the
    threshold in month three and recovered by month twelve was closed in month
    three.

    Args:
        paths: The simulated paths.
        threshold: The unrecoverable loss level.
        leverage: The multiplier to compound at.

    Returns:
        The distribution.
    """
    floor = Decimal(1) - threshold.fraction
    return RuinDistribution(
        ruined=tuple(
            any(equity <= floor for equity in equity_curve(path, leverage))
            for path in paths.paths
        ),
        threshold=threshold,
        leverage=leverage,
    )


def unsurprising_underwater_bars(sharpe: SharpeDiagnostic) -> int:
    """Return ``1 / S²`` — a **floor on unsurprising**, never a threshold.

    `skill.md`'s appendix flags this heuristic explicitly: it is *"a
    Brownian-approximation rule of thumb, not a theorem for real (fat-tailed,
    autocorrelated) return streams"*. The Magdon-Ismail et al. (2004) closed form
    assumes Brownian motion, and Challet (2015) finds that in leptokurtic markets
    drawdown-duration estimators imply a **lower** effective Sharpe — so real
    underwater periods run *longer* than this says, not shorter.

    Read it as: a drawdown shorter than this is not evidence of anything. It is
    **not** a level a strategy can breach, and nothing in this package compares a
    measured duration to it.

    Args:
        sharpe: The diagnostic whose ratio the heuristic uses.

    Returns:
        ``ceil(1 / S²)`` in the same units as the observations.

    Raises:
        InvariantViolationError: If the Sharpe is zero, where the heuristic is a
            division by zero rather than an infinite duration.
    """
    if sharpe.value == 0:
        raise InvariantViolationError(
            "the underwater heuristic 1/S^2 is undefined at a Sharpe of zero. "
            "That is not an infinitely long drawdown; it is a strategy with no "
            "measured edge, for which 'unsurprising' has no floor."
        )
    ratio = Decimal(1) / (sharpe.value**2)
    return int(-(-ratio).to_integral_value())


@dataclass(frozen=True, slots=True)
class PanelMetric:
    """One reported figure, and the blind spot that travels with it.

    `skill.md` §13: *"No single number is trustworthy; report a panel and
    understand each metric's blind spot."* The blind spot is a **required,
    non-blank field**, so a metric cannot enter a report without it.

    Attributes:
        name: What is being reported.
        value: The figure.
        blind_spot: What this metric does not see. Required.

    Raises:
        InvariantViolationError: If the name or blind spot is blank.
    """

    name: str
    value: Decimal
    blind_spot: str

    def __post_init__(self) -> None:
        """Refuse a metric without its caveat.

        Raises:
            InvariantViolationError: If the name or blind spot is blank.
        """
        if not self.name.strip():
            raise InvariantViolationError("a panel metric needs a name.")
        if not self.blind_spot.strip():
            raise InvariantViolationError(
                f"the metric {self.name!r} has no recorded blind spot. skill.md "
                f"13 gives every metric in its table one, and a figure reported "
                f"without it invites exactly the reading the blind spot exists "
                f"to prevent."
            )


@dataclass(frozen=True, slots=True)
class MetricPanel:
    """A panel of figures, and **never one number**.

    Attributes:
        metrics: The figures, each with its blind spot.
        path_count: How many simulated paths the panel rests on.

    Raises:
        InvariantViolationError: If empty or if a name repeats.
    """

    metrics: tuple[PanelMetric, ...]
    path_count: int

    def __post_init__(self) -> None:
        """Refuse an empty or ambiguous panel.

        Raises:
            InvariantViolationError: If empty, or if two metrics share a name.
        """
        if not self.metrics:
            raise InvariantViolationError(
                "a metric panel needs at least one metric. skill.md 13 exists "
                "because no single number is trustworthy; an empty panel is a "
                "report with nothing in it presented as a clean one."
            )
        names = [metric.name for metric in self.metrics]
        if len(set(names)) != len(names):
            raise InvariantViolationError(
                f"the panel repeats a metric name: "
                f"{sorted({name for name in names if names.count(name) > 1})}. "
                f"Two rows under one name is how a reader takes the wrong one."
            )

    def named(self, name: str) -> PanelMetric:
        """Return one metric by name.

        Args:
            name: The metric's name.

        Returns:
            The metric.

        Raises:
            InvariantViolationError: If the panel has no such metric.
        """
        for metric in self.metrics:
            if metric.name == name:
                return metric
        raise InvariantViolationError(
            f"this panel has no metric named {name!r}; it holds "
            f"{[item.name for item in self.metrics]}."
        )


def metric_panel(
    paths: SimulatedPaths,
    drawdowns: DrawdownDistribution,
    ruin: RuinDistribution,
    sharpe: SharpeDiagnostic,
    periods_per_year: PeriodsPerYear,
) -> MetricPanel:
    """Assemble `skill.md` §13's panel, every figure carrying its blind spot.

    **Calmar is not here.** §13 defines it over a ≈3-year window, and a
    bootstrapped path has no calendar to take three years from. MAR is reported
    instead — §13 describes it as *"similar to Calmar, longer window"* — over the
    full track, annualised by the caller's stated frequency.

    Args:
        paths: The simulated paths, for the path count and resolution.
        drawdowns: The drawdown distribution.
        ruin: The ruin distribution.
        sharpe: The raw diagnostic, for the underwater heuristic. It contributes
            a *reported figure*, never a decision: nothing here compares it to a
            threshold.
        periods_per_year: How many observations make a year. Required.

    Returns:
        The panel.
    """
    years = Decimal(paths.source_observations) / periods_per_year.value
    growth = sum(
        (equity_curve(path, drawdowns.leverage)[-1] for path in paths.paths),
        Decimal(0),
    ) / Decimal(paths.path_count)
    annualised = (growth - Decimal(1)) / years
    worst = drawdowns.worst
    return MetricPanel(
        metrics=(
            PanelMetric(
                name="max-drawdown (worst path)",
                value=worst,
                blind_spot=(
                    "depth only, and driven by a single worst event. A book down "
                    "15% for three years and one that touched -40% for a week "
                    "report the same way here, and the second looks worse."
                ),
            ),
            PanelMetric(
                name="max-drawdown (median path)",
                value=drawdowns.median,
                blind_spot=(
                    "the typical experience, which is not the one that closes a "
                    "fund. Read it beside the worst path, never instead of it."
                ),
            ),
            PanelMetric(
                name="ulcer-index (median path)",
                value=drawdowns.median_ulcer_index,
                blind_spot=(
                    "backward-looking, and it says nothing about how deep the "
                    "next drawdown goes -- only about how the past ones felt."
                ),
            ),
            PanelMetric(
                name="mar (annualised return / max drawdown)",
                value=(annualised / worst if worst > 0 else Decimal(0)),
                blind_spot=(
                    "driven by a single worst event and window-sensitive, exactly "
                    "as Calmar is (skill.md 13). Calmar itself is absent because "
                    "its ~3-year window has no meaning on a bootstrapped path. A "
                    "zero here means no drawdown occurred, not infinite quality."
                ),
            ),
            PanelMetric(
                name="risk-of-ruin",
                value=ruin.probability,
                blind_spot=(
                    f"resolution is 1/{ruin.path_count} = {ruin.resolution}. A "
                    f"reported zero means 'below that', never 'impossible', and "
                    f"the estimate inherits the block bootstrap's deterministic "
                    f"enumeration rather than a uniform draw."
                ),
            ),
            PanelMetric(
                name="longest-underwater (bars, worst path)",
                value=Decimal(drawdowns.longest_underwater),
                blind_spot=(
                    "duration only. A long shallow drawdown and a long deep one "
                    "are the same number here; read it beside the Ulcer Index."
                ),
            ),
            PanelMetric(
                name="unsurprising-underwater floor (bars, 1/S^2)",
                value=Decimal(unsurprising_underwater_bars(sharpe)),
                blind_spot=(
                    "NOT A THRESHOLD. A Brownian-approximation rule of thumb "
                    "(skill.md appendix); the Magdon-Ismail et al. (2004) closed "
                    "form assumes Brownian motion, and Challet (2015) finds "
                    "leptokurtic markets imply a LOWER effective Sharpe -- so "
                    "real underwater runs go longer than this, not shorter. A "
                    "drawdown shorter than this floor is evidence of nothing."
                ),
            ),
        ),
        path_count=paths.path_count,
    )
