"""Uniqueness weighting and the sequential bootstrap — `skill.md` §6.

The fact both this module and :mod:`qrp.ml.validation.splitters` exist for
------------------------------------------------------------------------------

**Overlapping triple-barrier labels are not IID.** A label spanning bars 10 to 20
and one spanning bars 15 to 25 are driven by the same five bars, so a training set
containing both counts that stretch of the series twice.

P8.2's purged, embargoed CV removes the leak **across** the train/test boundary.
Uniqueness weighting removes the double-counting **within** the training set.
They are different corrections for the same underlying fact, and a pipeline with
one and not the other is half-corrected — which is worse than obviously
uncorrected, because the half that is done makes the pipeline look careful.

The estimator (López de Prado, *Advances in Financial Machine Learning*, ch. 4)
--------------------------------------------------------------------------------

.. code-block:: text

    concurrency[t]        = how many labels span bar t
    uniqueness[i]         = mean over bar t in span i of  1 / concurrency[t]
    weight[i]             = uniqueness[i] / sum(uniqueness)

A label overlapped by nobody has uniqueness 1. A label every bar of which is
shared with two others has uniqueness 1/3. The weights are then a probability
vector over the training set.

Where it stops being valid — `skill.md` Core Axiom 5
------------------------------------------------------

* **It counts overlap, not information.** Two labels sharing no bars can still be
  driven by one event — an earnings release moves a name and its sector peers on
  different bars. Concurrency sees none of that, and reports both as fully
  unique.
* **Concurrency is over bar INDEX, not over calendar time.** On an irregular or
  information-driven bar series (`architecture.md` §6, `skill.md` §7) two bars
  are not equal stretches of time, so equal weight per bar is a modelling choice
  rather than a neutral one.
* **It corrects the count, never the dependence.** Down-weighting an overlapped
  observation stops it being counted twice; it does not make the residuals
  independent, so a standard error computed from these weights is still too
  small.
* **The weights are relative.** They say which observations matter more than
  which others in *this* set. Adding a label changes every weight, so a weight
  quoted without its set is not comparable to another one.
* **They are exact only when the concurrency counts allow it.** ``1/3`` has no
  terminating decimal expansion, so a label overlapped by two others carries the
  decimal context's rounding and the weights sum to one only to within
  :data:`NORMALISATION_TOLERANCE`. This is stated rather than papered over: the
  repository's other identities (P8.3a's gate digests, M12.A's Brinson
  decomposition) are exact because their arithmetic permits it, and claiming the
  same here would be false. Nothing is renormalised to force the sum, because
  giving one weight the residual would distort that label to flatter the total.

The sequential bootstrap, and why it is not the block bootstrap
----------------------------------------------------------------

:class:`SequentialBootstrap` draws **one observation at a time**, and after each
draw the probability of every remaining candidate is recomputed against what has
already been drawn — so a label overlapping the drawn set becomes less likely to
follow it. The distribution therefore changes at every step.

:class:`~qrp.ml.validation.resampling.BlockBootstrap` draws **contiguous blocks
with uniform placement**, and its distribution never changes. Neither can be
expressed as the other, so this is a second algorithm rather than a fork — but
the *deterministic draw primitive* is reused rather than reimplemented:
``resampling._mix``, the SplitMix64 finalizer P8.3b introduced after measuring
that an affine placement capped the distinct-resample count. Still no RNG, no
seed, no call-order dependence; draw ``r`` is the same sequence whenever it is
asked for.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, getcontext
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.labelling import LabelSpan
from qrp.ml.validation.resampling import _mix

#: Multipliers separating the draw index from the step within a draw before the
#: mixing step. Coprime odd numbers, distinct from ``resampling``'s so a draw
#: index here and a resample index there do not walk the same sequence.
_DRAW_STRIDE: Final = 2_246_822_519
_STEP_STRIDE: Final = 374_761_393

#: The resolution of the deterministic uniform. A draw's position in the
#: cumulative weight vector is ``_mix(...) % _UNIFORM_DENOMINATOR`` over the
#: denominator, so this bounds how finely two candidates' probabilities can be
#: told apart. Large enough that the granularity is far below any weight a
#: realistic label set produces.
_UNIFORM_DENOMINATOR: Final = 1 << 32

#: How far the weights may sum from one before it is a defect rather than
#: decimal rounding. Derived, not chosen: each weight is a quotient carrying at
#: most one ulp of the decimal context's precision, so a vector of ``n`` weights
#: can miss by ``n`` ulps. Two digits of headroom are left for the divisions
#: inside the uniqueness mean.
#:
#: A tolerance is used here and nowhere else in this package because ``1/3`` has
#: no terminating decimal expansion -- see the module docstring. A residual
#: LARGER than this is arithmetic that went wrong, not a representation limit.
NORMALISATION_TOLERANCE: Final = Decimal(1).scaleb(-(getcontext().prec - 4))

#: The fewest draws a sequential bootstrap means anything over. **Two.** One
#: draw is one sample, and a distribution over it has no width -- the same
#: refusal :class:`~qrp.ml.validation.resampling.BlockBootstrap` makes.
MIN_DRAWS: Final = 2


def _require_spans(spans: tuple[LabelSpan, ...], sample_size: int) -> None:
    """Refuse spans that cannot be counted against a series.

    Args:
        spans: The label spans.
        sample_size: How many bars the series holds.

    Raises:
        InvariantViolationError: If there are no spans, if the series is empty,
            or if a span runs past the end.
    """
    if not spans:
        raise InvariantViolationError(
            "no label spans were supplied. Uniqueness over an empty set is not "
            "a set of fully unique labels; it is an absent measurement."
        )
    if sample_size < 1:
        raise InvariantViolationError(
            f"a series of {sample_size} bars cannot carry a label span."
        )
    outside = sorted(
        {span.end for span in spans if span.end >= sample_size}
        | {span.start for span in spans if span.start < 0}
    )
    if outside:
        raise InvariantViolationError(
            f"these span endpoints lie outside a {sample_size}-bar series: "
            f"{outside}. A span counted against the wrong series reports "
            f"concurrency for bars that do not exist."
        )


def concurrency(spans: tuple[LabelSpan, ...], sample_size: int) -> tuple[int, ...]:
    """Return how many labels span each bar.

    Args:
        spans: The label spans.
        sample_size: How many bars the series holds.

    Returns:
        One count per bar. Zero for a bar no label touches.

    Raises:
        InvariantViolationError: If the spans cannot be counted against the
            series.
    """
    _require_spans(spans, sample_size)
    counts = [0] * sample_size
    for span in spans:
        for bar in range(span.start, span.end + 1):
            counts[bar] += 1
    return tuple(counts)


def average_uniqueness(
    spans: tuple[LabelSpan, ...], sample_size: int
) -> tuple[Decimal, ...]:
    """Return each label's average uniqueness over the bars it spans.

    Args:
        spans: The label spans.
        sample_size: How many bars the series holds.

    Returns:
        One fraction per label, in ``(0, 1]``. One means nothing overlapped it.

    Raises:
        InvariantViolationError: If the spans cannot be counted against the
            series.
    """
    counts = concurrency(spans, sample_size)
    return tuple(
        sum(
            (
                Decimal(1) / Decimal(counts[bar])
                for bar in range(span.start, span.end + 1)
            ),
            Decimal(0),
        )
        / Decimal(span.length)
        for span in spans
    )


@dataclass(frozen=True, slots=True)
class SampleWeights:
    """Training weights, with the overlap they were derived from.

    Carrying the evidence is the point, as it is for
    :class:`~qrp.ml.validation.resampling.BlockLength`: a weight vector divorced
    from the concurrency that produced it cannot be checked, only believed.

    Attributes:
        weights: One weight per label, in the order the spans were supplied,
            summing to one.
        uniqueness: Each label's average uniqueness before normalisation.
        concurrency: How many labels span each bar of the series.

    Raises:
        InvariantViolationError: If the vectors disagree in length, or if the
            weights miss one by more than :data:`NORMALISATION_TOLERANCE`.
    """

    weights: tuple[Decimal, ...]
    uniqueness: tuple[Decimal, ...]
    concurrency: tuple[int, ...]

    def __post_init__(self) -> None:
        """Validate the shapes and the normalisation.

        Raises:
            InvariantViolationError: If the two per-label vectors disagree, or
                if the weights are not a probability vector.
        """
        if len(self.weights) != len(self.uniqueness):
            raise InvariantViolationError(
                f"{len(self.weights)} weights against {len(self.uniqueness)} "
                f"uniqueness values."
            )
        residual = abs(sum(self.weights, Decimal(0)) - Decimal(1))
        if residual > NORMALISATION_TOLERANCE * len(self.weights):
            raise InvariantViolationError(
                f"the weights sum to {sum(self.weights, Decimal(0))}, missing "
                f"one by {residual}. Decimal rounding accounts for at most "
                f"{NORMALISATION_TOLERANCE * len(self.weights)} over "
                f"{len(self.weights)} weights, so this is arithmetic that went "
                f"wrong rather than a representation limit."
            )

    @property
    def overlapped_bars(self) -> int:
        """Return how many bars carry more than one label.

        Returns:
            The count of bars where the double-counting this module corrects
            actually occurs. Zero means the correction changed nothing, which a
            reader is entitled to know before trusting it.
        """
        return sum(1 for count in self.concurrency if count > 1)


def sample_weights(spans: tuple[LabelSpan, ...], sample_size: int) -> SampleWeights:
    """Return normalised training weights from label overlap.

    Args:
        spans: The label spans.
        sample_size: How many bars the series holds.

    Returns:
        The weights, with the uniqueness and concurrency they came from.

    Raises:
        InvariantViolationError: If the spans cannot be counted against the
            series.
    """
    unique = average_uniqueness(spans, sample_size)
    total = sum(unique, Decimal(0))
    return SampleWeights(
        weights=tuple(value / total for value in unique),
        uniqueness=unique,
        concurrency=concurrency(spans, sample_size),
    )


@dataclass(frozen=True, slots=True)
class SequentialBootstrap:
    """Draws that prefer labels the already-drawn set does not overlap.

    Attributes:
        draws: How many independent draws to produce. At least
            :data:`MIN_DRAWS`.
        size: How many labels each draw holds. Sampling is **with replacement**,
            as the method requires: a label may be drawn twice, and it becomes
            less likely to be after the first time because it now overlaps the
            drawn set completely.

    Raises:
        InvariantViolationError: If either count is degenerate.
    """

    draws: int
    size: int

    def __post_init__(self) -> None:
        """Refuse a degenerate configuration.

        Raises:
            InvariantViolationError: If the counts are too small.
        """
        if self.draws < MIN_DRAWS:
            raise InvariantViolationError(
                f"a sequential bootstrap needs at least {MIN_DRAWS} draws; got "
                f"{self.draws}. One draw is one sample, and a distribution over "
                f"it has no width."
            )
        if self.size < 1:
            raise InvariantViolationError(
                f"each draw must hold at least one label; got {self.size}."
            )

    def indices(
        self, spans: tuple[LabelSpan, ...], sample_size: int
    ) -> tuple[tuple[int, ...], ...]:
        """Return every draw as a tuple of indices into ``spans``.

        Args:
            spans: The label spans.
            sample_size: How many bars the series holds.

        Returns:
            One index tuple per draw, each :attr:`size` long.

        Raises:
            InvariantViolationError: If the spans cannot be counted against the
                series.
        """
        _require_spans(spans, sample_size)
        return tuple(
            self._draw(spans, sample_size, index) for index in range(self.draws)
        )

    def _draw(
        self, spans: tuple[LabelSpan, ...], sample_size: int, draw_index: int
    ) -> tuple[int, ...]:
        """Build one draw.

        At each step the candidate weights are the average uniqueness of every
        label **given what has already been drawn** — the drawn set contributes
        to concurrency, so a label overlapping it is less likely to follow. The
        position in the cumulative weight vector comes from
        :func:`~qrp.ml.validation.resampling._mix`: deterministic, stateless,
        and the same for draw ``d`` whenever it is asked for.

        Args:
            spans: The label spans.
            sample_size: How many bars the series holds.
            draw_index: Which draw this is.

        Returns:
            The drawn label indices.
        """
        drawn: list[int] = []
        occupancy = [0] * sample_size
        for step in range(self.size):
            weights = _conditional_uniqueness(spans, occupancy)
            position = _mix(draw_index * _DRAW_STRIDE + step * _STEP_STRIDE)
            chosen = _inverse_cdf(weights, position % _UNIFORM_DENOMINATOR)
            drawn.append(chosen)
            for bar in range(spans[chosen].start, spans[chosen].end + 1):
                occupancy[bar] += 1
        return tuple(drawn)


def _conditional_uniqueness(
    spans: tuple[LabelSpan, ...], occupancy: list[int]
) -> tuple[Decimal, ...]:
    """Return each candidate's average uniqueness given the drawn set.

    The candidate is counted **in addition to** what has been drawn, so a label
    the drawn set already covers scores ``1/(k+1)`` on those bars rather than
    ``1/k``. That is what makes the second copy of a label less attractive than
    the first.

    Args:
        spans: The label spans.
        occupancy: How many drawn labels currently span each bar.

    Returns:
        One uniqueness per candidate. Every entry is strictly positive, so no
        candidate is ever unreachable.
    """
    return tuple(
        sum(
            (
                Decimal(1) / Decimal(occupancy[bar] + 1)
                for bar in range(span.start, span.end + 1)
            ),
            Decimal(0),
        )
        / Decimal(span.length)
        for span in spans
    )


def _inverse_cdf(weights: tuple[Decimal, ...], position: int) -> int:
    """Return the index the cumulative weight vector places ``position`` in.

    Args:
        weights: Strictly positive, unnormalised.
        position: A deterministic integer in ``[0, _UNIFORM_DENOMINATOR)``.

    Returns:
        The chosen index.

    Note:
        The loop runs over every candidate **but the last**, and the last is
        returned unconditionally. Written that way because ``threshold`` is
        strictly below the total for any ``position`` in range, so a loop over
        *all* candidates would leave a final ``return`` that could never be
        reached -- the unreachable-guard shape this repository has removed five
        times. Here the final return is the last bucket's own branch.
    """
    total = sum(weights, Decimal(0))
    threshold = total * Decimal(position) / Decimal(_UNIFORM_DENOMINATOR)
    running = Decimal(0)
    last = len(weights) - 1
    for index in range(last):
        running += weights[index]
        if running > threshold:
            return index
    return last
