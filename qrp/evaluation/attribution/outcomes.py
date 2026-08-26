"""Realised outcomes read against the predictions that anticipated them.

`architecture.md` §21.1 asks, for every prediction: *was direction correct; was
timing correct; ... error decomposition*. This answers those over **supplied**
records. Nothing is persisted and nothing is fitted.

The vertical barrier is not a wrong prediction
-------------------------------------------------

M12.A U1's triple-barrier labelling exists because *"up or down after N bars"*
is the wrong question. A label closed by the **vertical** barrier means the event
did not happen inside the horizon — it is an **absence**, not a small move in
some direction.

So :class:`DirectionVerdict` has a ``NO_EVENT`` member, and the hit rate is
computed over **decided events only** with the ``NO_EVENT`` count travelling
beside it. Scoring a vertical close as an error would be grading a forecaster on
noise, which is the same mistake as labelling one by its sign.

The label arrives structurally, because it cannot arrive by name
------------------------------------------------------------------

`.importlinter` contract 9 forbids ``qrp.evaluation`` from importing ``qrp.ml``,
so :class:`~qrp.ml.labelling.TripleBarrierLabel` is **unreachable from here** —
and contract 8 keeps the reverse edge shut too.
:class:`BarrierOutcomeLike` is therefore a structural view that M12.A's type
already satisfies, proven from ``tests/evaluation/`` where both layers are
visible. That is the seam M12.A U2 used for ``RetirementCriteria``, applied
again rather than re-invented.

**The absence is keyed off the label, not the barrier's spelling.** ``label == 0``
is what M12.A's mapping means by *no event*; the barrier's name is carried for
the report and decides nothing. A test asserts from outside both planes that
``VERTICAL`` is the only barrier that maps to zero, which is what keeps the two
readings of one fact together.

Two facts about one prediction have to agree
-----------------------------------------------

A record carries a binary ``realised`` outcome (what calibration scores) and the
label carries a signed one. On a **decided** event they are the same fact written
twice, so :func:`attribute` refuses a pairing where they disagree — the
consistency check P8.3b's :func:`~qrp.optimization.aligned_returns` established
as the load-bearing part of any join.

Where it stops being valid — `skill.md` Core Axiom 5
------------------------------------------------------

* **A hit rate is meaningless without a payoff ratio.** `skill.md` §13 says so
  outright: expected value is what matters. :attr:`OutcomeSummary.hit_rate` is
  therefore never returned alone — the mean realised return travels with it, and
  neither is a decision.
* **It attributes an outcome to a prediction, not a return to a factor.** The
  Brinson and factor decompositions are :mod:`qrp.analytics`'s, and SHAP, MDA
  and ablation are §19.3's *model* attribution, which needs a model.
* **Timing is measured in bars, not time.** On an information-driven bar series
  two bars are not equal stretches of the clock, so "resolved early" is a
  statement about the series rather than about the calendar.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final, Protocol, runtime_checkable

from qrp.core.exceptions import InvariantViolationError
from qrp.evaluation.records.prediction import (
    EvaluationWindow,
    ResolvedPrediction,
    window_over,
)

#: The forecast that expresses no directional view. A prediction of exactly one
#: half is not a weak long; it is an abstention, and grading it as either
#: direction would credit or blame a view nobody took.
NO_VIEW: Final = Decimal(1) / 2

#: The label value M12.A's triple-barrier mapping gives the **vertical** barrier:
#: the event did not happen inside the horizon. Keyed off here rather than off
#: the barrier's name, because the number is the meaning and the name is the
#: spelling -- and contract 9 puts the enum out of reach anyway.
ABSENT_EVENT_LABEL: Final = 0


@runtime_checkable
class BarrierOutcomeLike(Protocol):
    """A structural view of M12.A's triple-barrier label.

    A :class:`~typing.Protocol` rather than an import, because contract 9
    forbids this package from reaching ``qrp.ml``.
    :class:`~qrp.ml.labelling.TripleBarrierLabel` satisfies it as it stands;
    neither side imports the other, and the conformance is checked where a test
    can see both.
    """

    @property
    def touched(self) -> str:
        """Return which barrier closed the label."""

    @property
    def label(self) -> int:
        """Return ``+1``, ``-1``, or ``0`` for the vertical barrier."""

    @property
    def realised_return(self) -> Decimal:
        """Return the move from the event price to the touch price."""

    @property
    def bars_to_touch(self) -> int:
        """Return how many bars elapsed before a barrier was touched."""


class DirectionVerdict(StrEnum):
    """Whether the prediction's direction matched what happened.

    Four members rather than two, because two of the four cases are not errors:
    a vertical close is an absent event and a forecast of exactly one half is an
    abstention. Collapsing either into ``INCORRECT`` grades a forecaster on
    something it did not claim.
    """

    #: The prediction leaned the way the label went.
    CORRECT = "CORRECT"

    #: It leaned the other way.
    INCORRECT = "INCORRECT"

    #: The vertical barrier closed the label: nothing happened in the horizon.
    NO_EVENT = "NO_EVENT"

    #: The forecast was exactly one half. No direction was claimed.
    NO_VIEW = "NO_VIEW"


@dataclass(frozen=True, slots=True)
class OutcomeAttribution:
    """One prediction, read against the outcome that resolved it.

    Attributes:
        prediction_key: Which prediction.
        strategy_key: Which strategy emitted it.
        probability: The forecast.
        conviction: How far from an abstention the forecast was, scaled to
            ``[0, 1]``. Carried because a wrong call at 0.51 and a wrong call at
            0.99 are different failures, and only one of them sizes a position.
        touched: Which barrier closed the label, carried verbatim for the report.
        label: ``+1``, ``-1`` or ``0``.
        realised_return: What the position actually made.
        bars_to_touch: How long it took.
        verdict: Whether the direction matched.

    Raises:
        InvariantViolationError: If the conviction is outside ``[0, 1]``.
    """

    prediction_key: str
    strategy_key: str
    probability: Decimal
    conviction: Decimal
    touched: str
    label: int
    realised_return: Decimal
    bars_to_touch: int
    verdict: DirectionVerdict

    def __post_init__(self) -> None:
        """Validate the attribution.

        Raises:
            InvariantViolationError: If the conviction is impossible.
        """
        if not Decimal(0) <= self.conviction <= Decimal(1):
            raise InvariantViolationError(
                f"conviction must lie in [0, 1]; got {self.conviction}."
            )

    @property
    def decided(self) -> bool:
        """Return whether this record contributes to a hit rate.

        Returns:
            ``True`` only when a direction was claimed *and* an event occurred.
            An abstention and an absent event are excluded from both the
            numerator and the denominator, because neither is a call that could
            have been right.
        """
        return self.verdict in {DirectionVerdict.CORRECT, DirectionVerdict.INCORRECT}


@dataclass(frozen=True, slots=True)
class OutcomeSummary:
    """What a set of attributions says, with what it does not say attached.

    Attributes:
        attributions: One per prediction, sorted by prediction key.
        window: The period the predictions were made over.

    Raises:
        InvariantViolationError: If empty.
    """

    attributions: tuple[OutcomeAttribution, ...]
    window: EvaluationWindow

    def __post_init__(self) -> None:
        """Refuse a summary over nothing.

        Raises:
            InvariantViolationError: If there are no attributions.
        """
        if not self.attributions:
            raise InvariantViolationError(
                "an outcome summary over no attributions reports no misses, "
                "which reads exactly like a forecaster that never missed."
            )

    @property
    def observations(self) -> int:
        """Return how many predictions were attributed.

        Returns:
            The count, including abstentions and absent events.
        """
        return len(self.attributions)

    @property
    def decided(self) -> tuple[OutcomeAttribution, ...]:
        """Return the attributions a hit rate can be computed over.

        Returns:
            Those where a direction was claimed and an event occurred.
        """
        return tuple(item for item in self.attributions if item.decided)

    @property
    def absent_events(self) -> int:
        """Return how many labels closed on the vertical barrier.

        The number that has to travel with the hit rate. A forecaster whose
        events mostly never happen has a hit rate over a shrinking, and
        increasingly self-selected, subsample.

        Returns:
            The count of ``NO_EVENT`` verdicts.
        """
        return sum(
            1 for item in self.attributions if item.verdict is DirectionVerdict.NO_EVENT
        )

    @property
    def abstentions(self) -> int:
        """Return how many forecasts claimed no direction.

        Returns:
            The count of ``NO_VIEW`` verdicts.
        """
        return sum(
            1 for item in self.attributions if item.verdict is DirectionVerdict.NO_VIEW
        )

    @property
    def hit_rate(self) -> Decimal:
        """Return the share of decided events called correctly.

        **Never read this alone.** `skill.md` §13: *"Win Rate — meaningless
        without payoff ratio (EV is what matters)."* Read it beside
        :attr:`mean_realised_return`, :attr:`decided` and
        :attr:`absent_events`, all of which are on this object for that reason.

        Returns:
            Correct over decided. Zero when nothing was decided — which means
            *no call was tested*, not *every call was wrong*, and
            :attr:`decided` is what says which.
        """
        decided = self.decided
        if not decided:
            return Decimal(0)
        correct = sum(1 for item in decided if item.verdict is DirectionVerdict.CORRECT)
        return Decimal(correct) / Decimal(len(decided))

    @property
    def mean_realised_return(self) -> Decimal:
        """Return the mean realised return across every attributed prediction.

        `skill.md` §13's primary metric, and the one a hit rate is meaningless
        without: a forecaster right 70% of the time on small wins and wrong 30%
        of the time on large losses has an excellent hit rate.

        Returns:
            The mean, over **all** attributions including absent events —
            because a position held to a vertical barrier still made or lost
            something.
        """
        total = sum((item.realised_return for item in self.attributions), Decimal(0))
        return total / Decimal(self.observations)

    @property
    def mean_bars_to_touch(self) -> Decimal:
        """Return how long outcomes took to resolve, in bars.

        Returns:
            The mean over every attribution.
        """
        total = sum(
            (Decimal(item.bars_to_touch) for item in self.attributions), Decimal(0)
        )
        return total / Decimal(self.observations)


def _verdict(probability: Decimal, label: int) -> DirectionVerdict:
    """Return whether a forecast leaned the way its label went.

    Args:
        probability: The forecast.
        label: The triple-barrier label.

    Returns:
        The verdict. An absent event outranks an abstention, because a forecast
        of one half over an event that never happened is doubly untested and the
        absence is the more informative of the two.
    """
    if label == ABSENT_EVENT_LABEL:
        return DirectionVerdict.NO_EVENT
    if probability == NO_VIEW:
        return DirectionVerdict.NO_VIEW
    leaned_up = probability > NO_VIEW
    went_up = label > 0
    return (
        DirectionVerdict.CORRECT if leaned_up == went_up else DirectionVerdict.INCORRECT
    )


def attribute(
    records: tuple[ResolvedPrediction, ...],
    outcomes: Mapping[str, BarrierOutcomeLike],
) -> OutcomeSummary:
    """Read each prediction against the labelled outcome that resolved it.

    Args:
        records: The resolved predictions, already restricted to what was
            knowable — see
            :func:`~qrp.evaluation.records.prediction.resolved_at`.
        outcomes: The labelled outcome per prediction key. Supplied; nothing
            here derives a label, because M12.A's labelling owns that and a
            second derivation would be the ADR-0013 failure shape.

    Returns:
        The summary, sorted by prediction key so two reads produce the identical
        order.

    Raises:
        InvariantViolationError: If the sample is empty, if a prediction has no
            outcome, or if the record's binary outcome contradicts the label on
            a decided event.
    """
    if not records:
        raise InvariantViolationError(
            "no resolved predictions to attribute. A summary over an empty "
            "sample reports no misses, which reads like a forecaster that never "
            "missed."
        )
    unresolved = sorted(
        record.prediction_key
        for record in records
        if record.prediction_key not in outcomes
    )
    if unresolved:
        raise InvariantViolationError(
            f"these predictions have no labelled outcome: {unresolved}. "
            f"Attributing the ones that do resolve would report on a subsample "
            f"selected by whichever outcomes happened to arrive."
        )

    attributions: list[OutcomeAttribution] = []
    for record in sorted(records, key=lambda item: item.prediction_key):
        outcome = outcomes[record.prediction_key]
        verdict = _verdict(record.probability, outcome.label)
        _require_agreement(record, outcome, verdict)
        attributions.append(
            OutcomeAttribution(
                prediction_key=record.prediction_key,
                strategy_key=record.strategy_key,
                probability=record.probability,
                conviction=abs(record.probability - NO_VIEW) * 2,
                touched=str(outcome.touched),
                label=outcome.label,
                realised_return=outcome.realised_return,
                bars_to_touch=outcome.bars_to_touch,
                verdict=verdict,
            )
        )
    return OutcomeSummary(attributions=tuple(attributions), window=window_over(records))


def _require_agreement(
    record: ResolvedPrediction,
    outcome: BarrierOutcomeLike,
    verdict: DirectionVerdict,
) -> None:
    """Refuse a pairing whose two accounts of one event disagree.

    Args:
        record: The prediction and its binary outcome.
        outcome: The labelled outcome.
        verdict: The direction verdict, used to skip the undecided cases.

    Raises:
        InvariantViolationError: If the binary outcome contradicts the label.
    """
    if verdict is DirectionVerdict.NO_EVENT:
        return
    if record.realised != (outcome.label > 0):
        raise InvariantViolationError(
            f"prediction {record.prediction_key!r} records a binary outcome of "
            f"{record.realised} against a label of {outcome.label} "
            f"({outcome.touched}). They are one fact written twice, and a "
            f"calibration figure computed from the first would disagree with an "
            f"attribution computed from the second with nothing saying so."
        )
