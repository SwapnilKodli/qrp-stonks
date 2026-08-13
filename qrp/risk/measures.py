"""Risk measures, and the typing that lets only a **coherent** one bind a limit.

`skill.md` §10 states the case against VaR directly. It is **not coherent**: it
violates sub-additivity — a portfolio's VaR can exceed the sum of its parts' —
which penalises diversification, and it says nothing about losses *beyond* the
threshold. Rockafellar & Uryasev observe it has *"a bias toward optimism instead
of the conservatism that ought to prevail in risk management."* CVaR / Expected
Shortfall is coherent (Artzner, Delbaen, Eber & Heath 1999; Acerbi & Tasche 2002)
and is the platform's primary tail measure (`architecture.md` §9.2).

Structural, not tested-for
--------------------------

The house pattern is to remove the affordance rather than to test for its absence
(M6.1a's MVO guarantee, M6.1b's absent ``full()``). Here that means:

* :class:`CoherentRiskMeasure` is the **only** type that answers
  :meth:`~CoherentRiskMeasure.evaluate`, and it is the only type a limit will
  accept. Subclassing it is an assertion of coherence and is documented as such.
* :class:`ValueAtRisk` does **not** subclass it and has no ``evaluate`` at all.
  It answers :meth:`~ValueAtRisk.report`, which returns a :class:`Diagnostic` —
  a labelled reading with no arithmetic on it and no path into a limit. So a
  VaR-bound limit is not "rejected"; it is **unspellable**, both to ``mypy`` and
  at runtime, and ``tests/architecture/test_var_cannot_bind_a_limit.py`` proves
  no signature in ``qrp.risk`` could express one.

`architecture.md` §9.2: VaR *is* reported. It is a real diagnostic and the
platform is expected to publish it. What it may never be is the binding
constraint.

Estimation
----------

Both estimators are **empirical order statistics over a supplied loss sample**.
`skill.md` §3 and §10 are explicit that returns are fat-tailed, negatively skewed
and volatility-clustered, so a Gaussian closed form would understate the tail,
and §10 says not to rely on the estimated covariance in the tail at all.
:mod:`qrp.risk.evt` supplies the parametric tail where the empirical sample runs
out of observations.

Stdlib only. No estimator is recomputed here that another package owns.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError


@dataclass(frozen=True, slots=True)
class ConfidenceLevel:
    """A tail confidence level, in ``(0, 1)`` exclusive.

    **No default exists anywhere.** `governance.md` §9 makes the risk veto
    non-delegable and `skill.md` §14 fixes thresholds before deployment, when the
    operator is calm. A silently-defaulted confidence level would decide the size
    of the tail being measured without anyone choosing it.

    Attributes:
        value: The level, e.g. ``0.975``. Strictly between zero and one.

    Raises:
        InvariantViolationError: If the level is outside ``(0, 1)``.
    """

    value: Decimal

    def __post_init__(self) -> None:
        """Refuse a level outside the open unit interval.

        Raises:
            InvariantViolationError: If the level is not in ``(0, 1)``.
        """
        if not (Decimal(0) < self.value < Decimal(1)):
            raise InvariantViolationError(
                f"a confidence level must lie strictly inside (0, 1); got "
                f"{self.value}. At zero every scenario is 'the tail' and the "
                f"measure degenerates to the mean; at one the tail is empty and "
                f"no finite sample can estimate it."
            )

    @property
    def tail_probability(self) -> Decimal:
        """Return the probability mass in the tail being measured.

        Returns:
            ``1 - value``.
        """
        return Decimal(1) - self.value


@dataclass(frozen=True, slots=True)
class LossSample:
    """Scenario losses, sign convention **positive means loss**.

    The sign convention is stated because it is the one thing that silently
    inverts a risk system. A profit is a negative loss; nothing here treats the
    two asymmetrically beyond ordering.

    The sample is *supplied*, not estimated here. `skill.md` §10 warns against
    relying on estimated covariance in the tail, and re-deriving a return
    distribution inside the Risk Engine would be a second estimator of something
    ``portfolio`` and ``backtesting`` already own — the ADR-0013 failure shape.

    Attributes:
        losses: One loss figure per scenario. At least one.
        available_ts: When the platform could first have known this sample. The
            chain feature -> signal -> weight -> size -> **risk** continues here.

    Raises:
        InvariantViolationError: If the sample is empty or the timestamp is not
            UTC.
    """

    losses: tuple[Decimal, ...]
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the sample.

        Raises:
            InvariantViolationError: If empty.
        """
        if not self.losses:
            raise InvariantViolationError(
                "a loss sample must hold at least one scenario; an empty sample "
                "is not a risk-free book, it is an unmeasured one, and treating "
                "the two alike is how a risk system reports green on no data."
            )
        require_utc(self.available_ts, "available_ts")

    @property
    def size(self) -> int:
        """Return the number of scenarios.

        Returns:
            The scenario count.
        """
        return len(self.losses)

    def worst(self, count: int) -> tuple[Decimal, ...]:
        """Return the ``count`` largest losses, descending.

        Args:
            count: How many to take. Clamped to the sample size.

        Returns:
            The worst losses, largest first.

        Raises:
            InvariantViolationError: If a non-positive count is asked for.
        """
        if count <= 0:
            raise InvariantViolationError(
                f"the tail must hold at least one scenario; got count={count}. "
                f"A zero-scenario tail averages to nothing and would report a "
                f"book with any loss distribution as riskless."
            )
        return tuple(sorted(self.losses, reverse=True))[: min(count, self.size)]

    def combined(self, other: LossSample) -> LossSample:
        """Return the scenario-wise sum of two samples.

        Used to build a portfolio's loss distribution from its constituents'
        under the *same* scenarios, which is what sub-additivity is a statement
        about.

        Args:
            other: The other sample. Must have the same scenario count.

        Returns:
            The scenario-wise sum, carrying the later ``available_ts``.

        Raises:
            InvariantViolationError: If the scenario counts differ. Summing
                across differently-indexed scenarios would pair unrelated states
                of the world and produce a distribution of nothing.
        """
        if self.size != other.size:
            raise InvariantViolationError(
                f"cannot combine loss samples of {self.size} and {other.size} "
                f"scenarios: position i must denote the same state of the world "
                f"in both, and pairing unequal-length samples silently invents a "
                f"joint distribution neither one describes."
            )
        return LossSample(
            losses=tuple(a + b for a, b in zip(self.losses, other.losses, strict=True)),
            available_ts=max(self.available_ts, other.available_ts),
        )


def tail_count(sample_size: int, level: ConfidenceLevel) -> int:
    """Return how many scenarios fall in the tail at a confidence level.

    ``ceil(n * (1 - alpha))``, floored at one. The ceiling rather than the floor
    is deliberate: rounding the tail *down* discards the worst observations,
    which is the direction that flatters the measure.

    Args:
        sample_size: Number of scenarios.
        level: The confidence level.

    Returns:
        The tail scenario count, at least one.
    """
    exact = Decimal(sample_size) * level.tail_probability
    return max(1, math.ceil(exact))


class RiskMeasure(ABC):
    """Any statistic summarising a loss distribution.

    Deliberately says nothing about coherence. It exists so a *diagnostic* has a
    home that is not the same type a limit accepts.
    """

    @property
    @abstractmethod
    def label(self) -> str:
        """Return a short human-readable name for reporting.

        Returns:
            The measure's name.
        """


class CoherentRiskMeasure(RiskMeasure, ABC):
    """A measure satisfying all four coherence axioms.

    Artzner, Delbaen, Eber & Heath (1999): monotonicity, sub-additivity,
    positive homogeneity and translation invariance. **Sub-additivity is the one
    that matters here** — it is what makes diversification unable to increase
    measured risk, and it is precisely the axiom VaR fails.

    **Subclassing this type is an assertion that the measure is coherent.** It is
    also the *only* way to obtain something a limit will accept, so the assertion
    is load-bearing rather than decorative. Adding a subclass without a citation
    for its coherence is how an incoherent measure would get back in.
    """

    @abstractmethod
    def evaluate(self, sample: LossSample) -> Decimal:
        """Return the measured risk of a loss sample.

        Args:
            sample: The scenario losses.

        Returns:
            The measure, in the sample's units. Positive means loss.
        """


@dataclass(frozen=True, slots=True)
class ConditionalValueAtRisk(CoherentRiskMeasure):
    """Expected Shortfall: the mean loss **conditional on being in the tail**.

    Coherent per Artzner et al. (1999) and Acerbi & Tasche (2002), and superior
    in optimisation: Rockafellar & Uryasev (2000) showed it minimises by convex
    programming and yields VaR as a by-product. `architecture.md` §9.2 makes it
    the platform's primary tail measure, and `skill.md` §10 says to prefer it to
    VaR for **both** limits and optimisation.

    The estimator is the empirical average of the worst ``ceil(n(1-alpha))``
    scenarios. No distributional assumption is made; `skill.md` §3 rules out the
    Gaussian one, which understates exactly the region being measured.

    Attributes:
        level: The confidence level. Configured, never defaulted.
    """

    level: ConfidenceLevel

    @property
    def label(self) -> str:
        """Return the reporting name.

        Returns:
            ``"CVaR@<level>"``.
        """
        return f"CVaR@{self.level.value}"

    def evaluate(self, sample: LossSample) -> Decimal:
        """Return the mean of the worst scenarios.

        Args:
            sample: The scenario losses.

        Returns:
            Expected shortfall at :attr:`level`.
        """
        tail = sample.worst(tail_count(sample.size, self.level))
        return sum(tail, Decimal(0)) / Decimal(len(tail))


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """A measured reading that is **reported and never binds**.

    There is no arithmetic on this type, no comparison operator, and no limit
    that accepts one. That is the whole design: `architecture.md` §9.2 requires
    VaR to be reported, and requires it never to be the binding constraint, so
    the reading exists but is inert.

    Attributes:
        label: The measure that produced it.
        value: The reading.
        rationale: Why this measure does not bind. Required — an unexplained
            inert number invites someone to make it bind.

    Raises:
        InvariantViolationError: If the rationale is blank.
    """

    label: str
    value: Decimal
    rationale: str

    def __post_init__(self) -> None:
        """Require a stated rationale.

        Raises:
            InvariantViolationError: If the rationale is blank.
        """
        if not self.rationale.strip():
            raise InvariantViolationError(
                "a diagnostic must record why it does not bind; an unexplained "
                "inert reading is one refactor away from becoming a limit."
            )


@dataclass(frozen=True, slots=True)
class ValueAtRisk(RiskMeasure):
    """The quantile loss threshold — **reported, never binding**.

    Not a :class:`CoherentRiskMeasure`, because it is not coherent. It violates
    sub-additivity: a portfolio's VaR can exceed the sum of its parts', so it
    penalises diversification, and it says nothing whatever about the magnitude
    of losses beyond the threshold. ``tests/risk/test_measures.py`` demonstrates
    the violation on a constructed portfolio rather than citing it.

    **This class has no ``evaluate``.** :meth:`report` returns a
    :class:`Diagnostic`, which no limit accepts and which supports no arithmetic.
    A VaR-bound limit therefore has no expression, which is stronger than having
    one that raises.

    Attributes:
        level: The confidence level.
    """

    level: ConfidenceLevel

    @property
    def label(self) -> str:
        """Return the reporting name.

        Returns:
            ``"VaR@<level>"``.
        """
        return f"VaR@{self.level.value}"

    def report(self, sample: LossSample) -> Diagnostic:
        """Return the quantile threshold as an inert diagnostic.

        The estimator is the ``ceil(n(1-alpha))``-th largest loss, which is the
        same order statistic :class:`ConditionalValueAtRisk` averages *from* — so
        the two readings are directly comparable and the gap between them is the
        tail severity VaR discards.

        Args:
            sample: The scenario losses.

        Returns:
            A diagnostic carrying the threshold and why it does not bind.
        """
        tail = sample.worst(tail_count(sample.size, self.level))
        return Diagnostic(
            label=self.label,
            value=tail[-1],
            rationale=(
                "VaR is not coherent: it violates sub-additivity, so it can "
                "report a diversified book as riskier than a concentrated one, "
                "and it is silent about losses beyond the threshold. "
                "architecture.md 9.2 reports it and binds on CVaR instead."
            ),
        )
