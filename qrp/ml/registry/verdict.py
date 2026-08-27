"""A structural view of P8.3a's Go/No-Go verdict, reachable across a contract.

`.importlinter` contract 5 places ``qrp.ml`` **below** ``qrp.optimization``, so
this package cannot import :class:`qrp.optimization.gates.GoNoGo` by name. The
converse import is equally forbidden. That is the fourth time this platform has
needed a type on the far side of a contract, and it is resolved the same way the
previous three were — ``RiskPort``, ``RetirementCriteriaLike`` and
``BarrierOutcomeLike``: a :class:`~typing.Protocol` here, conformance proved from
the test package where both sides are visible.

**Nothing is re-declared.** No threshold, no gate name, no pass rule. This
describes the shape of a verdict; the verdict itself is produced by
``qrp.optimization`` and arrives as an argument. Re-declaring a rule to route
around a contract is the thing the contract exists to prevent.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol, runtime_checkable


@runtime_checkable
class GateOutcomeLike(Protocol):
    """One validation gate's result, with the number it was measured against."""

    @property
    def name(self) -> str:
        """Return which gate this is."""

    @property
    def passed(self) -> bool:
        """Return whether it cleared."""

    @property
    def observed(self) -> Decimal:
        """Return the measured value."""

    @property
    def threshold(self) -> Decimal:
        """Return the level it was compared to."""

    @property
    def basis(self) -> str:
        """Return where the level comes from."""


@runtime_checkable
class TrialRecordLike(Protocol):
    """One trial in the sealed ledger."""

    @property
    def digest(self) -> str:
        """Return this trial's chained digest."""


@runtime_checkable
class TrialUniverseLike(Protocol):
    """Every trial the study ran — the search a verdict cannot be read without."""

    @property
    def count(self) -> int:
        """Return how many trials were evaluated. Derived, never supplied."""

    @property
    def trials(self) -> tuple[TrialRecordLike, ...]:
        """Return every trial, in evaluation order."""


@runtime_checkable
class ValidationVerdictLike(Protocol):
    """The three-gate verdict, and the search that produced it.

    :attr:`advances` is P8.3a's *all three gates or no advance*. There is no
    partial-pass state to describe here because there is none to describe: the
    type on the other side of the contract cannot represent one.
    """

    @property
    def advances(self) -> bool:
        """Return whether every gate passed."""

    @property
    def outcomes(self) -> tuple[GateOutcomeLike, ...]:
        """Return the three outcomes in report order."""

    @property
    def refusals(self) -> tuple[GateOutcomeLike, ...]:
        """Return the gates that refused, so a report can name them."""

    @property
    def universe(self) -> TrialUniverseLike:
        """Return every trial the study ran."""
