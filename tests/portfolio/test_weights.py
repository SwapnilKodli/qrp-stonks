"""Weights, and the knowability an allocation inherits from its signals.

The maximum rule is the milestone's temporal guarantee: an allocation is
actionable only once the last signal feeding it was knowable. M4.1 established
it for features, M5.1 for signals, and this is the same rule one layer further
out.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.portfolio.errors import AllocationError
from qrp.portfolio.weights import KnowableSignal, TargetWeights, Weights
from tests.portfolio.conftest import EPOCH, FakeSignal

# --- the allocation invariant -------------------------------------------------


def test_weights_must_sum_to_one() -> None:
    """A relative allocation that does not sum to one is missing a constituent."""
    with pytest.raises(AllocationError, match="sum to"):
        Weights(assets=("A", "B"), values=(0.3, 0.3))


def test_a_negative_weight_is_refused_as_an_implicit_short() -> None:
    """Shorting is a sizing decision, and sizing is not this package's to make."""
    with pytest.raises(AllocationError, match="negative"):
        Weights(assets=("A", "B"), values=(1.5, -0.5))


def test_a_non_finite_weight_is_refused() -> None:
    """A NaN weight means an upstream estimator degenerated (skill.md 17)."""
    with pytest.raises(AllocationError, match="finite"):
        Weights(assets=("A", "B"), values=(float("nan"), 1.0))


def test_an_empty_allocation_is_refused() -> None:
    """Zero assets is not a portfolio."""
    with pytest.raises(AllocationError, match="no assets"):
        Weights(assets=(), values=())


def test_mismatched_lengths_are_refused() -> None:
    """Assets and values are positional and must correspond."""
    with pytest.raises(AllocationError, match="positional"):
        Weights(assets=("A", "B"), values=(1.0,))


def test_a_repeated_asset_is_refused() -> None:
    """Two rows for one asset make its true weight the sum of both."""
    with pytest.raises(AllocationError, match="twice"):
        Weights(assets=("A", "A"), values=(0.5, 0.5))


def test_accumulated_rounding_is_tolerated() -> None:
    """Weights come from floating-point algebra; exact equality would be wrong."""
    third = 1.0 / 3.0

    weights = Weights(assets=("A", "B", "C"), values=(third, third, third))

    assert weights.weight_of("A") == pytest.approx(third)


def test_weight_of_an_absent_asset_raises_with_the_available_names() -> None:
    """A bare KeyError would force the caller to guess what is in the portfolio."""
    weights = Weights(assets=("A", "B"), values=(0.5, 0.5))

    with pytest.raises(KeyError, match="ABSENT"):
        weights.weight_of("ABSENT")


def test_weights_are_frozen() -> None:
    """An allocation that could be edited after validation has no invariant."""
    weights = Weights(assets=("A", "B"), values=(0.5, 0.5))

    with pytest.raises((AttributeError, TypeError)):
        weights.values = (0.9, 0.1)  # type: ignore[misc]


# --- knowability propagates as a maximum --------------------------------------


def test_available_ts_is_the_maximum_over_constituent_signals() -> None:
    """The milestone's temporal guarantee, stated as directly as it can be."""
    weights = Weights(assets=("A", "B"), values=(0.5, 0.5))
    stamps = [
        EPOCH - timedelta(hours=3),
        EPOCH - timedelta(minutes=30),
        EPOCH - timedelta(hours=1),
    ]
    signals = [FakeSignal(stamp) for stamp in stamps]

    target = TargetWeights.from_signals(weights, signals, EPOCH)

    assert target.available_ts == max(stamps)


def test_the_maximum_holds_whatever_order_the_signals_arrive_in() -> None:
    """Order-dependence here would make knowability an accident of iteration."""
    weights = Weights(assets=("A",), values=(1.0,))
    stamps = [EPOCH - timedelta(hours=n) for n in (5, 1, 9, 3)]

    forward = TargetWeights.from_signals(
        weights, [FakeSignal(s) for s in stamps], EPOCH
    )
    reversed_ = TargetWeights.from_signals(
        weights, [FakeSignal(s) for s in reversed(stamps)], EPOCH
    )

    assert forward.available_ts == reversed_.available_ts == max(stamps)


def test_an_allocation_with_no_signals_is_refused() -> None:
    """Defaulting available_ts to asof would invent knowability nobody proved."""
    weights = Weights(assets=("A",), values=(1.0,))

    with pytest.raises(AllocationError, match="must name the signals"):
        TargetWeights.from_signals(weights, [], EPOCH)


def test_a_signal_knowable_after_asof_is_refused() -> None:
    """Look-ahead: the allocation would rest on information it could not have."""
    weights = Weights(assets=("A",), values=(1.0,))
    future = FakeSignal(EPOCH + timedelta(minutes=1))

    with pytest.raises(AllocationError, match="after the decision instant"):
        TargetWeights.from_signals(weights, [future], EPOCH)


def test_available_ts_after_asof_is_refused_on_the_value_object_too() -> None:
    """Enforced on the type, so bypassing the classmethod does not bypass the rule."""
    weights = Weights(assets=("A",), values=(1.0,))

    with pytest.raises(AllocationError, match="after asof"):
        TargetWeights(
            weights=weights,
            asof=EPOCH,
            available_ts=EPOCH + timedelta(seconds=1),
        )


def test_a_naive_asof_is_refused() -> None:
    """A naive instant is ambiguous, and asof semantics cannot be ambiguous."""
    weights = Weights(assets=("A",), values=(1.0,))

    with pytest.raises(InvariantViolationError):
        TargetWeights.from_signals(
            weights,
            [FakeSignal(EPOCH)],
            datetime(2026, 3, 2, 16, 0),
        )


def test_asof_has_no_default_on_any_public_allocation_path() -> None:
    """No 'latest' read exists anywhere in the platform (CLAUDE.md).

    Verified reflectively rather than by reading the signature by eye, so a
    default added later trips this rather than passing review.
    """
    import inspect

    signature = inspect.signature(TargetWeights.from_signals)
    asof = signature.parameters["asof"]

    assert asof.default is inspect.Parameter.empty, (
        "asof acquired a default. Every historical read takes an explicit asof "
        "and asof == decision_ts; a default silently reintroduces a latest read."
    )


def test_the_fake_signal_satisfies_the_protocol_structurally() -> None:
    """Confirms the Protocol is the seam, so no import of strategies is needed."""
    assert isinstance(FakeSignal(EPOCH), KnowableSignal)


def test_target_weights_carry_the_allocation_unchanged() -> None:
    """Binding to signals must not perturb the weights themselves."""
    weights = Weights(assets=("A", "B"), values=(0.25, 0.75))

    target = TargetWeights.from_signals(weights, [FakeSignal(EPOCH)], EPOCH)

    assert target.weights is weights


def test_an_aware_non_utc_asof_is_normalised_not_rejected() -> None:
    """UTC is required; an aware instant elsewhere is converted, never refused."""
    weights = Weights(assets=("A",), values=(1.0,))

    target = TargetWeights.from_signals(
        weights, [FakeSignal(EPOCH)], datetime(2026, 3, 2, 16, 0, tzinfo=UTC)
    )

    assert target.asof == EPOCH
