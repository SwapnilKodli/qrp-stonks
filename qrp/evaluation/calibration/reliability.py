"""Reliability and the Brier score's Murphy decomposition — `skill.md` §19.4.

Why this is the first unit of M12.B, and not a reporting nicety
-----------------------------------------------------------------

`skill.md` §9's entire case for **fractional Kelly** is that full Kelly assumes
*known* probabilities: *"with estimation error it over-bets catastrophically —
overestimating edge by ~10% can nearly double the recommended bet."* Half-Kelly
is the platform's standing hedge against an estimation error **nobody has ever
measured on it**.

**This is that measurement.** §19.4 puts it plainly: position sizing consumes
probabilities, not classifications, so a model that is 70% accurate and
systematically overconfident will over-bet and court ruin.

It does **not** change the sizing rule and must not try to. ``qrp.risk`` cannot
import this plane (contract 9, both directions), and `skill.md` §9's cap and the
fractional-Kelly ceiling are structural in ``qrp.core.sizing``. What this module
does is tell an operator **how wrong the inputs to that rule have been**. The
rule stays where it is; the evidence about its inputs arrives here.

The decomposition, and the term most implementations drop
------------------------------------------------------------

Murphy (1973), as generalised by Bröcker (2009). Over bins *k* with ``n_k``
observations, mean forecast ``f_k``, observed frequency ``o_k``, and overall
base rate ``o``:

.. code-block:: text

    reliability = (1/N) * sum_k n_k * (f_k - o_k)^2        lower is better
    resolution  = (1/N) * sum_k n_k * (o_k - o)^2          higher is better
    uncertainty = o * (1 - o)                              irreducible

    reliability - resolution + uncertainty  =  the BINNED Brier score

**That is not the raw Brier score, and the difference is not rounding.** The
identity holds for the score you get by replacing every forecast with its bin
mean. The raw score differs by a **within-bin term** — the spread of forecasts
inside each bin, which the binning threw away.

Most implementations quietly report the decomposition as though it summed to the
raw score. This one computes the raw score, derives
:attr:`BrierDecomposition.within_bin` as the remainder, and **carries it**. The
remainder is informative in its own right: it is the size of what the binning
hid, so a large one says the binning is too coarse to describe this forecaster.

Where it stops being valid — `skill.md` Core Axiom 5
------------------------------------------------------

* **The binning is an analytical decision and it changes the picture.** Coarse
  bins hide miscalibration inside them; fine bins put two observations in a bin
  and report a frequency of 0 or 1. :class:`BinEdges` is therefore **configured
  with no default and refuses a blank basis** — a defaulted binning is an
  unstated decision that moves every number below.
* **Sparse bins are unstable, not merely noisy.** A bin holding three
  observations reports a realised frequency from the set {0, 1/3, 2/3, 1}, and
  none of those is an estimate of anything. :attr:`ReliabilityCurve.sparse_bins`
  and the per-bin counts are carried so a reader can see it rather than infer it.
* **Calibration says nothing about discrimination.** A forecaster that emits the
  base rate to every observation is *perfectly calibrated and useless*: its
  reliability is zero and so is its resolution. That is precisely why the
  decomposition exists and why §19.4 calls ECE — which such a model also drives
  to zero — **not a proper scoring rule**. Read reliability beside resolution or
  neither means anything.
* **It is measured over one window, and calibration drifts.** §19.4: calibration
  must be re-checked continuously. Every result here carries its sample size and
  its period for that reason.
* **Nothing here fits a calibrator.** Platt scaling and isotonic regression are
  §19.4's *repairs*; fitting one is a model, it belongs to ``qrp.ml``, and
  §19.4 requires it be fitted under purged CV. Measuring is not repairing.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.evaluation.records.prediction import (
    EvaluationWindow,
    ResolvedPrediction,
    window_over,
)

#: The fewest bins a reliability curve says anything with. **Two.** With one bin
#: every forecast lands in it, so the curve reports one point, the resolution is
#: identically zero, and the diagram has no diagonal to depart from.
MIN_BINS: Final = 2

#: The fewest observations a bin's realised frequency is an estimate over.
#: **Not a filter** -- sparse bins are reported, never dropped. This is the
#: level below which :attr:`ReliabilityCurve.sparse_bins` names them, so a
#: reader sees the instability instead of inferring it from the counts.
SPARSE_BIN_OBSERVATIONS: Final = 10


@dataclass(frozen=True, slots=True)
class BinEdges:
    """Where the probability axis is cut, configured and never defaulted.

    Attributes:
        edges: Ascending cut points spanning ``[0, 1]``, first ``0`` and last
            ``1``. ``n`` edges give ``n - 1`` bins. Each bin is half-open
            ``[lower, upper)`` except the last, which closes at ``1`` so a
            forecast of exactly one has somewhere to go.
        basis: Why these edges. Required and non-blank: the binning changes
            every number the curve reports, so edges that arrived without anyone
            choosing them are an unstated analytical decision.

    Raises:
        InvariantViolationError: If the basis is blank, if there are too few
            bins, if the edges are not strictly ascending, or if they do not
            span ``[0, 1]``.
    """

    edges: tuple[Decimal, ...]
    basis: str

    def __post_init__(self) -> None:
        """Validate the binning.

        Raises:
            InvariantViolationError: If the edges cannot describe a probability
                axis, or the basis is blank.
        """
        if not self.basis.strip():
            raise InvariantViolationError(
                "bin edges need a written basis. The binning is an analytical "
                "decision that moves every figure on the reliability curve and "
                "every term of the Murphy decomposition; edges that arrived "
                "without anyone choosing them are that decision, unstated."
            )
        if len(self.edges) < MIN_BINS + 1:
            raise InvariantViolationError(
                f"a reliability curve needs at least {MIN_BINS} bins, so at "
                f"least {MIN_BINS + 1} edges; got {len(self.edges)}. With one "
                f"bin every forecast lands in it, the resolution is identically "
                f"zero, and the diagram has no diagonal to depart from."
            )
        ascending = all(
            lower < upper
            for lower, upper in zip(self.edges, self.edges[1:], strict=False)
        )
        if not ascending:
            raise InvariantViolationError(
                f"bin edges must be strictly ascending; got {list(self.edges)}. "
                f"A repeated or reversed edge produces an empty or negative-width "
                f"bin, and a forecast would fall into neither or both."
            )
        if self.edges[0] != Decimal(0) or self.edges[-1] != Decimal(1):
            raise InvariantViolationError(
                f"bin edges must span the whole probability axis [0, 1]; got "
                f"{self.edges[0]} to {self.edges[-1]}. A forecast outside the "
                f"binned range would be silently dropped, and a curve computed "
                f"over a subset of its own sample is not a curve over that "
                f"sample."
            )

    @property
    def count(self) -> int:
        """Return how many bins the edges describe.

        Returns:
            One fewer than the number of edges.
        """
        return len(self.edges) - 1

    def index_of(self, probability: Decimal) -> int:
        """Return which bin a forecast falls in.

        Args:
            probability: The forecast, in ``[0, 1]``.

        Returns:
            The bin index. Bins are half-open ``[lower, upper)`` except the
            last, which closes at one.
        """
        for index in range(self.count):
            if probability < self.edges[index + 1]:
                return index
        return self.count - 1


@dataclass(frozen=True, slots=True)
class ReliabilityBin:
    """One bin of the reliability diagram.

    Attributes:
        lower: The bin's lower edge, inclusive.
        upper: Its upper edge — exclusive, except on the last bin.
        count: How many forecasts landed here. **Zero is reported, never
            dropped**: an empty bin is a region the forecaster never visited,
            which a reader is entitled to see.
        mean_predicted: The mean forecast in the bin, or zero when empty.
        realised_frequency: The observed frequency of the positive outcome, or
            zero when empty.

    Raises:
        InvariantViolationError: If the count is negative.
    """

    lower: Decimal
    upper: Decimal
    count: int
    mean_predicted: Decimal
    realised_frequency: Decimal

    def __post_init__(self) -> None:
        """Validate the bin.

        Raises:
            InvariantViolationError: If the count is negative.
        """
        if self.count < 0:
            raise InvariantViolationError(
                f"a bin cannot hold {self.count} observations."
            )

    @property
    def populated(self) -> bool:
        """Return whether anything landed in this bin.

        Returns:
            ``True`` when the count is non-zero.
        """
        return self.count > 0

    @property
    def gap(self) -> Decimal:
        """Return how far this bin sits from the diagonal.

        Positive means over-confident — the forecaster said more than happened,
        which is the direction `skill.md` §9 warns about, because Kelly consumes
        the forecast and over-confidence over-bets.

        Returns:
            ``mean_predicted - realised_frequency``. Zero for an empty bin,
            which means *nothing measured here*, not *perfectly calibrated*.
        """
        return self.mean_predicted - self.realised_frequency


@dataclass(frozen=True, slots=True)
class ReliabilityCurve:
    """A reliability diagram, with everything needed to read it honestly.

    Attributes:
        bins: One entry per bin, in ascending order, **including empty ones**.
        observations: How many forecasts the curve rests on.
        window: The period they were made over.
        edges: The binning, carried because it moves every figure here.

    Raises:
        InvariantViolationError: If the curve covers no observations.
    """

    bins: tuple[ReliabilityBin, ...]
    observations: int
    window: EvaluationWindow
    edges: BinEdges

    def __post_init__(self) -> None:
        """Refuse a curve over nothing.

        Raises:
            InvariantViolationError: If there are no observations.
        """
        if self.observations < 1:
            raise InvariantViolationError(
                "a reliability curve over zero observations reports a perfect "
                "diagonal, because every bin is empty and every gap is zero. "
                "That is indistinguishable from a perfectly calibrated "
                "forecaster and is why it is refused."
            )

    @property
    def populated_bins(self) -> tuple[ReliabilityBin, ...]:
        """Return only the bins something landed in.

        Returns:
            The non-empty bins, in order.
        """
        return tuple(item for item in self.bins if item.populated)

    @property
    def sparse_bins(self) -> tuple[ReliabilityBin, ...]:
        """Return the populated bins too small to estimate a frequency from.

        A bin holding three observations reports a frequency from the set
        ``{0, 1/3, 2/3, 1}``, and none of those is an estimate of anything.

        Returns:
            The populated bins below :data:`SPARSE_BIN_OBSERVATIONS`.
        """
        return tuple(
            item for item in self.populated_bins if item.count < SPARSE_BIN_OBSERVATIONS
        )

    @property
    def largest_gap(self) -> ReliabilityBin:
        """Return the populated bin furthest from the diagonal.

        Returns:
            The bin with the largest absolute gap. Ties resolve to the lower
            bin, so the result does not depend on iteration order.
        """
        return max(self.populated_bins, key=lambda item: abs(item.gap))


@dataclass(frozen=True, slots=True)
class BrierDecomposition:
    """A Brier score split into the three terms that make it readable.

    `skill.md` §13's rule that the number never travels alone, applied to the
    one metric that would otherwise be quoted bare: a single Brier score cannot
    tell a well-calibrated useless forecaster from a poorly-calibrated
    informative one, and the two call for opposite responses.

    Attributes:
        score: The **raw** Brier score, ``mean((p - o)^2)``. Lower is better.
        reliability: Calibration error. Lower is better; zero means every bin
            sits on the diagonal.
        resolution: Sharpness. **Higher** is better; zero means the forecaster
            says the same thing about everything.
        uncertainty: The base rate's own variance, ``o * (1 - o)``. A property
            of the outcomes alone — nothing a forecaster does changes it, so it
            is a floor rather than a score.
        within_bin: **Derived**, never supplied: the part of the raw score the
            binning threw away. See the module docstring.
        observations: How many forecasts the figures rest on.
        window: The period they were made over.
        bins: How many bins the decomposition used.

    Raises:
        InvariantViolationError: If the sample is empty.
    """

    score: Decimal
    reliability: Decimal
    resolution: Decimal
    uncertainty: Decimal
    within_bin: Decimal
    observations: int
    window: EvaluationWindow
    bins: int

    def __post_init__(self) -> None:
        """Refuse a decomposition over nothing.

        Raises:
            InvariantViolationError: If there are no observations.
        """
        if self.observations < 1:
            raise InvariantViolationError(
                "a Brier decomposition over zero observations is not a score of "
                "zero; it is an absent measurement."
            )

    @property
    def binned_score(self) -> Decimal:
        """Return the score the three terms actually decompose.

        Returns:
            ``reliability - resolution + uncertainty``.
        """
        return self.reliability - self.resolution + self.uncertainty

    @property
    def skill_against_base_rate(self) -> Decimal:
        """Return how much better than always emitting the base rate this is.

        The Brier skill score. Positive means the forecaster beat the base rate;
        zero or below means it did not, whatever its calibration looks like.

        Returns:
            ``(uncertainty - score) / uncertainty``, or zero when the outcomes
            never varied — in which case there was no uncertainty to reduce and
            a ratio would divide by it.
        """
        if self.uncertainty == 0:
            return Decimal(0)
        return (self.uncertainty - self.score) / self.uncertainty


def _require_records(records: tuple[ResolvedPrediction, ...]) -> None:
    """Refuse a sample nothing can be measured over.

    Args:
        records: The resolved predictions.

    Raises:
        InvariantViolationError: If empty, or if a prediction key repeats.
    """
    if not records:
        raise InvariantViolationError(
            "no resolved predictions. A calibration measurement over an empty "
            "sample reports a perfect diagonal and a zero Brier score, both of "
            "which read like an excellent forecaster."
        )
    keys = [record.prediction_key for record in records]
    if len(set(keys)) != len(keys):
        raise InvariantViolationError(
            f"these prediction keys repeat: "
            f"{sorted({key for key in keys if keys.count(key) > 1})}. One "
            f"prediction counted twice weights its bin twice, and the "
            f"decomposition would attribute the duplication to the forecaster."
        )


def reliability_curve(
    records: tuple[ResolvedPrediction, ...], edges: BinEdges
) -> ReliabilityCurve:
    """Bin the forecasts and compare each bin's mean against what happened.

    Args:
        records: The resolved predictions.
        edges: The binning. Configured; there is no default.

    Returns:
        The curve, carrying its sample size, its period and its binning.

    Raises:
        InvariantViolationError: If the sample is empty or a key repeats.
    """
    _require_records(records)
    grouped: list[list[ResolvedPrediction]] = [[] for _ in range(edges.count)]
    for record in records:
        grouped[edges.index_of(record.probability)].append(record)

    bins: list[ReliabilityBin] = []
    for index, members in enumerate(grouped):
        count = len(members)
        if count:
            size = Decimal(count)
            predicted = sum((item.probability for item in members), Decimal(0)) / size
            realised = sum((item.outcome for item in members), Decimal(0)) / size
        else:
            predicted = Decimal(0)
            realised = Decimal(0)
        bins.append(
            ReliabilityBin(
                lower=edges.edges[index],
                upper=edges.edges[index + 1],
                count=count,
                mean_predicted=predicted,
                realised_frequency=realised,
            )
        )
    return ReliabilityCurve(
        bins=tuple(bins),
        observations=len(records),
        window=window_over(records),
        edges=edges,
    )


def brier_decomposition(
    records: tuple[ResolvedPrediction, ...], edges: BinEdges
) -> BrierDecomposition:
    """Compute the Brier score and split it the way Murphy (1973) does.

    The raw score is computed directly from the forecasts; the three terms are
    computed from the binned curve; and ``within_bin`` is the remainder, derived
    rather than supplied so the identity cannot be asserted independently of the
    numbers that produce it — the idiom
    :mod:`qrp.analytics.factors` uses for its specific return.

    Args:
        records: The resolved predictions.
        edges: The binning. It moves the three terms and is carried on the
            result for that reason.

    Returns:
        The decomposition, carrying its sample size, period and bin count.

    Raises:
        InvariantViolationError: If the sample is empty or a key repeats.
    """
    curve = reliability_curve(records, edges)
    size = Decimal(len(records))
    base_rate = sum((record.outcome for record in records), Decimal(0)) / size

    raw = (
        sum(
            ((record.probability - record.outcome) ** 2 for record in records),
            Decimal(0),
        )
        / size
    )
    reliability = (
        sum(
            (
                Decimal(item.count)
                * (item.mean_predicted - item.realised_frequency) ** 2
                for item in curve.populated_bins
            ),
            Decimal(0),
        )
        / size
    )
    resolution = (
        sum(
            (
                Decimal(item.count) * (item.realised_frequency - base_rate) ** 2
                for item in curve.populated_bins
            ),
            Decimal(0),
        )
        / size
    )
    uncertainty = base_rate * (Decimal(1) - base_rate)
    return BrierDecomposition(
        score=raw,
        reliability=reliability,
        resolution=resolution,
        uncertainty=uncertainty,
        within_bin=raw - (reliability - resolution + uncertainty),
        observations=len(records),
        window=curve.window,
        bins=edges.count,
    )
