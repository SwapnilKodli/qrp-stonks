"""The sizing invariants, and the paths that must not exist.

`skill.md` §10 makes **Risk of Ruin the master constraint**, and §9 supplies the
two structural ceilings. This module asserts them the way the house asserts
things: the violation is **unconstructible**, and a reflective test over the
public surface keeps it that way rather than a convention.
"""

from __future__ import annotations

import ast
import inspect
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.core import sizing
from qrp.core.exceptions import InvariantViolationError
from qrp.core.sizing import (
    MAX_KELLY_FRACTION,
    MAX_POSITION_FRACTION,
    KellyFraction,
    PositionCap,
    RelativeAllocation,
    VolatilityForecast,
)
from tests.core.conftest import IMMUTABILITY_ERRORS, set_attribute

KNOWN_AT = datetime(2026, 1, 1, tzinfo=UTC)

#: Any word that would name a loosening operation. None may appear on the cap's
#: public surface -- the M5.1 `RetirementCriteria` idiom, where the guarantee is
#: that there is nothing to guard.
WIDENING_WORDS = ("relax", "widen", "loosen", "raise", "increase", "set", "with_")


# --- Kelly: full is unconstructible -----------------------------------------


def test_full_kelly_is_refused() -> None:
    """SV-1. One is above the ceiling, so the type will not hold it."""
    with pytest.raises(InvariantViolationError, match="exceeds the structural"):
        KellyFraction(Decimal("1.0"))


@pytest.mark.parametrize("value", ["0.500001", "0.75", "1.0", "2.0", "10"])
def test_every_fraction_above_one_half_is_refused(value: str) -> None:
    """The ceiling binds everywhere above it, not only at the round numbers.

    Args:
        value: A fraction above one half.
    """
    with pytest.raises(InvariantViolationError):
        KellyFraction(Decimal(value))


@pytest.mark.parametrize("value", ["0", "-0.25", "-1"])
def test_a_non_positive_fraction_is_refused(value: str) -> None:
    """Zero is not a smaller bet; it is a different instruction.

    Args:
        value: A non-positive fraction.
    """
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        KellyFraction(Decimal(value))


def test_there_is_no_full_kelly_constructor() -> None:
    """The structural claim, asserted over the public surface.

    Inspecting the surface rather than the source: a test whose assertion string
    contains the token it asserts absent cannot pass, and this project has made
    that mistake three times (`CLAUDE.md`).
    """
    surface = {name for name, _ in inspect.getmembers(KellyFraction)}
    public = {name for name in surface if not name.startswith("_")}

    assert public == {"half", "quarter", "apply", "value"}, public


def test_the_ceiling_itself_is_reachable_and_is_a_half() -> None:
    """The control. A ceiling nothing can reach would forbid every position."""
    assert KellyFraction.half().value == MAX_KELLY_FRACTION
    assert Decimal("0.5") == MAX_KELLY_FRACTION


def test_a_quarter_is_half_of_a_half() -> None:
    """The two named fractions stand in the relation their names claim."""
    assert KellyFraction.quarter().value * 2 == KellyFraction.half().value


@given(
    edge=st.decimals(min_value=Decimal("0"), max_value=Decimal("4"), places=4),
)
def test_halving_the_fraction_at_most_halves_the_size(edge: Decimal) -> None:
    """Property: a smaller fraction never produces a larger position.

    Args:
        edge: A full-Kelly edge estimate.
    """
    half = KellyFraction.half().apply(edge)
    quarter = KellyFraction.quarter().apply(edge)

    assert quarter <= half
    assert quarter * 2 == half


# --- the cap: tighten-only, and the ceiling is skill.md's ---------------------


def test_a_cap_above_the_ceiling_is_refused() -> None:
    """SV-2. `skill.md` §9's 15-20% band has 20% as its upper bound."""
    with pytest.raises(InvariantViolationError, match="exceeds the structural"):
        PositionCap(Decimal("0.25"))


def test_the_ceiling_itself_is_constructible() -> None:
    """The control, again: a ceiling nothing can reach forbids everything."""
    assert PositionCap(MAX_POSITION_FRACTION).fraction == Decimal("0.20")


@pytest.mark.parametrize("value", ["0", "-0.05"])
def test_a_non_positive_cap_is_refused(value: str) -> None:
    """A zero cap is a kill switch, which is P7.1's and not this type's.

    Args:
        value: A non-positive cap.
    """
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        PositionCap(Decimal(value))


def test_tighten_tightens() -> None:
    """The permitted direction."""
    assert PositionCap(Decimal("0.20")).tighten(Decimal("0.05")).fraction == Decimal(
        "0.05"
    )


@pytest.mark.parametrize("value", ["0.20", "0.15", "0.19999"])
def test_tighten_refuses_every_loosening_or_equal_move(value: str) -> None:
    """SV-2. Widening is refused, and so is standing still.

    Args:
        value: A cap at or above the current one.
    """
    cap = PositionCap(Decimal("0.10"))

    with pytest.raises(InvariantViolationError, match="tighten only tightens"):
        cap.tighten(Decimal(value))


def test_the_cap_has_no_widening_path_at_all() -> None:
    """The structural guarantee: there is no relax method to guard.

    Asserted over the public surface, so a future `widen()` fails here rather
    than being caught by review.
    """
    public = {
        name for name, _ in inspect.getmembers(PositionCap) if not name.startswith("_")
    }

    assert public == {"tighten", "binds", "fraction"}, public
    offenders = [
        name for name in public for word in WIDENING_WORDS if word in name.lower()
    ]
    assert not offenders, offenders


def test_direct_assignment_is_refused() -> None:
    """SV-2. Frozen and slotted, so the field cannot be rebound.

    `CLAUDE.md` records the gotcha: on a frozen+slots dataclass an unknown
    attribute raises ``TypeError`` rather than ``FrozenInstanceError``, so both
    are accepted here rather than asserting the artefact.
    """
    cap = PositionCap(Decimal("0.10"))

    with pytest.raises(IMMUTABILITY_ERRORS):
        set_attribute(cap, "fraction", Decimal("0.20"))


@given(
    start=st.decimals(min_value=Decimal("0.02"), max_value=Decimal("0.20"), places=3),
    step=st.decimals(min_value=Decimal("0.001"), max_value=Decimal("0.15"), places=3),
)
def test_no_sequence_of_tightenings_ever_widens(start: Decimal, step: Decimal) -> None:
    """Property: the cap is monotone non-increasing under its only mutator.

    Args:
        start: An initial cap.
        step: How much to tighten by.
    """
    cap = PositionCap(start)
    target = start - step

    if target <= 0:
        with pytest.raises(InvariantViolationError):
            cap.tighten(target)
        return

    assert cap.tighten(target).fraction < cap.fraction


def test_binds_distinguishes_a_capped_position_from_an_uncapped_one() -> None:
    """A capped position must be recognisable, not silently identical."""
    cap = PositionCap(Decimal("0.10"))

    assert cap.binds(Decimal("0.15"))
    assert not cap.binds(Decimal("0.05"))
    assert not cap.binds(Decimal("0.10"))


# --- the volatility forecast -------------------------------------------------


def test_a_forecast_carries_its_knowability() -> None:
    """The chain feature -> signal -> weight -> size needs every link dated."""
    forecast = VolatilityForecast(Decimal("0.18"), KNOWN_AT)

    assert forecast.available_ts == KNOWN_AT


@pytest.mark.parametrize("value", ["0", "-0.1"])
def test_a_non_positive_forecast_is_refused(value: str) -> None:
    """Zero volatility makes the inverse-vol scale undefined.

    Args:
        value: A non-positive forecast.
    """
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        VolatilityForecast(Decimal(value), KNOWN_AT)


def test_a_naive_timestamp_is_refused() -> None:
    """Knowability without a zone is not knowability."""
    with pytest.raises((InvariantViolationError, ValueError)):
        VolatilityForecast(Decimal("0.18"), datetime(2026, 1, 1))


def test_the_forecast_creates_no_sibling_edge() -> None:
    """Why this type exists at all, asserted rather than only documented.

    Contract 2 makes ``strategies | portfolio | risk`` independent siblings, so
    ``risk`` cannot import ``portfolio`` for a volatility estimate. The forecast
    lives in ``core``, which both already depend on — and it must stay stdlib.
    """
    module = Path(inspect.getfile(sizing)).read_text(encoding="utf-8")
    tree = ast.parse(module)

    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)

    assert imported, "the AST walk found no imports, so this proves nothing"
    forbidden = {
        name
        for name in imported
        if name.split(".")[0] in {"polars", "numpy", "scipy", "sklearn"}
        or name.startswith(("qrp.portfolio", "qrp.risk", "qrp.data"))
    }
    assert not forbidden, (
        f"qrp.core.sizing imports {sorted(forbidden)}. core is stdlib-only by "
        f"contract 1 and by an AST purity scan, and the forecast type exists "
        f"precisely so risk need not reach portfolio for one."
    )


# --- the relative allocation payload -----------------------------------------


def test_a_relative_allocation_carries_weights_and_knowability() -> None:
    """The payload that crosses the sibling boundary without an import."""
    alloc = RelativeAllocation(
        weights={"A": Decimal("0.6"), "B": Decimal("0.4")},
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )

    assert alloc.weights["A"] == Decimal("0.6")
    assert alloc.available_ts == KNOWN_AT


def test_an_empty_allocation_is_refused() -> None:
    """An empty allocation is an absent decision, not a flat book."""
    with pytest.raises(InvariantViolationError, match="at least one instrument"):
        RelativeAllocation(weights={}, asof=KNOWN_AT, available_ts=KNOWN_AT)


@pytest.mark.parametrize("weight", ["0", "-0.3"])
def test_a_non_positive_weight_is_refused(weight: str) -> None:
    """A short is the signal's side, not a negative risk weight.

    Args:
        weight: A non-positive relative weight.
    """
    with pytest.raises(InvariantViolationError, match="non-positive relative weight"):
        RelativeAllocation(
            weights={"A": Decimal("0.5"), "B": Decimal(weight)},
            asof=KNOWN_AT,
            available_ts=KNOWN_AT,
        )


def test_a_naive_allocation_timestamp_is_refused() -> None:
    """Both temporal fields are validated, not just one."""
    with pytest.raises((InvariantViolationError, ValueError)):
        RelativeAllocation(
            weights={"A": Decimal("1")},
            asof=datetime(2026, 1, 1),
            available_ts=KNOWN_AT,
        )


def test_the_allocation_is_not_required_to_sum_to_one() -> None:
    """Normalising here would silently change what the portfolio engine chose.

    Gross-exposure scaling is the caller's business — `qrp.risk` applies the
    volatility target — so this type carries the allocation as produced.
    """
    alloc = RelativeAllocation(
        weights={"A": Decimal("2"), "B": Decimal("3")},
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )

    assert sum(alloc.weights.values()) == Decimal("5")
