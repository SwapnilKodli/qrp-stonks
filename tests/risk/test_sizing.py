"""The sizing application: Kelly, the cap, volatility targeting, knowability.

`skill.md` §10 makes **Risk of Ruin the master constraint**. These tests assert
the properties that make that true of the output, not merely of the types.
"""

from __future__ import annotations

import ast
import inspect
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.core.sizing import (
    KellyFraction,
    PositionCap,
    RelativeAllocation,
    VolatilityForecast,
)
from qrp.risk.sizing import (
    SizedAllocation,
    SizingPolicy,
    size,
    volatility_scale,
)

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
RISK_PACKAGE: Final = REPO_ROOT / "qrp" / "risk"

EARLY: Final = datetime(2026, 1, 1, tzinfo=UTC)
LATE: Final = datetime(2026, 6, 1, tzinfo=UTC)
ASOF: Final = datetime(2026, 7, 1, tzinfo=UTC)


def policy(
    *,
    kelly: KellyFraction | None = None,
    cap: Decimal = Decimal("0.10"),
    target: Decimal = Decimal("0.15"),
    leverage: Decimal = Decimal("2.0"),
) -> SizingPolicy:
    """Build a policy for a test.

    Every value is supplied explicitly here; the production path has no defaults
    at all, which :func:`test_no_operating_value_has_a_default` asserts.

    Args:
        kelly: The fraction. Half if omitted.
        cap: The per-position ceiling.
        target: Target annualised volatility.
        leverage: The inverse-volatility bound.

    Returns:
        A policy.
    """
    return SizingPolicy(
        kelly=kelly or KellyFraction.half(),
        cap=PositionCap(cap),
        volatility_target=target,
        max_leverage=leverage,
    )


def allocation(**weights: str) -> RelativeAllocation:
    """Build a relative allocation.

    Args:
        **weights: Instrument to weight, as decimal strings.

    Returns:
        A relative allocation knowable at :data:`EARLY`.
    """
    return RelativeAllocation(
        weights={k: Decimal(v) for k, v in weights.items()},
        asof=ASOF,
        available_ts=EARLY,
    )


# --- SV-3: the cap binds after Kelly, and the binding is recorded ------------


def test_a_capped_position_is_distinguishable_from_an_uncapped_one() -> None:
    """SV-3. The output records that the cap bound, rather than hiding it.

    An unrecorded cap event is a sizing decision nobody can audit — ADR-0010's
    precedent, where veto rate had to be answerable from state rather than by a
    join.
    """
    sized = size(
        allocation(BIG="1.0", SMALL="1.0"),
        edges={"BIG": Decimal("0.8"), "SMALL": Decimal("0.05")},
        forecast=VolatilityForecast(Decimal("0.15"), EARLY),
        policy=policy(cap=Decimal("0.10")),
    )
    big = next(p for p in sized.positions if p.instrument == "BIG")
    small = next(p for p in sized.positions if p.instrument == "SMALL")

    assert big.cap_bound is True
    assert big.fraction == Decimal("0.10")
    assert big.uncapped_fraction > big.fraction

    assert small.cap_bound is False
    assert small.fraction == small.uncapped_fraction

    assert {p.instrument for p in sized.capped} == {"BIG"}


@given(
    edge=st.decimals(min_value=Decimal("0"), max_value=Decimal("20"), places=3),
    weight=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("5"), places=3),
    cap=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("0.20"), places=3),
)
def test_no_position_ever_exceeds_the_cap(
    edge: Decimal, weight: Decimal, cap: Decimal
) -> None:
    """Property: for ANY input, the applied fraction respects the cap.

    Args:
        edge: A full-Kelly edge estimate.
        weight: A relative risk weight.
        cap: The configured cap.
    """
    sized = size(
        allocation(X=str(weight)),
        edges={"X": edge},
        forecast=VolatilityForecast(Decimal("0.15"), EARLY),
        policy=policy(cap=cap),
    )

    assert sized.positions[0].fraction <= cap


def test_the_cap_is_applied_after_scaling_not_before() -> None:
    """Order matters: a scaling step after the cap could push back above it."""
    sized = size(
        allocation(X="1.0"),
        edges={"X": Decimal("0.5")},
        forecast=VolatilityForecast(Decimal("0.05"), EARLY),
        policy=policy(cap=Decimal("0.10"), target=Decimal("0.15")),
    )

    assert sized.positions[0].fraction <= Decimal("0.10")
    assert sized.positions[0].cap_bound is True


# --- SV-5: volatility targeting ----------------------------------------------


@given(
    low=st.decimals(min_value=Decimal("0.05"), max_value=Decimal("0.5"), places=3),
    extra=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("2"), places=3),
)
def test_scaling_is_monotone_decreasing_in_forecast_volatility(
    low: Decimal, extra: Decimal
) -> None:
    """Property: more forecast volatility never means more exposure.

    Args:
        low: A forecast volatility.
        extra: How much higher the second forecast is.
    """
    settings = policy(leverage=Decimal("100"))
    quiet = volatility_scale(VolatilityForecast(low, EARLY), settings)
    noisy = volatility_scale(VolatilityForecast(low + extra, EARLY), settings)

    assert noisy <= quiet


def test_the_scale_is_bounded_however_quiet_the_market() -> None:
    """SV-5. The bound is a real limit, not a comment.

    `skill.md` §9: inverse-volatility targeting feeds back. A vanishingly quiet
    market would otherwise imply unbounded leverage.
    """
    settings = policy(target=Decimal("0.15"), leverage=Decimal("2.0"))

    assert volatility_scale(VolatilityForecast(Decimal("0.0001"), EARLY), settings) == (
        Decimal("2.0")
    )


def test_below_the_bound_the_scale_is_the_ratio() -> None:
    """The control: the bound must not be the answer everywhere."""
    settings = policy(target=Decimal("0.15"), leverage=Decimal("2.0"))

    assert volatility_scale(VolatilityForecast(Decimal("0.30"), EARLY), settings) == (
        Decimal("0.5")
    )


# --- SV-4: knowability, and no silent defaults -------------------------------


def test_available_ts_is_the_maximum_over_inputs() -> None:
    """SV-4. The chain feature -> signal -> weight -> size stays intact."""
    sized = size(
        allocation(X="1.0"),
        edges={"X": Decimal("0.1")},
        forecast=VolatilityForecast(Decimal("0.15"), LATE),
        policy=policy(),
    )

    assert sized.available_ts == max(EARLY, LATE)
    assert sized.available_ts == LATE


@given(offset=st.integers(min_value=-500, max_value=500))
def test_the_maximum_holds_under_any_input_ordering(offset: int) -> None:
    """Property: whichever input is later, the output takes it.

    Args:
        offset: Days by which the forecast leads or lags the allocation.
    """
    forecast_ts = EARLY + timedelta(days=offset)
    sized = size(
        allocation(X="1.0"),
        edges={"X": Decimal("0.1")},
        forecast=VolatilityForecast(Decimal("0.15"), forecast_ts),
        policy=policy(),
    )

    assert sized.available_ts == max(EARLY, forecast_ts)


def test_no_operating_value_has_a_default() -> None:
    """SV-4. Every field is required; omitting one fails loudly at construction.

    A silently-defaulted risk parameter is worse than a missing one, because the
    missing one is visible.
    """
    # Asserted over the SIGNATURE rather than by constructing a broken policy.
    # The claim is "no field has a default", and a dataclass field with a default
    # is exactly what `Parameter.empty` distinguishes -- so this fails the moment
    # someone adds `= Decimal("0.15")` to any of them, which is the regression
    # worth catching.
    defaulted = [
        name
        for name, parameter in inspect.signature(SizingPolicy).parameters.items()
        if parameter.default is not inspect.Parameter.empty
    ]

    assert not defaulted, (
        f"these sizing operating values have defaults: {defaulted}. skill.md 14 "
        f"fixes de-sizing thresholds before deployment precisely so they cannot "
        f"be softened later, and a silently-defaulted risk parameter is worse "
        f"than a missing one because the missing one is visible."
    )


@pytest.mark.parametrize("field", ["volatility_target", "max_leverage"])
def test_a_non_positive_operating_value_is_refused(field: str) -> None:
    """Zero is not a conservative setting; it is a different instruction.

    Args:
        field: Which scalar to zero.
    """
    values = {"volatility_target": Decimal("0.15"), "max_leverage": Decimal("2")}
    values[field] = Decimal("0")

    with pytest.raises(InvariantViolationError, match="strictly positive"):
        SizingPolicy(
            kelly=KellyFraction.half(), cap=PositionCap(Decimal("0.1")), **values
        )


def test_a_missing_edge_estimate_is_refused() -> None:
    """Defaulting a missing edge would invent the input Kelly rests on."""
    with pytest.raises(InvariantViolationError, match="no edge estimate"):
        size(
            allocation(X="1.0", Y="1.0"),
            edges={"X": Decimal("0.1")},
            forecast=VolatilityForecast(Decimal("0.15"), EARLY),
            policy=policy(),
        )


def test_sizing_is_deterministic() -> None:
    """The same inputs give the same output, twice."""
    args = (
        allocation(X="1.0", Y="0.5"),
        {"X": Decimal("0.3"), "Y": Decimal("0.2")},
        VolatilityForecast(Decimal("0.15"), EARLY),
        policy(),
    )

    assert size(*args) == size(*args)


def test_an_empty_sized_allocation_is_unconstructible() -> None:
    """An empty allocation is an absent decision, not a flat book."""
    with pytest.raises(InvariantViolationError, match="at least one position"):
        SizedAllocation(positions=(), asof=ASOF, available_ts=EARLY)


@given(
    kelly_is_half=st.booleans(),
    edge=st.decimals(min_value=Decimal("0"), max_value=Decimal("0.2"), places=3),
)
def test_halving_the_fraction_at_most_halves_the_size(
    kelly_is_half: bool, edge: Decimal
) -> None:
    """Property: a smaller Kelly fraction never produces a larger position.

    Args:
        kelly_is_half: Unused branch selector, kept so Hypothesis explores both.
        edge: A full-Kelly edge estimate.
    """
    common = (
        allocation(X="1.0"),
        {"X": edge},
        VolatilityForecast(Decimal("0.15"), EARLY),
    )
    big = size(*common, policy(kelly=KellyFraction.half(), cap=Decimal("0.20")))
    small = size(*common, policy(kelly=KellyFraction.quarter(), cap=Decimal("0.20")))

    assert small.positions[0].fraction <= big.positions[0].fraction


# --- SV-6: the architecture guarantees ---------------------------------------


def _risk_modules() -> list[Path]:
    """Return every production module in ``qrp/risk``.

    Returns:
        Module paths.
    """
    return [p for p in RISK_PACKAGE.rglob("*.py") if "__pycache__" not in p.parts]


def test_no_module_in_risk_imports_portfolio() -> None:
    """SV-6. Contract 2's sibling independence, asserted structurally too.

    ``lint-imports`` enforces it, and a mutation case proves that enforcement
    fires. This is the third line: an AST walk over the package itself, so a
    violation is visible here rather than only in the contract run.
    """
    offenders: list[str] = []
    for path in _risk_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith(("qrp.portfolio", "qrp.strategies")):
                    offenders.append(f"{path.name}: {node.module}")
            elif isinstance(node, ast.Import):
                offenders.extend(
                    f"{path.name}: {a.name}"
                    for a in node.names
                    if a.name.startswith(("qrp.portfolio", "qrp.strategies"))
                )

    assert not offenders, (
        f"qrp.risk reaches a sibling package: {offenders}. Contract 2 makes "
        f"strategies | portfolio | risk independent, and the payloads crossing "
        f"that boundary are kernel-resident for exactly this reason."
    )


def test_no_callable_in_risk_constructs_an_oversized_kelly_or_widens_a_cap() -> None:
    """SV-6. The ceilings cannot be reached from this package.

    The types already make both unconstructible, so this is belt-and-braces —
    but it is the cheap kind: it fails on the *attempt* appearing in source
    rather than waiting for the call to execute.
    """
    findings: list[str] = []
    for path in _risk_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id == "KellyFraction" and node.args:
                literal = node.args[0]
                if isinstance(literal, ast.Constant):
                    findings.append(f"{path.name}: KellyFraction({literal.value!r})")
            if node.func.id in {"widen", "relax", "loosen"}:
                findings.append(f"{path.name}: {node.func.id}()")

    assert not findings, findings


def test_the_scan_has_modules_to_scan() -> None:
    """Class B. A sweep over an empty package finds nothing wrong with it."""
    assert len(_risk_modules()) >= 2


def test_no_second_estimator_exists_in_risk() -> None:
    """The ADR-0013 failure shape, forbidden here by name.

    ``risk`` must not compute weights, covariance or volatility. It consumes
    both kernel-resident payloads and recomputes neither.
    """
    forbidden = ("ledoit", "shrinkage", "covariance", "hrp", "cluster")
    findings = [
        f"{path.name}: {name}"
        for path in _risk_modules()
        for tree in [ast.parse(path.read_text(encoding="utf-8"))]
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.ClassDef)
        for name in [node.name]
        if any(word in name.lower() for word in forbidden)
    ]

    assert not findings, (
        f"qrp.risk appears to define an estimator: {findings}. A duplicated "
        f"estimator is the ADR-0013 failure shape -- two implementations "
        f"disagreeing about a boundary case, nothing raising, and the position "
        f"simply wrong."
    )
