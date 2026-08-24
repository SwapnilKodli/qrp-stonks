"""Backoff: bounded, jittered without an RNG, and only over idempotent work."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from decimal import Decimal
from typing import Final

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.execution import (
    BackoffPolicy,
    RetryableOperation,
    backoff_schedule,
    jitter_fraction_for,
)

POLICY: Final = BackoffPolicy(
    base_delay_ms=100,
    multiplier=Decimal(2),
    maximum_delay_ms=5_000,
    maximum_attempts=6,
    jitter_fraction=Decimal("0.25"),
)


def test_only_idempotent_operations_can_be_named() -> None:
    """The M6.1a pattern: a non-idempotent retry has nothing to name it with."""
    members = {member.value for member in RetryableOperation}

    assert members == {"SUBMIT", "CANCEL", "READ_POSITIONS", "READ_OPEN_ORDERS"}
    for forbidden in ("AMEND", "REPLACE", "TRANSFER", "WITHDRAW", "MODIFY"):
        assert forbidden not in members


def test_the_schedule_grows_and_is_bounded() -> None:
    """Exponential up to a ceiling, and no further."""
    delays = backoff_schedule(POLICY, RetryableOperation.SUBMIT, "a" * 64)

    assert len(delays) == POLICY.maximum_attempts - 1
    assert list(delays) == sorted(delays)
    assert max(delays) <= POLICY.maximum_delay_ms * (1 + float(POLICY.jitter_fraction))


def test_a_one_attempt_policy_schedules_no_retries() -> None:
    """The first attempt is not preceded by a delay."""
    policy = dataclasses.replace(POLICY, maximum_attempts=1)

    assert backoff_schedule(policy, RetryableOperation.CANCEL, "a" * 64) == ()


def test_the_schedule_is_deterministic_across_calls() -> None:
    """No RNG, no seed, no clock — the P8.1c rule applied to jitter."""
    first = backoff_schedule(POLICY, RetryableOperation.SUBMIT, "b" * 64)
    second = backoff_schedule(POLICY, RetryableOperation.SUBMIT, "b" * 64)

    assert first == second


def test_two_orders_stagger_differently() -> None:
    """Which is the only thing jitter is for: not synchronising a reconnect."""
    one = backoff_schedule(POLICY, RetryableOperation.SUBMIT, "a" * 64)
    two = backoff_schedule(POLICY, RetryableOperation.SUBMIT, "c" * 64)

    assert one != two


def test_two_operations_on_one_order_stagger_differently() -> None:
    """A submit retry and a cancel retry on the same order do not collide."""
    submits = backoff_schedule(POLICY, RetryableOperation.SUBMIT, "a" * 64)
    cancels = backoff_schedule(POLICY, RetryableOperation.CANCEL, "a" * 64)

    assert submits != cancels


def test_zero_jitter_gives_the_bare_exponential() -> None:
    """Expressible, and a claim: these callers will never synchronise."""
    policy = dataclasses.replace(POLICY, jitter_fraction=Decimal(0))

    delays = backoff_schedule(policy, RetryableOperation.SUBMIT, "a" * 64)

    assert delays == (100, 200, 400, 800, 1_600)


def test_the_ceiling_clamps_the_tail() -> None:
    """A bounded schedule stays bounded however many attempts it runs."""
    policy = BackoffPolicy(
        base_delay_ms=100,
        multiplier=Decimal(10),
        maximum_delay_ms=1_000,
        maximum_attempts=6,
        jitter_fraction=Decimal(0),
    )

    delays = backoff_schedule(policy, RetryableOperation.SUBMIT, "a" * 64)

    assert delays == (100, 1_000, 1_000, 1_000, 1_000)


def test_a_blank_correlation_is_refused() -> None:
    """A schedule nobody can attribute to an order cannot be reconciled."""
    with pytest.raises(InvariantViolationError, match="needs a correlation"):
        backoff_schedule(POLICY, RetryableOperation.SUBMIT, "   ")


@pytest.mark.parametrize(
    ("field", "value", "match"),
    [
        ("base_delay_ms", 0, "strictly positive"),
        ("multiplier", Decimal(1), "strictly above one"),
        ("maximum_delay_ms", 10, "below the base delay"),
        ("maximum_attempts", 0, "at least one attempt"),
        ("jitter_fraction", Decimal(1), r"\[0, 1\)"),
    ],
)
def test_every_policy_field_is_range_checked(
    field: str, value: object, match: str
) -> None:
    """No field has a default, and none accepts a degenerate value.

    Args:
        field: Which field to break.
        value: The out-of-range value.
        match: The expected refusal.
    """
    # Bound through a permissive alias: `replace` with a computed keyword is
    # untypeable, and silencing the error is forbidden. The runtime refusal is
    # what is under test.
    replace: Callable[..., BackoffPolicy] = dataclasses.replace

    with pytest.raises(InvariantViolationError, match=match):
        replace(POLICY, **{field: value})


def test_the_policy_has_no_defaults() -> None:
    """A retry budget is a decision about how long an outage stays silent."""
    assert all(
        item.default is dataclasses.MISSING
        and item.default_factory is dataclasses.MISSING
        for item in dataclasses.fields(BackoffPolicy)
    )


@given(
    attempt=st.integers(min_value=0, max_value=50),
    correlation=st.text(alphabet="0123456789abcdef", min_size=8, max_size=64),
)
def test_the_jitter_fraction_always_lies_in_the_unit_interval(
    attempt: int, correlation: str
) -> None:
    """It scales a delay, so it must never exceed one.

    Args:
        attempt: Which attempt.
        correlation: What is being retried.
    """
    fraction = jitter_fraction_for(RetryableOperation.SUBMIT, correlation, attempt)

    assert Decimal(0) <= fraction < Decimal(1)


@given(correlations=st.integers(min_value=50, max_value=400))
def test_the_jitter_does_not_collapse_across_orders(correlations: int) -> None:
    """**Measured, not constructed** — P8.3b's bootstrap defect in one line.

    A derivation that looks varied and is not passes every structural check
    while its output space quietly collapses. So the distinct fraction count is
    compared against the input count.

    Args:
        correlations: How many distinct orders to derive for.
    """
    fractions = {
        jitter_fraction_for(RetryableOperation.SUBMIT, f"order-{index:08d}", 0)
        for index in range(correlations)
    }

    assert len(fractions) == correlations
