"""`skill.md` §6's condition made mechanical: beat the baseline, or say you did not.

§6 makes complex ML **conditional on beating a parsimonious baseline**. P12.4 T3
built the baselines; this is the comparison, and the point of putting it here is
that the comparison should be **impossible to get wrong**, not merely documented.

Why this lives in ``qrp.optimization``
--------------------------------------

`ROADMAP.md` M-BASELINE.1 U2.1 asked where the guarantee can hold at the type
level given contract 5's order. The answer is forced:

* the baseline is :mod:`qrp.ml.baselines` — layer ``ml``
* the cost model and the event-driven tier are ``backtesting``
* ``NetReturnSeries`` and the trial ledger are ``optimization``

``optimization`` sits **above both**, so it is the innermost layer that can name
a baseline, a net-of-cost series and a split in one signature. Nothing below it
can, which is why the comparison is not in ``qrp/ml`` beside the baselines.

What is structural here, and what is not
----------------------------------------

**Structural — cannot be got wrong:**

* *Net-of-cost.* Both sides are ``NetReturnSeries``, and
  ``tests/architecture/test_raw_sharpe_cannot_decide.py`` enforces that only
  :func:`~qrp.optimization.returns.net_of_cost` constructs one. A gross series
  cannot be passed here because a gross series of that type cannot exist.
* *Out-of-sample.* The comparison requires the
  :class:`~qrp.ml.validation.splitters.Split` it was measured on, and a ``Split``
  carries a mandatory horizon and embargo. An in-sample comparison has no split
  to supply.
* *The margin is the Founder's.* :class:`BeatMargin` has no default and refuses
  a blank basis, the P7.1a pattern.
* *The uncounted search travels.* The baseline arrives as a
  :class:`~qrp.ml.baselines.Selection`, which carries its
  :class:`~qrp.ml.baselines.UncountedSearch` mark, so a comparison cannot hide
  that the baseline's own hyperparameter search was never counted.

**The residual, stated precisely.** A type system can make *this* comparison
correct; it cannot make every future reporting path use one. Nothing in Python
stops a module printing a Sharpe with no baseline beside it, and no layer order
prevents it. That half is mechanical rather than structural, and it is
``tests/architecture/test_baseline_comparison_is_required.py`` — an AST walk
asserting that no type carrying a model result omits the comparison. The bound
is worth naming: the gate sees **declared fields on types**, so a result passed
around as a bare ``Decimal`` is outside what either half can reach.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.baselines import Selection
from qrp.ml.validation.splitters import Split
from qrp.optimization.returns import NetReturnSeries


@dataclass(frozen=True, slots=True)
class BeatMargin:
    """How much better the candidate must be, and on whose authority.

    **No default, and the basis is mandatory.** `skill.md` §6 says complex ML
    must beat the baseline; it does not say by how much, and inventing a number
    here would put a threshold nobody chose into the one place that decides
    whether a model advances. That is the P7.1a pattern —
    :class:`~qrp.optimization.gates.AcceptanceThresholds` refuses a blank basis
    for the same reason.

    **Awaiting a signature.** `GOVERNANCE.md` §9 makes promotion non-delegable,
    so the number a model must clear is the Founder's. Until one is ratified,
    every construction of this type carries whatever basis its caller supplied,
    and no default exists to fall back on.

    Attributes:
        value: The margin the candidate must exceed the baseline by, in the same
            units as the compared statistic.
        basis: Where the number comes from. Non-blank.
    """

    value: Decimal
    basis: str

    def __post_init__(self) -> None:
        """Refuse a margin with no recorded reasoning.

        Raises:
            InvariantViolationError: If the margin is negative or the basis is
                blank. A negative margin would let a candidate that performs
                WORSE than the baseline count as beating it.
        """
        if self.value < 0:
            raise InvariantViolationError(
                f"a beat margin must not be negative; got {self.value}. A "
                f"negative margin lets a candidate that performed worse than "
                f"the baseline count as having beaten it, which inverts the "
                f"condition skill.md 6 states."
            )
        if not self.basis.strip():
            raise InvariantViolationError(
                "a beat margin has no basis. GOVERNANCE.md 9 makes promotion "
                "non-delegable, so the margin a model must clear is the "
                "Founder's decision and must arrive with the reasoning that "
                "produced it. A number with no recorded basis is "
                "indistinguishable from one somebody guessed."
            )


@dataclass(frozen=True, slots=True)
class BaselineComparison:
    """A candidate measured against its baseline, net of cost and out of sample.

    Every field is required. There is no ``in_sample=True``, no ``gross``
    variant and no way to supply one side without the other — the comparison
    `skill.md` §6 asks for is the only comparison this type can express.

    Attributes:
        baseline: The selected baseline, carrying its uncounted-search mark.
        baseline_returns: The baseline's net-of-cost returns on the held-out
            block.
        candidate_returns: The candidate's net-of-cost returns on the same
            block.
        split: The purged, embargoed split both were measured on.
        margin: The Founder's margin.
    """

    baseline: Selection
    baseline_returns: NetReturnSeries
    candidate_returns: NetReturnSeries
    split: Split
    margin: BeatMargin

    def __post_init__(self) -> None:
        """Refuse a comparison whose two sides are not comparable.

        **There is deliberately no minimum-length check here.**
        ``NetReturnSeries`` already refuses fewer than
        :data:`~qrp.optimization.returns.MIN_OBSERVATIONS` values — *"a standard
        deviation at ddof = 1 divides by T - 1, so one observation has no
        dispersion"*. A second check would be an unreachable branch, which is a
        defect class this repository has now found seven times: the guard reads
        as protection and is never executed.

        Raises:
            InvariantViolationError: If the two series differ in length, or if
                they do not match the split's test block. Comparing a candidate
                scored on one period against a baseline scored on another
                produces a plausible margin from an incorrect pairing — the same
                failure :func:`~qrp.optimization.returns.net_of_cost` refuses
                when a gross series does not align with its run.
        """
        baseline_length = len(self.baseline_returns.values)
        candidate_length = len(self.candidate_returns.values)
        if baseline_length != candidate_length:
            raise InvariantViolationError(
                f"the baseline was measured over {baseline_length} periods and "
                f"the candidate over {candidate_length}. A margin computed "
                f"across different periods is a plausible number from an "
                f"incorrect pairing."
            )
        if baseline_length != len(self.split.test):
            raise InvariantViolationError(
                f"the compared series hold {baseline_length} periods and the "
                f"split's test block holds {len(self.split.test)}. The split is "
                f"carried as the evidence that this comparison is "
                f"out-of-sample; one that does not match the series is evidence "
                f"for a different measurement."
            )

    @property
    def baseline_mean(self) -> Decimal:
        """Return the baseline's mean net return over the held-out block.

        Returns:
            The mean.
        """
        values = self.baseline_returns.values
        return sum(values, Decimal(0)) / len(values)

    @property
    def candidate_mean(self) -> Decimal:
        """Return the candidate's mean net return over the held-out block.

        Returns:
            The mean.
        """
        values = self.candidate_returns.values
        return sum(values, Decimal(0)) / len(values)

    @property
    def observed_margin(self) -> Decimal:
        """Return how much the candidate exceeded the baseline by.

        Negative when the candidate did worse, which is a real outcome and not
        an error — `skill.md` §6's condition is a condition, not an expectation.

        Returns:
            The difference in mean net return.
        """
        return self.candidate_mean - self.baseline_mean

    @property
    def beats(self) -> bool:
        """Return whether the candidate cleared the Founder's margin.

        **A property over the evidence, not a field.** There is nothing to set,
        no ``force`` and no ``waive`` — the same shape as
        :attr:`~qrp.optimization.gates.GoNoGo.advances`, and for the same
        reason: a field could be set to ``True`` by a caller who did not like
        the answer.

        Returns:
            ``True`` only if the observed margin strictly exceeds the required
            one.
        """
        return self.observed_margin > self.margin.value

    @property
    def uncounted_fits(self) -> int:
        """Return how many uncounted fits the baseline's own search performed.

        Surfaced here so a reader of the comparison sees the exposure without
        having to reach into the selection. It is not a correction — the search
        is still uncounted — it is the mark travelling as far as the result does.

        Returns:
            The fit count.
        """
        return self.baseline.search.fits


@dataclass(frozen=True, slots=True)
class ComparedResult:
    """A complex model's result, which **cannot exist without its comparison**.

    This is the type `skill.md` §6's condition rests on. A candidate's result is
    not presentable on its own here: there is no constructor that takes returns
    without a baseline, so the omission that §6 forbids cannot be expressed.

    Attributes:
        name: What the candidate is called.
        comparison: Its comparison against the baseline. **Mandatory.**
    """

    name: str
    comparison: BaselineComparison

    def __post_init__(self) -> None:
        """Refuse an unnamed result.

        Raises:
            InvariantViolationError: If the name is blank.
        """
        if not self.name.strip():
            raise InvariantViolationError(
                "a compared result has a blank name. A result nobody can "
                "identify cannot be reproduced or argued with, and it occupies "
                "a row that reads as though something were measured."
            )

    @property
    def advances(self) -> bool:
        """Return whether this result clears its baseline by the required margin.

        Returns:
            Whether the comparison beats the baseline.
        """
        return self.comparison.beats
