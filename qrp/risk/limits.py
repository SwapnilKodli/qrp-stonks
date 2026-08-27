"""The pre/in/post-trade control table from `architecture.md` §9.2.

Every control here is a **frozen, tighten-only limit whose applicable stages are
declared on the type**. That last point is the one worth stating: a limit that is
"a pre-trade check" only because of where somebody happened to call it has no
enforceable applicability at all. Here :attr:`Limit.stages` is a class attribute,
:meth:`Limit.check` refuses a stage it does not cover, and the engine selects by
it — so the table in §9.2 is data the code reads, not prose the code resembles.

Tighten-only
------------

`skill.md` §14 fixes de-sizing thresholds before deployment, when the operator is
calm, precisely so they cannot be softened while a strategy is losing.
`roadmap.md` P7.1 names *"limit-widening intraday"* as the failure mode. So
:meth:`Limit.tighten` is the only mutator on any limit in this module and there
is no relax method to guard — the M5.1 ``RetirementCriteria`` and M6.1b
``PositionCap`` precedent, continued.

The one boundary this does not cover is **reconstruction**: nothing can stop a
caller building a fresh limit with a looser maximum, because that is what loading
configuration *is*. What the type prevents is a live limit being widened in
place, which is the intraday move §14 forbids;
``tests/risk/test_limits.py::test_replace_cannot_widen_a_live_limit`` pins the
behaviour of ``dataclasses.replace`` so the boundary is measured rather than
assumed.

No number here is chosen by this module
---------------------------------------

Every maximum arrives from configuration and none has a default
(`governance.md` §9: the risk veto is non-delegable). A missing limit fails at
:class:`LimitBook` construction, loudly, before anything can be evaluated.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import ClassVar, Self

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.core.sizing import VolatilityForecast
from qrp.risk.measures import CoherentRiskMeasure, LossSample


class ControlStage(StrEnum):
    """When a control applies, per the `architecture.md` §9.2 column headings."""

    PRE_TRADE = "PRE_TRADE"
    IN_TRADE = "IN_TRADE"
    POST_TRADE = "POST_TRADE"


@dataclass(frozen=True, slots=True)
class BookState:
    """What the Risk Engine observes about the book, at one instant.

    **Nothing here is estimated by ``qrp.risk``.** Weights come from
    ``portfolio``, the volatility forecast is the kernel-resident
    :class:`~qrp.core.sizing.VolatilityForecast` M6.1b already established, and
    the correlation figure is a scalar summary the caller supplies. Contract 2
    makes ``strategies | portfolio | risk`` independent siblings, and recomputing
    any of these inside the veto would be the ADR-0013 failure shape — two
    implementations disagreeing, nothing raising, the veto wrong.

    Attributes:
        exposures: Instrument to **signed** share of equity. Negative is short.
        sectors: Instrument to sector identifier. Every exposed instrument must
            appear; an unclassified holding would silently escape the sector cap.
        equity: Current account equity, strictly positive.
        peak_equity: The high-water mark drawdown is measured from.
        max_pairwise_correlation: The largest absolute pairwise correlation among
            held instruments, supplied by ``portfolio``. `skill.md` §4:
            correlations rise toward one in crises, and the diversification you
            counted on disappears exactly when you need it.
        volatility: The forward volatility forecast.
        losses: The scenario loss distribution the CVaR budget is measured on.
        asof: The decision instant.
        available_ts: The maximum over the inputs' knowability.

    Raises:
        InvariantViolationError: If equity is non-positive, the peak is below
            current equity, or an exposed instrument has no sector.
    """

    exposures: Mapping[str, Decimal]
    sectors: Mapping[str, str]
    equity: Decimal
    peak_equity: Decimal
    max_pairwise_correlation: Decimal
    volatility: VolatilityForecast
    losses: LossSample
    asof: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the observed state.

        Raises:
            InvariantViolationError: If equity is non-positive, the high-water
                mark is below current equity, or a holding is unclassified.
        """
        if self.equity <= 0:
            raise InvariantViolationError(
                f"equity must be strictly positive; got {self.equity}. A book at "
                f"or below zero equity is a ruin event, not a state to size "
                f"against, and skill.md 10 makes Risk of Ruin the master "
                f"constraint precisely so this is never reached."
            )
        if self.peak_equity < self.equity:
            raise InvariantViolationError(
                f"peak equity {self.peak_equity} is below current equity "
                f"{self.equity}: a high-water mark that trails the book makes "
                f"every drawdown read as zero, which is the direction that "
                f"flatters the control."
            )
        unclassified = sorted(set(self.exposures) - set(self.sectors))
        if unclassified:
            raise InvariantViolationError(
                f"these exposed instruments carry no sector: {unclassified}. An "
                f"unclassified holding would escape the sector cap entirely, "
                f"which is a silent hole rather than a loose limit."
            )
        require_utc(self.asof, "asof")
        require_utc(self.available_ts, "available_ts")

    @property
    def gross_exposure(self) -> Decimal:
        """Return the sum of absolute exposures.

        Returns:
            Gross exposure as a share of equity.
        """
        return sum((abs(value) for value in self.exposures.values()), Decimal(0))

    @property
    def net_exposure(self) -> Decimal:
        """Return the absolute value of the signed exposure sum.

        Returns:
            Net exposure as a share of equity.
        """
        return abs(sum(self.exposures.values(), Decimal(0)))

    @property
    def largest_position(self) -> Decimal:
        """Return the largest single absolute exposure.

        Returns:
            The maximum absolute position share, or zero on a flat book.
        """
        return max(
            (abs(value) for value in self.exposures.values()), default=Decimal(0)
        )

    @property
    def largest_sector(self) -> Decimal:
        """Return the largest absolute exposure aggregated by sector.

        Returns:
            The maximum sector share, or zero on a flat book.
        """
        totals: dict[str, Decimal] = {}
        for instrument, exposure in self.exposures.items():
            sector = self.sectors[instrument]
            totals[sector] = totals.get(sector, Decimal(0)) + abs(exposure)
        return max(totals.values(), default=Decimal(0))

    @property
    def drawdown(self) -> Decimal:
        """Return the current peak-to-trough loss as a fraction.

        `skill.md` §10 names maximum drawdown *"the number that actually gets
        funds redeemed and traders fired"*.

        Returns:
            ``(peak - equity) / peak``, in ``[0, 1)``.
        """
        return (self.peak_equity - self.equity) / self.peak_equity


@dataclass(frozen=True, slots=True)
class LimitBreach:
    """A recorded breach: which control, what bound, what was observed.

    ADR-0010 made veto rate answerable as a **query over state** rather than as a
    join against another table, and M6.1b's ``SizedPosition.cap_bound`` continued
    it. A breach that did not name its own limit would put the veto back in the
    same position: reconstructable only by re-running the engine.

    Attributes:
        control: The control's name, matching the `architecture.md` §9.2 row.
        stage: Which stage the breach was detected at.
        limit: The bound in force.
        observed: What the book actually showed.
        detail: A human-readable statement of the breach.
    """

    control: str
    stage: ControlStage
    limit: Decimal
    observed: Decimal
    detail: str


@dataclass(frozen=True, slots=True)
class Limit(ABC):
    """A frozen, tighten-only ceiling that declares its own applicable stages.

    Attributes:
        maximum: The bound in force. Configured; never defaulted.

    Raises:
        InvariantViolationError: If the bound is negative.
    """

    #: The `architecture.md` §9.2 row this control implements.
    control: ClassVar[str]

    #: The stages this control applies at, read straight from §9.2's columns.
    #: Declared on the type so applicability is a property of the control rather
    #: than of the call site that happens to invoke it.
    stages: ClassVar[frozenset[ControlStage]]

    maximum: Decimal

    def __post_init__(self) -> None:
        """Refuse a negative bound.

        Raises:
            InvariantViolationError: If the maximum is negative.
        """
        if self.maximum < 0:
            raise InvariantViolationError(
                f"{type(self).__name__} was given a negative maximum "
                f"({self.maximum}). A negative ceiling is not a tighter limit, it "
                f"is an unsatisfiable one that vetoes every book including a flat "
                f"one, and a permanent veto is a kill switch — roadmap.md P7.1b, "
                f"not a limit."
            )

    @abstractmethod
    def observe(self, state: BookState) -> Decimal:
        """Return the quantity this control bounds, measured on the book.

        Args:
            state: The observed book.

        Returns:
            The measured quantity, comparable against :attr:`maximum`.
        """

    def tighten(self, maximum: Decimal) -> Self:
        """Return a copy with a **stricter** bound.

        The only mutator on any limit. There is no relax method to guard, which
        is why none needs guarding.

        Args:
            maximum: The new bound. Must be strictly lower than the current.

        Returns:
            A new, stricter limit of the same type.

        Raises:
            InvariantViolationError: If the argument would loosen or leave the
                bound unchanged.
        """
        if maximum >= self.maximum:
            raise InvariantViolationError(
                f"{type(self).__name__}.tighten() refuses {maximum}: the current "
                f"bound is {self.maximum}, and tighten only tightens. roadmap.md "
                f"P7.1 names intraday limit-widening as a failure mode and "
                f"skill.md 14 fixes these thresholds before deployment, when the "
                f"operator is calm. Widening is not expressible on this type."
            )
        return type(self)(maximum)

    def check(self, state: BookState, stage: ControlStage) -> LimitBreach | None:
        """Return a breach if this control binds at this stage, else ``None``.

        Args:
            state: The observed book.
            stage: The stage being evaluated.

        Returns:
            The breach, or ``None`` if the book is inside the bound.

        Raises:
            InvariantViolationError: If asked to evaluate at a stage this control
                does not cover. Returning ``None`` there would be a **vacuous
                pass**: a control reporting "no breach" for a stage it never
                examined, which is the project's most-repeated defect shape.
        """
        if stage not in self.stages:
            raise InvariantViolationError(
                f"{self.control} does not apply at {stage}; architecture.md 9.2 "
                f"marks it for {sorted(s.value for s in self.stages)}. Returning "
                f"'no breach' here would be a control reporting green on a stage "
                f"it never examined."
            )
        observed = self.observe(state)
        if observed <= self.maximum:
            return None
        return LimitBreach(
            control=self.control,
            stage=stage,
            limit=self.maximum,
            observed=observed,
            detail=(
                f"{self.control}: observed {observed} against a bound of "
                f"{self.maximum} at {stage.value}"
            ),
        )


@dataclass(frozen=True, slots=True)
class PositionLimit(Limit):
    """Largest single position as a share of equity. §9.2: pre, in, post."""

    control: ClassVar[str] = "Position limit"
    stages: ClassVar[frozenset[ControlStage]] = frozenset(ControlStage)

    def observe(self, state: BookState) -> Decimal:
        """Return the largest absolute single-instrument exposure.

        Args:
            state: The observed book.

        Returns:
            The largest position share.
        """
        return state.largest_position


@dataclass(frozen=True, slots=True)
class GrossExposureLimit(Limit):
    """Sum of absolute exposures. §9.2 exposure/gross-net row: pre, in, post."""

    control: ClassVar[str] = "Gross exposure limit"
    stages: ClassVar[frozenset[ControlStage]] = frozenset(ControlStage)

    def observe(self, state: BookState) -> Decimal:
        """Return gross exposure.

        Args:
            state: The observed book.

        Returns:
            Gross exposure as a share of equity.
        """
        return state.gross_exposure


@dataclass(frozen=True, slots=True)
class NetExposureLimit(Limit):
    """Absolute net exposure. §9.2 exposure/gross-net row: pre, in, post."""

    control: ClassVar[str] = "Net exposure limit"
    stages: ClassVar[frozenset[ControlStage]] = frozenset(ControlStage)

    def observe(self, state: BookState) -> Decimal:
        """Return absolute net exposure.

        Args:
            state: The observed book.

        Returns:
            Net exposure as a share of equity.
        """
        return state.net_exposure


@dataclass(frozen=True, slots=True)
class SectorLimit(Limit):
    """Largest sector concentration. §9.2: pre and post, **not** in-trade.

    The gap is §9.2's, not an omission here: sector membership is a
    classification that does not change tick by tick, so an in-trade re-check
    would re-measure a static fact.
    """

    control: ClassVar[str] = "Sector limit"
    stages: ClassVar[frozenset[ControlStage]] = frozenset(
        {ControlStage.PRE_TRADE, ControlStage.POST_TRADE}
    )

    def observe(self, state: BookState) -> Decimal:
        """Return the largest sector exposure.

        Args:
            state: The observed book.

        Returns:
            The largest aggregated sector share.
        """
        return state.largest_sector


@dataclass(frozen=True, slots=True)
class CorrelationLimit(Limit):
    """Largest absolute pairwise correlation. §9.2: pre and post.

    `skill.md` §4: correlations rise toward one in crises, so the diversification
    you counted on disappears exactly when you need it. The figure is supplied by
    ``portfolio``; nothing here estimates a correlation.
    """

    control: ClassVar[str] = "Correlation limit"
    stages: ClassVar[frozenset[ControlStage]] = frozenset(
        {ControlStage.PRE_TRADE, ControlStage.POST_TRADE}
    )

    def observe(self, state: BookState) -> Decimal:
        """Return the largest absolute pairwise correlation.

        Args:
            state: The observed book.

        Returns:
            The supplied correlation summary.
        """
        return state.max_pairwise_correlation


@dataclass(frozen=True, slots=True)
class VolatilityLimit(Limit):
    """Forecast annualised volatility ceiling. §9.2: pre, in, post.

    Distinct from M6.1b's volatility *targeting*, which scales exposure toward a
    target. This is the ceiling past which the book is refused outright, and the
    two compose: targeting decides the size, this decides whether any size is
    acceptable at that forecast.
    """

    control: ClassVar[str] = "Volatility limit"
    stages: ClassVar[frozenset[ControlStage]] = frozenset(ControlStage)

    def observe(self, state: BookState) -> Decimal:
        """Return the forecast annualised volatility.

        Args:
            state: The observed book.

        Returns:
            The forecast.
        """
        return state.volatility.annualised


@dataclass(frozen=True, slots=True)
class DrawdownLimit(Limit):
    """Peak-to-trough loss ceiling. §9.2: in and post, **not** pre-trade.

    §9.2 leaves the pre-trade column empty for drawdown, and the reason is
    structural: drawdown is a property of realised equity, so there is nothing
    about a *proposed* allocation that changes it. Evaluating it pre-trade would
    measure the same number the previous post-trade check already measured.
    """

    control: ClassVar[str] = "Drawdown control"
    stages: ClassVar[frozenset[ControlStage]] = frozenset(
        {ControlStage.IN_TRADE, ControlStage.POST_TRADE}
    )

    def observe(self, state: BookState) -> Decimal:
        """Return the current drawdown fraction.

        Args:
            state: The observed book.

        Returns:
            ``(peak - equity) / peak``.
        """
        return state.drawdown


@dataclass(frozen=True, slots=True)
class CVaRBudget(Limit):
    """The CVaR/ES budget. §9.2: pre, in, post — the platform's primary measure.

    **Constructible only from a coherent measure.** The annotation is
    :class:`~qrp.risk.measures.CoherentRiskMeasure`, which
    :class:`~qrp.risk.measures.ValueAtRisk` is not and cannot become without
    claiming a coherence it does not have. There is no VaR-shaped value that
    reaches this constructor, and no other limit in this module accepts a measure
    at all — so a VaR-bound limit has no expression anywhere in the package.

    Attributes:
        measure: The coherent measure evaluated against the budget.

    Raises:
        InvariantViolationError: If handed something that is not a coherent
            measure. The annotation is the guarantee; this is the runtime echo
            of it for callers that reach the constructor untyped.
    """

    control: ClassVar[str] = "CVaR/ES budget"
    stages: ClassVar[frozenset[ControlStage]] = frozenset(ControlStage)

    measure: CoherentRiskMeasure

    def __post_init__(self) -> None:
        """Validate the bound and refuse an incoherent measure.

        Raises:
            InvariantViolationError: If the measure is not coherent.
        """
        # `Limit.__post_init__(self)`, not `super().__post_init__()`:
        # `@dataclass(slots=True)` rebuilds the class object, so the zero-argument
        # `super()` closure still points at the pre-rebuild class and raises
        # TypeError at runtime. Observed, not assumed.
        Limit.__post_init__(self)
        if not isinstance(self.measure, CoherentRiskMeasure):
            raise InvariantViolationError(
                f"a CVaR budget binds only on a COHERENT risk measure; got "
                f"{type(self.measure).__name__}. skill.md 10: VaR violates "
                f"sub-additivity, so it can report a diversified book as riskier "
                f"than a concentrated one and says nothing about losses beyond "
                f"the threshold. architecture.md 9.2 reports VaR and binds on "
                f"CVaR. There is no path that makes an incoherent measure bind."
            )

    def observe(self, state: BookState) -> Decimal:
        """Return the measured expected shortfall of the book's loss sample.

        Args:
            state: The observed book.

        Returns:
            The coherent measure's reading.
        """
        return self.measure.evaluate(state.losses)

    def tighten(self, maximum: Decimal) -> Self:
        """Return a copy with a stricter budget, keeping the same measure.

        Overridden because the base implementation reconstructs from the bound
        alone, and this limit carries a second field.

        Args:
            maximum: The new budget. Must be strictly lower.

        Returns:
            A stricter budget bound to the same measure.

        Raises:
            InvariantViolationError: If the argument would loosen the budget.
        """
        if maximum >= self.maximum:
            raise InvariantViolationError(
                f"CVaRBudget.tighten() refuses {maximum}: the current budget is "
                f"{self.maximum}, and tighten only tightens. roadmap.md P7.1 "
                f"names intraday limit-widening as a failure mode."
            )
        return type(self)(maximum, self.measure)


@dataclass(frozen=True, slots=True)
class LimitBook:
    """Every in-scope control, all required.

    **There is no default anywhere and no optional field.** An unconfigured limit
    fails here, at construction, before any book can be evaluated — which is the
    point: `governance.md` §9 makes the veto non-delegable, and a partially
    configured engine that approves is worse than one that will not start.

    The `architecture.md` §9.2 rows **not** here are named rather than silently
    absent:

    * *Circuit breakers* — roadmap.md P7.1b, with the kill-switch FSM.
    * *Fractional Kelly + hard caps* — built in M6.1b and **imported**, not
      rebuilt; see :mod:`qrp.risk.sizing`.
    * *ATR-based sizing* — :mod:`qrp.risk.atr`, which composes M6.1b's
      ``PositionCap`` rather than adding a second capping mechanism.

    Attributes:
        position: Single-position ceiling.
        gross_exposure: Gross exposure ceiling.
        net_exposure: Net exposure ceiling.
        sector: Sector concentration ceiling.
        correlation: Pairwise correlation ceiling.
        volatility: Forecast volatility ceiling.
        drawdown: Drawdown ceiling.
        cvar: The CVaR/ES budget.
    """

    position: PositionLimit
    gross_exposure: GrossExposureLimit
    net_exposure: NetExposureLimit
    sector: SectorLimit
    correlation: CorrelationLimit
    volatility: VolatilityLimit
    drawdown: DrawdownLimit
    cvar: CVaRBudget

    def __iter__(self) -> Iterator[Limit]:
        """Iterate every configured limit.

        Yields:
            Each limit, in `architecture.md` §9.2 row order.
        """
        yield self.position
        yield self.gross_exposure
        yield self.net_exposure
        yield self.sector
        yield self.correlation
        yield self.volatility
        yield self.drawdown
        yield self.cvar

    def for_stage(self, stage: ControlStage) -> tuple[Limit, ...]:
        """Return the limits that apply at a stage.

        Selection is by the limits' own :attr:`Limit.stages`, so §9.2's table is
        read from the types rather than restated here.

        Args:
            stage: The stage being evaluated.

        Returns:
            The applicable limits, in row order. Never empty: every stage in
            §9.2 has at least one control, and an empty selection would mean a
            stage that approves without examining anything.

        Raises:
            InvariantViolationError: If no control covers the stage.
        """
        applicable = tuple(limit for limit in self if stage in limit.stages)
        if not applicable:
            raise InvariantViolationError(
                f"no control applies at {stage}. architecture.md 9.2 has at least "
                f"one control in every column, so an empty selection means the "
                f"table and the types have drifted apart — and a stage that "
                f"evaluates nothing would approve everything."
            )
        return applicable
