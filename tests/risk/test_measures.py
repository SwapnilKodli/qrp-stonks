"""Coherence, demonstrated rather than cited.

The centrepiece is :func:`test_var_violates_sub_additivity_on_a_constructed_book`,
which builds a portfolio whose VaR **exceeds the sum of its parts' VaRs** and
prints both numbers. `skill.md` §10 asserts VaR is incoherent; this suite makes
the assertion falsifiable in this codebase rather than accepting it on authority.
"""

from __future__ import annotations

import operator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.risk.measures import (
    CoherentRiskMeasure,
    ConditionalValueAtRisk,
    ConfidenceLevel,
    Diagnostic,
    LossSample,
    ValueAtRisk,
    tail_count,
)

KNOWN_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
NINETY_FIVE: Final = ConfidenceLevel(Decimal("0.95"))

#: Scenario count for the counterexample. Chosen so the 4% default probability
#: and the 5% tail are both exactly representable in whole scenarios.
SCENARIOS: Final = 10_000

#: Loss on default, in arbitrary units.
FACE: Final = Decimal(100)


def _defaultable_bond(first: int, last: int) -> LossSample:
    """Build a bond that defaults in a contiguous block of scenarios.

    Args:
        first: Index of the first defaulting scenario.
        last: One past the last defaulting scenario.

    Returns:
        The loss sample: ``FACE`` in the defaulting scenarios, zero elsewhere.
    """
    return LossSample(
        losses=tuple(
            FACE if first <= index < last else Decimal(0) for index in range(SCENARIOS)
        ),
        available_ts=KNOWN_AT,
    )


def test_var_violates_sub_additivity_on_a_constructed_book() -> None:
    """VaR of a two-bond book EXCEEDS the sum of the two bonds' VaRs.

    The classical construction: two bonds, each defaulting with probability 4%,
    in disjoint scenarios. At 95% confidence each bond's individual VaR is
    **zero**, because 4% of the mass sits inside the 5% that VaR ignores. Held
    together, 8% of scenarios contain a default, so the portfolio's VaR is the
    full face amount.

    ``VaR(A + B) = 100 > 0 = VaR(A) + VaR(B)``. Diversification made the measure
    worse, which is exactly the incoherence `skill.md` §10 names.
    """
    bond_a = _defaultable_bond(0, 400)
    bond_b = _defaultable_bond(400, 800)
    book = bond_a.combined(bond_b)

    var = ValueAtRisk(NINETY_FIVE)
    var_a = var.report(bond_a).value
    var_b = var.report(bond_b).value
    var_book = var.report(book).value

    assert var_a == Decimal(0)
    assert var_b == Decimal(0)
    assert var_book == FACE
    assert var_book > var_a + var_b


def test_cvar_is_sub_additive_on_the_same_book() -> None:
    """CVaR holds sub-additivity on the portfolio that breaks VaR.

    Same two bonds, same scenarios. CVaR averages the worst 5% instead of reading
    its boundary, so each bond's 400 defaults are visible in its own measure and
    the portfolio's measure cannot exceed their sum.
    """
    bond_a = _defaultable_bond(0, 400)
    bond_b = _defaultable_bond(400, 800)
    book = bond_a.combined(bond_b)

    cvar = ConditionalValueAtRisk(NINETY_FIVE)
    cvar_a = cvar.evaluate(bond_a)
    cvar_b = cvar.evaluate(bond_b)
    cvar_book = cvar.evaluate(book)

    assert cvar_book <= cvar_a + cvar_b


@settings(max_examples=200, deadline=None)
@given(
    first=st.lists(st.integers(min_value=0, max_value=50), min_size=1, max_size=40),
    second=st.lists(st.integers(min_value=0, max_value=50), min_size=1, max_size=40),
    level=st.sampled_from(["0.9", "0.95", "0.975", "0.99"]),
)
def test_cvar_is_sub_additive_for_arbitrary_samples(
    first: list[int], second: list[int], level: str
) -> None:
    """Sub-additivity is a property of CVaR, not of one constructed example.

    Args:
        first: Losses for the first book.
        second: Losses for the second book.
        level: The confidence level.
    """
    size = min(len(first), len(second))
    sample_a = LossSample(
        losses=tuple(Decimal(value) for value in first[:size]), available_ts=KNOWN_AT
    )
    sample_b = LossSample(
        losses=tuple(Decimal(value) for value in second[:size]), available_ts=KNOWN_AT
    )
    measure = ConditionalValueAtRisk(ConfidenceLevel(Decimal(level)))

    combined = measure.evaluate(sample_a.combined(sample_b))
    parts = measure.evaluate(sample_a) + measure.evaluate(sample_b)

    assert combined <= parts


def test_cvar_is_never_below_var_on_the_same_sample() -> None:
    """The tail mean is at least the tail boundary, always.

    The gap between them is the tail severity VaR discards, and it is why §9.2
    reports VaR and binds on CVaR.
    """
    sample = LossSample(
        losses=tuple(Decimal(index) for index in range(1000)), available_ts=KNOWN_AT
    )
    level = ConfidenceLevel(Decimal("0.99"))

    assert (
        ConditionalValueAtRisk(level).evaluate(sample)
        >= ValueAtRisk(level).report(sample).value
    )


def test_value_at_risk_is_not_a_coherent_measure() -> None:
    """VaR is not, and cannot be treated as, a coherent measure."""
    assert not issubclass(ValueAtRisk, CoherentRiskMeasure)
    assert not isinstance(ValueAtRisk(NINETY_FIVE), CoherentRiskMeasure)


def test_value_at_risk_has_no_evaluate_at_all() -> None:
    """The coherent interface's method is absent from VaR, not overridden to raise.

    An overridden method that raises is still a method: it appears in the
    surface, it type-checks at a call site, and it can be caught. Absence cannot.
    """
    assert not hasattr(ValueAtRisk(NINETY_FIVE), "evaluate")
    assert "evaluate" not in dir(ValueAtRisk)


def test_a_diagnostic_supports_no_arithmetic() -> None:
    """A reported reading cannot be added, compared or scaled into a limit."""
    reading = ValueAtRisk(NINETY_FIVE).report(
        LossSample(losses=(Decimal(1),), available_ts=KNOWN_AT)
    )

    assert isinstance(reading, Diagnostic)
    # `operator.add` rather than the `+` spelling: the point is that the runtime
    # refuses, and writing the operator inline would need a `type: ignore` that
    # contributing.md 13 forbids.
    with pytest.raises(TypeError):
        operator.add(reading, reading)
    # Ordering: `dataclass` emits comparison dunders only under `order=True`,
    # which this one does not ask for. `hasattr` cannot express that -- every
    # object inherits `object.__lt__`, which returns NotImplemented -- so the
    # claim is read off the class dictionaries: nothing in the MRO below
    # `object` defines one.
    defined = {name for cls in Diagnostic.__mro__[:-1] for name in vars(cls)}
    assert "__lt__" not in defined
    assert "__add__" not in defined


def test_a_diagnostic_must_say_why_it_does_not_bind() -> None:
    """A blank rationale is refused."""
    with pytest.raises(InvariantViolationError, match="why it does not bind"):
        Diagnostic(label="VaR", value=Decimal(1), rationale="   ")


@pytest.mark.parametrize("level", ["0", "1", "-0.5", "1.5"])
def test_a_confidence_level_outside_the_open_unit_interval_is_refused(
    level: str,
) -> None:
    """Zero and one are both degenerate and both refused.

    Args:
        level: The rejected level.
    """
    with pytest.raises(InvariantViolationError, match="strictly inside"):
        ConfidenceLevel(Decimal(level))


def test_an_empty_loss_sample_is_refused() -> None:
    """No scenarios is an unmeasured book, not a riskless one."""
    with pytest.raises(InvariantViolationError, match="at least one scenario"):
        LossSample(losses=(), available_ts=KNOWN_AT)


def test_a_naive_timestamp_is_refused() -> None:
    """Knowability requires UTC, as everywhere else on the platform."""
    with pytest.raises((InvariantViolationError, ValueError)):
        LossSample(losses=(Decimal(1),), available_ts=datetime(2026, 1, 1))


def test_combining_samples_of_different_lengths_is_refused() -> None:
    """Position i must denote the same state of the world in both samples."""
    short = LossSample(losses=(Decimal(1),), available_ts=KNOWN_AT)
    long = LossSample(losses=(Decimal(1), Decimal(2)), available_ts=KNOWN_AT)

    with pytest.raises(InvariantViolationError, match="same state of the world"):
        short.combined(long)


def test_combining_carries_the_later_availability() -> None:
    """The knowability chain continues through the combination."""
    early = LossSample(losses=(Decimal(1),), available_ts=KNOWN_AT)
    late = LossSample(
        losses=(Decimal(1),), available_ts=datetime(2026, 6, 1, tzinfo=UTC)
    )

    assert early.combined(late).available_ts == late.available_ts


def test_the_tail_is_rounded_up_never_down() -> None:
    """Rounding the tail down would discard the worst observations."""
    assert tail_count(1000, ConfidenceLevel(Decimal("0.999"))) == 1
    assert tail_count(1000, ConfidenceLevel(Decimal("0.9995"))) == 1
    assert tail_count(1000, ConfidenceLevel(Decimal("0.95"))) == 50
    assert tail_count(3, ConfidenceLevel(Decimal("0.9"))) == 1


def test_a_zero_scenario_tail_is_refused() -> None:
    """A tail averaging nothing would report any book as riskless."""
    sample = LossSample(losses=(Decimal(1),), available_ts=KNOWN_AT)

    with pytest.raises(InvariantViolationError, match="at least one scenario"):
        sample.worst(0)


def test_the_labels_carry_the_level() -> None:
    """A reading without its confidence level is not interpretable."""
    assert ConditionalValueAtRisk(NINETY_FIVE).label == "CVaR@0.95"
    assert ValueAtRisk(NINETY_FIVE).label == "VaR@0.95"


def test_tail_probability_is_the_complement() -> None:
    """The tail mass is one minus the level."""
    assert NINETY_FIVE.tail_probability == Decimal("0.05")
