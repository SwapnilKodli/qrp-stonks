"""Property and unit tests for exact monetary arithmetic.

Property-based testing is mandatory for ``core`` (CONTRIBUTING.md 17). ``Money``
is where it earns its keep: an arithmetic defect here does not crash, it quietly
mis-values every position for as long as it goes unnoticed (skill.md 17).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from decimal import Decimal
from typing import cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.core.exceptions import (
    CurrencyMismatchError,
    FloatPrecisionError,
    InvariantViolationError,
)
from qrp.core.money import ROUNDING_MODE, Currency, Money
from tests.core.conftest import (
    IMMUTABILITY_ERRORS,
    MONEY_AMOUNTS,
    SCALARS,
    set_attribute,
    usd,
)


@given(a=MONEY_AMOUNTS, b=MONEY_AMOUNTS)
def test_addition_is_commutative(a: Decimal, b: Decimal) -> None:
    """``x + y`` equals ``y + x`` for any two amounts in one currency."""
    x = Money(amount=a, currency=Currency.USD)
    y = Money(amount=b, currency=Currency.USD)
    assert x + y == y + x


@given(a=MONEY_AMOUNTS, b=MONEY_AMOUNTS, c=MONEY_AMOUNTS)
def test_addition_is_associative(a: Decimal, b: Decimal, c: Decimal) -> None:
    """Grouping does not affect a sum, so aggregation order cannot change a total."""
    x = Money(amount=a, currency=Currency.USD)
    y = Money(amount=b, currency=Currency.USD)
    z = Money(amount=c, currency=Currency.USD)
    assert (x + y) + z == x + (y + z)


@given(a=MONEY_AMOUNTS)
def test_zero_is_the_additive_identity(a: Decimal) -> None:
    """Adding zero returns an equal amount."""
    x = Money(amount=a, currency=Currency.USD)
    assert x + Money.zero(Currency.USD) == x


@given(a=MONEY_AMOUNTS)
def test_self_subtraction_yields_zero(a: Decimal) -> None:
    """``x - x`` is zero in the same currency."""
    x = Money(amount=a, currency=Currency.USD)
    assert x - x == Money.zero(Currency.USD)


@given(a=MONEY_AMOUNTS, b=MONEY_AMOUNTS, k=SCALARS)
def test_scalar_multiplication_distributes_over_addition(
    a: Decimal, b: Decimal, k: int
) -> None:
    """``(x + y) * k`` equals ``x * k + y * k``."""
    x = Money(amount=a, currency=Currency.USD)
    y = Money(amount=b, currency=Currency.USD)
    assert (x + y) * k == x * k + y * k


@given(a=MONEY_AMOUNTS)
def test_str_round_trips_through_of(a: Decimal) -> None:
    """``str`` output parses back to an equal amount."""
    x = Money(amount=a, currency=Currency.USD)
    rendered, code = str(x).split(" ")
    assert Money.of(rendered, Currency(code)) == x


@given(a=MONEY_AMOUNTS)
def test_negation_is_an_involution(a: Decimal) -> None:
    """Negating twice returns the original amount."""
    x = Money(amount=a, currency=Currency.USD)
    negated = -x
    assert -negated == x


# --- Float rejection --------------------------------------------------------


@given(value=st.floats(allow_nan=True, allow_infinity=True))
def test_every_float_is_rejected(value: float) -> None:
    """No float Hypothesis can generate may enter ``Money``.

    Binary floating point cannot represent decimal currency exactly, so accepting
    one would preserve the caller's error while appearing to fix it.
    """
    with pytest.raises(FloatPrecisionError):
        Money.of(cast("Decimal", value), Currency.USD)


@pytest.mark.parametrize(
    "value", [0.0, -0.0, 1.5, -1.5, math.inf, -math.inf, math.nan, 1e308]
)
def test_named_float_edge_cases_are_rejected(value: float) -> None:
    """The float forms most likely to be argued as harmless are still rejected."""
    with pytest.raises(FloatPrecisionError):
        Money(amount=cast("Decimal", value), currency=Currency.USD)


def test_bool_is_rejected_rather_than_coerced() -> None:
    """``bool`` subclasses ``int`` and would otherwise become 0 or 1 units."""
    with pytest.raises(InvariantViolationError, match="bool"):
        Money.of(cast("Decimal", True), Currency.USD)


@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("Infinity")])
def test_non_finite_decimals_are_rejected(value: Decimal) -> None:
    """Infinity and NaN have no monetary meaning even as exact decimals."""
    with pytest.raises(FloatPrecisionError):
        Money(amount=value, currency=Currency.USD)


def test_unparseable_string_is_rejected() -> None:
    """A string that is not a decimal literal raises rather than silently zeroing."""
    with pytest.raises(InvariantViolationError):
        Money.of("not-a-number", Currency.USD)


def test_unsupported_type_is_rejected() -> None:
    """An unsupported amount type raises."""
    with pytest.raises(InvariantViolationError):
        Money.of(cast("Decimal", []), Currency.USD)


def test_non_currency_is_rejected() -> None:
    """A bare string currency code is not a ``Currency``."""
    with pytest.raises(InvariantViolationError, match="Currency"):
        Money(amount=Decimal(1), currency=cast("Currency", "USD"))


# --- Currency safety --------------------------------------------------------


_CROSS_CURRENCY_OPERATIONS: list[Callable[[Money, Money], object]] = [
    lambda x, y: x + y,
    lambda x, y: x - y,
    lambda x, y: x < y,
    lambda x, y: x <= y,
    lambda x, y: x > y,
    lambda x, y: x >= y,
]


@pytest.mark.parametrize("operation", _CROSS_CURRENCY_OPERATIONS)
def test_cross_currency_operations_raise(
    operation: Callable[[Money, Money], object],
) -> None:
    """Combining currencies without an explicit rate is always an error."""
    dollars = Money.of("10", Currency.USD)
    euros = Money.of("10", Currency.EUR)
    with pytest.raises(CurrencyMismatchError):
        operation(dollars, euros)


@given(a=MONEY_AMOUNTS, b=MONEY_AMOUNTS)
def test_ordering_agrees_with_the_underlying_decimals(a: Decimal, b: Decimal) -> None:
    """Within a currency, every comparison delegates to exact decimal ordering."""
    x = Money(amount=a, currency=Currency.USD)
    y = Money(amount=b, currency=Currency.USD)
    assert (x < y) is (a < b)
    assert (x <= y) is (a <= b)
    assert (x > y) is (a > b)
    assert (x >= y) is (a >= b)


@given(a=MONEY_AMOUNTS)
def test_absolute_value_is_never_negative(a: Decimal) -> None:
    """``abs`` returns a non-negative amount in the same currency."""
    x = Money(amount=a, currency=Currency.USD)
    assert abs(x) >= Money.zero(Currency.USD)
    assert abs(x).currency is Currency.USD


def test_cross_currency_equality_is_false_not_an_error() -> None:
    """Equality across currencies is ``False``; only ordering is an error.

    Raising on ``==`` would break dict and set membership for mixed-currency
    collections, which is a legitimate thing to hold.
    """
    assert Money.of("10", Currency.USD) != Money.of("10", Currency.EUR)


# --- Rounding and quantisation ----------------------------------------------


def test_rounding_mode_is_banker_s_rounding() -> None:
    """The rounding policy is explicit, not inherited from ambient context."""
    assert ROUNDING_MODE == "ROUND_HALF_EVEN"


@pytest.mark.parametrize(
    ("amount", "expected"),
    [("2.005", "2.00"), ("2.015", "2.02"), ("2.025", "2.02"), ("2.035", "2.04")],
)
def test_quantize_rounds_half_to_even(amount: str, expected: str) -> None:
    """Half-way values round to the nearest even minor unit, not always up.

    Always-up rounding introduces a directional bias across many settlements
    rather than noise that cancels.
    """
    assert usd(amount).quantize() == usd(expected)


def test_quantize_respects_currencies_without_minor_units() -> None:
    """JPY has no minor unit, so quantisation is to whole yen."""
    yen = Money.of("1234.56", Currency.JPY)
    assert yen.quantize() == Money.of("1235", Currency.JPY)


def test_arithmetic_does_not_quantize_implicitly() -> None:
    """Sub-minor-unit precision survives arithmetic until ``quantize`` is called."""
    total = usd("0.005") + usd("0.004")
    assert total == usd("0.009")
    assert total.quantize() == usd("0.01")


@given(a=MONEY_AMOUNTS, k=st.integers(min_value=1, max_value=1000))
def test_division_then_multiplication_recovers_the_amount(a: Decimal, k: int) -> None:
    """``(x / k) * k`` returns to ``x`` within the working precision.

    Division is the one operation that can be inexact — a third of a dollar has no
    finite decimal form — so this pins the error to the rounding boundary rather
    than asserting exact equality it cannot have.
    """
    x = Money(amount=a, currency=Currency.USD)
    recovered = (x / k) * k
    assert abs(recovered - x) <= usd("0.0000000001")


def test_division_halves_an_amount_exactly() -> None:
    """An exactly representable division is exact."""
    assert usd("10") / 4 == usd("2.5")


def test_division_by_zero_raises() -> None:
    """Dividing money by zero is an error, not infinity."""
    with pytest.raises(InvariantViolationError, match="zero"):
        usd("10") / 0


def test_division_rejects_float_divisor() -> None:
    """A float divisor would reintroduce binary error."""
    with pytest.raises(FloatPrecisionError):
        usd("10") / cast("Decimal", 2.0)


def test_multiplication_rejects_float_factor() -> None:
    """A float factor would reintroduce binary error."""
    with pytest.raises(FloatPrecisionError):
        usd("10") * cast("Decimal", 2.0)


# --- Immutability -----------------------------------------------------------


def test_money_rejects_attribute_assignment() -> None:
    """Frozen: an amount cannot be changed after construction."""
    amount = usd("10")
    with pytest.raises(AttributeError):
        set_attribute(amount, "amount", Decimal(99))


def test_money_rejects_attribute_injection() -> None:
    """Slotted: no new attribute can be attached."""
    amount = usd("10")
    with pytest.raises(IMMUTABILITY_ERRORS):
        set_attribute(amount, "sneaky", "value")
    assert not hasattr(amount, "sneaky")


def test_money_has_no_float_conversion() -> None:
    """No ``__float__``: lossy conversion is never implicit."""
    assert not hasattr(usd("10"), "__float__")
