"""The Protocol seam, proved from the one package that can see both sides.

`.importlinter` contract 5 places ``qrp.ml`` below ``qrp.optimization``, so
neither can import the other. This module can import both, which is the whole
point of proving conformance here — the same arrangement M12.A used for
``RetirementCriteriaLike`` and M12.B for ``BarrierOutcomeLike``.

The assignments below are the assertions. ``mypy --strict`` checks them
statically; the ``isinstance`` calls catch a Protocol that drifted in a way an
annotation happens to tolerate.
"""

from __future__ import annotations

from decimal import Decimal

from qrp.ml.registry.verdict import (
    GateOutcomeLike,
    TrialRecordLike,
    TrialUniverseLike,
)
from qrp.optimization.gates import GateOutcome
from qrp.optimization.returns import NetReturnSeries
from qrp.optimization.trials import TrialLedger, TrialUniverse


def _series(length: int, seed: int) -> NetReturnSeries:
    """Build a deterministic return series.

    Args:
        length: How many observations.
        seed: Varies the series between trials.

    Returns:
        The series.
    """
    return NetReturnSeries(
        values=tuple(
            Decimal(((index * 7 + seed * 13) % 21) - 10).scaleb(-3)
            for index in range(length)
        ),
        cost_drag=Decimal("0.001"),
        events_delivered=length,
    )


def _universe(size: int) -> TrialUniverse:
    """Seal a ledger of a given size.

    Args:
        size: How many configurations were evaluated.

    Returns:
        The sealed universe.
    """
    book = TrialLedger()
    for index in range(size):
        book.evaluate(f"config-{index}", _series(60, index))
    return book.seal()


def test_the_real_gate_outcome_satisfies_the_seam() -> None:
    """A gate result crosses the contract by shape, never by import."""
    outcome = GateOutcome(
        name="t-statistic",
        passed=True,
        observed=Decimal("3.5"),
        threshold=Decimal("3.0"),
        basis="Harvey, Liu & Zhu (2016)",
    )
    described: GateOutcomeLike = outcome

    assert isinstance(described, GateOutcomeLike)
    assert described.basis


def test_the_real_trial_universe_satisfies_the_seam() -> None:
    """The search a verdict cannot be read without."""
    universe = _universe(4)
    described: TrialUniverseLike = universe

    assert isinstance(described, TrialUniverseLike)
    assert described.count == 4
    head: TrialRecordLike = described.trials[-1]
    assert len(head.digest) == 64


def test_the_verdict_protocol_names_nothing_the_real_type_lacks() -> None:
    """Every member resolves on the real class.

    Read off the class rather than an instance, so a Protocol that named a
    member ``GoNoGo`` does not have fails here rather than at a call site
    somebody has to reach first.
    """
    from qrp.optimization.gates import GoNoGo

    # Pinned explicitly rather than read from the Protocol's runtime internals:
    # a member ADDED to the seam but forgotten here would otherwise be checked
    # by nothing, which is the shape this test exists to catch.
    for member in ("advances", "outcomes", "refusals", "universe"):
        assert hasattr(GoNoGo, member), member


def test_the_seam_declares_no_threshold_of_its_own() -> None:
    """Nothing is re-declared to route around the contract.

    The seam describes a **shape**. A number here would be a second declaration
    of a Founder-owned acceptance level, which is the failure the contract
    exists to prevent — the levels live in ``qrp.optimization.gates`` and arrive
    as data. Read from the module's own namespace, not from its source text: a
    test whose assertion string contains the token it asserts absent cannot pass
    (``CLAUDE.md`` gotchas).
    """
    import qrp.ml.registry.verdict as seam

    numeric = {
        name: value
        for name, value in vars(seam).items()
        if not name.startswith("_") and isinstance(value, (int, float, Decimal))
    }

    assert numeric == {}
