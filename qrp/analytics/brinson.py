"""Brinson-style allocation/selection attribution — `skill.md` §19.3.

§19.3 asks for *"Brinson-style allocation/selection decomposition adapted to
systematic books"*. This is that decomposition, and the adaptation is the part
worth reading.

The decomposition
-----------------

Brinson-Hood-Beebower (1986), per segment *i*:

.. code-block:: text

    allocation_i  = (w_p,i - w_b,i) * (R_b,i - R_b)
    selection_i   =  w_b,i         * (R_p,i - R_b,i)
    interaction_i = (w_p,i - w_b,i) * (R_p,i - R_b,i)

and their three sums add to the active return ``R_p - R_b`` **exactly**, in
Decimal, with no tolerance. :class:`BrinsonAttribution` refuses to exist
otherwise, because a decomposition whose parts do not add up to the whole is
three numbers that look like an explanation.

Where it stops being valid — `skill.md` Core Axiom 5
------------------------------------------------------

* **The identity is conditional, and the condition is not decorative.** Both
  weight vectors must sum to one — the derivation needs ``sum(w_p) = sum(w_b)``
  and nothing else, and one is where the *return* identity lands. Negative
  weights are fine: a 130/30 book nets to one and decomposes correctly. A
  **market-neutral** book nets to roughly zero and does not, and running Brinson
  over one produces three components that quietly fail to reconstruct the active
  return. :class:`SegmentedBook` therefore **refuses** weights that do not sum
  to one, and says why, rather than returning a decomposition that is wrong in a
  way nobody would notice. Re-expressing a market-neutral book against a
  long-only benchmark is a modelling decision with a stated basis, not a
  preprocessing step, so it stays the caller's.
* **The benchmark is a choice, and it is the whole answer.** Allocation measures
  a weighting decision *against something*. Change the benchmark and every
  number here changes while the book does not. :attr:`SegmentedBook.basis` is
  required and non-blank for that reason.
* **Interaction is reported separately.** Folding it into selection is the
  common silent choice, and it flatters selection whenever over-weighting and
  out-performing coincide — which is exactly when a systematic book is working,
  so the flattery is not random.
* **Segments where the book held nothing contribute zero selection**, however
  right the view was, because selection is weighted at *benchmark* weights.
  BHB, not Brinson-Fachler: allocation here is measured against the total
  benchmark return, so a segment that beat the benchmark while the whole
  benchmark fell still scores positive allocation for being over-weight.
* **It is one period.** Chain-linking multi-period Brinson is a further choice
  with several incompatible conventions, and this module does not make it.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.optimization import PanelMetric

#: The fewest segments an allocation decision can be measured over. **Two.**
#: With one segment the portfolio weight and the benchmark weight are both one,
#: so allocation and interaction are identically zero and the decomposition
#: reports that the weighting decision contributed nothing -- about a decision
#: that was never available to make.
MIN_SEGMENTS = 2


@dataclass(frozen=True, slots=True)
class Segment:
    """One bucket of the book, beside its benchmark counterpart.

    Attributes:
        name: What the bucket is — a sector, a strategy, an instrument.
        portfolio_weight: The book's weight in it over the period.
        benchmark_weight: The benchmark's weight in it over the period.
        portfolio_return: The book's return within it, net of cost.
        benchmark_return: The benchmark's return within it.

    Raises:
        InvariantViolationError: If the name is blank.
    """

    name: str
    portfolio_weight: Decimal
    benchmark_weight: Decimal
    portfolio_return: Decimal
    benchmark_return: Decimal

    def __post_init__(self) -> None:
        """Refuse an unnamed segment.

        Raises:
            InvariantViolationError: If the name is blank.
        """
        if not self.name.strip():
            raise InvariantViolationError(
                "an attribution segment needs a name. A contribution nobody can "
                "attribute to a bucket is a number, not an attribution."
            )


@dataclass(frozen=True, slots=True)
class SegmentedBook:
    """A book and its benchmark, cut the same way, over one period.

    Attributes:
        segments: The buckets. At least :data:`MIN_SEGMENTS` of them.
        basis: **Which benchmark, and why it is the right one.** Required and
            non-blank: allocation measures a weighting decision against
            something, and changing the something changes every number in the
            decomposition while the book stays exactly as it was.
        asof: The end of the period being attributed. UTC.

    Raises:
        InvariantViolationError: If there are too few segments, if a name
            repeats, if the basis is blank, or if either weight vector does not
            sum to exactly one.
    """

    segments: tuple[Segment, ...]
    basis: str
    asof: Timestamp

    def __post_init__(self) -> None:
        """Refuse a book Brinson's identity does not hold over.

        Raises:
            InvariantViolationError: If the shape or the weights are invalid.
        """
        require_utc(self.asof, "asof")
        if not self.basis.strip():
            raise InvariantViolationError(
                "an attribution needs a stated benchmark basis. Allocation "
                "measures a weighting decision AGAINST something; change the "
                "something and every number moves while the book does not. A "
                "decomposition whose benchmark nobody wrote down cannot be "
                "argued with, only believed."
            )
        if len(self.segments) < MIN_SEGMENTS:
            raise InvariantViolationError(
                f"a Brinson decomposition needs at least {MIN_SEGMENTS} "
                f"segments; got {len(self.segments)}. With one segment both "
                f"weights are one, so allocation and interaction are identically "
                f"zero -- the decomposition would report that the weighting "
                f"decision contributed nothing, about a decision nobody could "
                f"have made."
            )
        names = [segment.name for segment in self.segments]
        if len(set(names)) != len(names):
            raise InvariantViolationError(
                f"the book repeats a segment name: "
                f"{sorted({name for name in names if names.count(name) > 1})}. "
                f"Two buckets under one name cannot be matched to the "
                f"benchmark's."
            )
        for side, total in (
            ("portfolio", self.portfolio_weight),
            ("benchmark", self.benchmark_weight),
        ):
            if total != Decimal(1):
                raise InvariantViolationError(
                    f"the {side} weights sum to {total}, not 1. Brinson's "
                    f"identity -- allocation + selection + interaction = active "
                    f"return -- holds only when both vectors sum to one. "
                    f"Negative weights are fine and a 130/30 book nets to one; "
                    f"a market-neutral book nets to about zero and a levered one "
                    f"to more, and running the decomposition over either yields "
                    f"three components that quietly fail to reconstruct the "
                    f"active return. Re-expressing such a book against this "
                    f"benchmark is a modelling decision with a stated basis, not "
                    f"a preprocessing step, so it is the caller's."
                )

    @property
    def portfolio_weight(self) -> Decimal:
        """Return the book's total weight.

        Returns:
            The sum of the portfolio weights.
        """
        return sum((segment.portfolio_weight for segment in self.segments), Decimal(0))

    @property
    def benchmark_weight(self) -> Decimal:
        """Return the benchmark's total weight.

        Returns:
            The sum of the benchmark weights.
        """
        return sum((segment.benchmark_weight for segment in self.segments), Decimal(0))

    @property
    def portfolio_return(self) -> Decimal:
        """Return the book's return over the period.

        Returns:
            The weight-weighted sum of the segment returns.
        """
        return sum(
            (
                segment.portfolio_weight * segment.portfolio_return
                for segment in self.segments
            ),
            Decimal(0),
        )

    @property
    def benchmark_return(self) -> Decimal:
        """Return the benchmark's return over the period.

        Returns:
            The weight-weighted sum of the benchmark's segment returns.
        """
        return sum(
            (
                segment.benchmark_weight * segment.benchmark_return
                for segment in self.segments
            ),
            Decimal(0),
        )


@dataclass(frozen=True, slots=True)
class SegmentContribution:
    """What one segment contributed, split three ways.

    Attributes:
        name: The segment.
        allocation: What the weighting decision contributed.
        selection: What the within-segment decision contributed.
        interaction: The cross term, reported rather than absorbed.
    """

    name: str
    allocation: Decimal
    selection: Decimal
    interaction: Decimal

    @property
    def total(self) -> Decimal:
        """Return this segment's whole contribution.

        Returns:
            The sum of the three components.
        """
        return self.allocation + self.selection + self.interaction


@dataclass(frozen=True, slots=True)
class BrinsonAttribution:
    """One period's active return, decomposed — and it must add up.

    Attributes:
        allocation: The weighting decision, summed over segments.
        selection: The within-segment decision, summed over segments.
        interaction: The cross term, summed over segments.
        active_return: ``R_p - R_b``.
        per_segment: The same split, per segment, so a drawdown can be traced
            to a bucket rather than only to a component.
        basis: The benchmark basis, carried from the book.
        asof: The end of the period. UTC.

    Raises:
        InvariantViolationError: If the three components do not sum **exactly**
            to the active return.
    """

    allocation: Decimal
    selection: Decimal
    interaction: Decimal
    active_return: Decimal
    per_segment: tuple[SegmentContribution, ...]
    basis: str
    asof: Timestamp

    def __post_init__(self) -> None:
        """Refuse a decomposition whose parts do not reconstruct the whole.

        Exact, not within a tolerance: every arithmetic step here is Decimal,
        so an inexact sum is a defect in the decomposition rather than floating
        point.

        Raises:
            InvariantViolationError: If the identity does not hold.
        """
        recomposed = self.allocation + self.selection + self.interaction
        if recomposed != self.active_return:
            raise InvariantViolationError(
                f"the decomposition does not reconstruct the active return: "
                f"allocation {self.allocation} + selection {self.selection} + "
                f"interaction {self.interaction} = {recomposed}, but the active "
                f"return is {self.active_return}. Three components that do not "
                f"add up to the whole are not an explanation of it."
            )

    def panel(self) -> tuple[PanelMetric, ...]:
        """Render the decomposition as `skill.md` §13 panel metrics.

        Returned as :class:`~qrp.optimization.PanelMetric` rather than a local
        type so that a report can render an attribution and a Monte-Carlo panel
        through one path, and so that every figure carries a blind spot by
        construction.

        Returns:
            One metric per component, each with what it does not see.
        """
        return (
            PanelMetric(
                name="brinson-allocation",
                value=self.allocation,
                blind_spot=(
                    f"measured against a benchmark somebody chose: {self.basis} "
                    f"Change the benchmark and this number moves while the book "
                    f"does not. BHB, so allocation is scored against the TOTAL "
                    f"benchmark return -- an over-weight segment that fell less "
                    f"than the benchmark still scores positive."
                ),
            ),
            PanelMetric(
                name="brinson-selection",
                value=self.selection,
                blind_spot=(
                    "weighted at BENCHMARK weights, so a segment the book held "
                    "nothing in contributes zero however right the view was. It "
                    "also says nothing about why the within-segment return "
                    "differed -- skill.md 19.3's factor decomposition is the "
                    "instrument for that."
                ),
            ),
            PanelMetric(
                name="brinson-interaction",
                value=self.interaction,
                blind_spot=(
                    "reported separately rather than folded into selection. "
                    "Folding it in is the common silent choice and it flatters "
                    "selection whenever over-weighting and out-performing "
                    "coincide -- which is when a systematic book is working, so "
                    "the flattery is not random."
                ),
            ),
            PanelMetric(
                name="brinson-active-return",
                value=self.active_return,
                blind_spot=(
                    "one period, not chain-linked. Multi-period Brinson has "
                    "several incompatible linking conventions and this module "
                    "makes none of them; summing these across periods is not one "
                    "of them either."
                ),
            ),
        )


def brinson_attribution(book: SegmentedBook) -> BrinsonAttribution:
    """Decompose one period's active return into allocation, selection and cross.

    Args:
        book: The book and its benchmark, cut the same way.

    Returns:
        The decomposition, whose components are checked to sum exactly to the
        active return.
    """
    benchmark_total = book.benchmark_return
    contributions = tuple(
        SegmentContribution(
            name=segment.name,
            allocation=(segment.portfolio_weight - segment.benchmark_weight)
            * (segment.benchmark_return - benchmark_total),
            selection=segment.benchmark_weight
            * (segment.portfolio_return - segment.benchmark_return),
            interaction=(segment.portfolio_weight - segment.benchmark_weight)
            * (segment.portfolio_return - segment.benchmark_return),
        )
        for segment in book.segments
    )
    return BrinsonAttribution(
        allocation=sum((item.allocation for item in contributions), Decimal(0)),
        selection=sum((item.selection for item in contributions), Decimal(0)),
        interaction=sum((item.interaction for item in contributions), Decimal(0)),
        active_return=book.portfolio_return - benchmark_total,
        per_segment=contributions,
        basis=book.basis,
        asof=book.asof,
    )
