"""Exact monetary arithmetic for the domain kernel.

``Money`` is a frozen, slotted value object over :class:`decimal.Decimal`. It
never accepts a :class:`float`, and it never combines currencies implicitly.

Why floats are rejected rather than converted. Binary floating point cannot
represent most decimal fractions exactly: ``0.1 + 0.2 != 0.3``. Accepting a float
and converting it would preserve the error already made by the caller while
appearing to fix it. Rejecting at the boundary keeps the defect where it can be
found. This is enforced at runtime with ``isinstance``, not by annotation alone,
because annotations are not checked at runtime and much of the platform's input
arrives from untyped adapter code (skill.md 17: a silent bug loses money slowly
and invisibly).
"""

from __future__ import annotations

import decimal
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

from qrp.core.exceptions import (
    CurrencyMismatchError,
    FloatPrecisionError,
    InvariantViolationError,
)

# Banker's rounding. Chosen because ROUND_HALF_UP introduces a systematic upward
# bias when many half-way values are aggregated, which over a long series of
# settlements is a directional error rather than noise. ROUND_HALF_EVEN is the
# IEEE 754 default rounding mode and the decimal module's own default.
ROUNDING_MODE: Final = decimal.ROUND_HALF_EVEN

# Decimal128 significand width (IEEE 754-2008). Wide enough that addition and
# subtraction of realistic monetary magnitudes are exact, so the associativity and
# commutativity properties asserted in tests hold rather than merely nearly hold.
ARITHMETIC_PRECISION: Final = 34

_MONEY_CONTEXT: Final = decimal.Context(
    prec=ARITHMETIC_PRECISION, rounding=ROUNDING_MODE
)

# ISO 4217 minor-unit exponents. Not universally 2: JPY has none, and several
# dinar-based currencies have three.
_MINOR_UNITS: Final[dict[str, int]] = {
    "USD": 2,
    "EUR": 2,
    "GBP": 2,
    "CHF": 2,
    "CAD": 2,
    "AUD": 2,
    "HKD": 2,
    "CNY": 2,
    "INR": 2,
    "JPY": 0,
    "KRW": 0,
}


class Currency(StrEnum):
    """An ISO 4217 currency.

    Attributes are the three-letter alphabetic codes. The enum is deliberately
    small; it is extended as venues are added, never widened to a bare ``str``,
    so that a typo cannot become a new currency.
    """

    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"
    CHF = "CHF"
    CAD = "CAD"
    AUD = "AUD"
    HKD = "HKD"
    CNY = "CNY"
    INR = "INR"
    JPY = "JPY"
    KRW = "KRW"

    @property
    def minor_units(self) -> int:
        """Number of decimal places in this currency's minor unit.

        Returns:
            The ISO 4217 minor-unit exponent, for example 2 for USD and 0 for JPY.
        """
        return _MINOR_UNITS[self.value]


def _coerce_amount(amount: object) -> Decimal:
    """Convert a supported amount to :class:`Decimal`, rejecting floats.

    Args:
        amount: A ``Decimal``, ``int`` or ``str`` amount.

    Returns:
        The exact decimal value.

    Raises:
        FloatPrecisionError: If ``amount`` is a float, including ``inf`` and
            ``nan``, or if it is a non-finite decimal.
        InvariantViolationError: If ``amount`` is not a supported type or is an
            unparseable string.
    """
    # bool is a subclass of int, so it would otherwise coerce silently: True would
    # become one unit of currency. Checked before the int branch below.
    if isinstance(amount, bool):
        raise InvariantViolationError(
            f"Money amounts must be numeric; got bool {amount!r}. A boolean would "
            f"coerce silently to 0 or 1 units of currency."
        )
    if isinstance(amount, float):
        raise FloatPrecisionError(
            f"Money amounts must be exact: got {amount!r} of type "
            f"{type(amount).__name__}. Binary floating point cannot represent "
            f"decimal currency exactly. Pass Decimal, int or str instead, for "
            f"example Money.of('1.5', Currency.USD)."
        )
    if isinstance(amount, Decimal):
        value = amount
    elif isinstance(amount, int):
        value = Decimal(amount)
    elif isinstance(amount, str):
        try:
            value = Decimal(amount)
        except decimal.InvalidOperation as exc:
            raise InvariantViolationError(
                f"Money amount {amount!r} is not a valid decimal literal"
            ) from exc
    else:
        raise InvariantViolationError(
            f"Money amounts accept Decimal, int or str; got {type(amount).__name__}"
        )

    if not value.is_finite():
        raise FloatPrecisionError(
            f"Money amounts must be finite: got {value!r}. Infinity and NaN have "
            f"no monetary meaning."
        )
    return value


@dataclass(frozen=True, slots=True)
class Money:
    """An exact amount in a single currency.

    Immutable and allocation-light: slotted so no instance dictionary is created
    and no attribute can be injected (ROADMAP.md M1.1 *Performance*).

    Arithmetic is exact within :data:`ARITHMETIC_PRECISION`; results are not
    rounded to the currency's minor unit automatically. Use :meth:`quantize` at
    the point where a settleable figure is required, so that rounding happens once
    and visibly rather than silently at every intermediate step.

    Attributes:
        amount: The exact decimal amount.
        currency: The ISO 4217 currency.

    Raises:
        FloatPrecisionError: If constructed with a float or a non-finite value.

    Examples:
        >>> Money.of("10.005", Currency.USD) + Money.of(1, Currency.USD)
        Money(amount=Decimal('11.005'), currency=Currency.USD)
    """

    amount: Decimal
    currency: Currency

    def __post_init__(self) -> None:
        """Normalise and validate the amount.

        Runs for every construction path, including :func:`dataclasses.replace`,
        so the float guard cannot be bypassed by an untyped caller.
        """
        object.__setattr__(self, "amount", _coerce_amount(self.amount))
        if not isinstance(self.currency, Currency):
            raise InvariantViolationError(
                f"Money requires a Currency member; got {type(self.currency).__name__}"
            )

    @classmethod
    def of(cls, amount: Decimal | int | str, currency: Currency) -> Money:
        """Construct ``Money`` from any exact amount representation.

        The declared field type is ``Decimal`` so that static callers stay
        precise; this constructor is the type-checked way to pass ``int`` or
        ``str``. Floats are rejected here exactly as in ``__init__``.

        Args:
            amount: An exact amount as ``Decimal``, ``int`` or ``str``.
            currency: The ISO 4217 currency.

        Returns:
            The constructed value.
        """
        return cls(amount=_coerce_amount(amount), currency=currency)

    @classmethod
    def zero(cls, currency: Currency) -> Money:
        """Return the additive identity for a currency.

        Args:
            currency: The ISO 4217 currency.

        Returns:
            Zero in that currency.
        """
        return cls(amount=Decimal(0), currency=currency)

    def quantize(self) -> Money:
        """Round to this currency's minor unit using :data:`ROUNDING_MODE`.

        Returns:
            The amount rounded to the currency's minor-unit exponent.
        """
        exponent = Decimal(1).scaleb(-self.currency.minor_units)
        return Money(
            amount=self.amount.quantize(exponent, rounding=ROUNDING_MODE),
            currency=self.currency,
        )

    def _require_same_currency(self, other: Money) -> None:
        """Reject an operation that mixes currencies.

        Args:
            other: The right-hand operand.

        Raises:
            CurrencyMismatchError: If the currencies differ.
        """
        if self.currency is not other.currency:
            raise CurrencyMismatchError(
                f"cannot combine {self.currency} and {other.currency} without an "
                f"explicit exchange rate; an implicit rate would be an invented "
                f"market assumption"
            )

    def __add__(self, other: Money) -> Money:
        """Add two amounts of the same currency."""
        self._require_same_currency(other)
        return Money(
            amount=_MONEY_CONTEXT.add(self.amount, other.amount),
            currency=self.currency,
        )

    def __sub__(self, other: Money) -> Money:
        """Subtract an amount of the same currency."""
        self._require_same_currency(other)
        return Money(
            amount=_MONEY_CONTEXT.subtract(self.amount, other.amount),
            currency=self.currency,
        )

    def __mul__(self, factor: Decimal | int) -> Money:
        """Scale by an exact scalar.

        Args:
            factor: A ``Decimal`` or ``int`` multiplier. Floats are rejected.

        Returns:
            The scaled amount.
        """
        return Money(
            amount=_MONEY_CONTEXT.multiply(self.amount, _coerce_amount(factor)),
            currency=self.currency,
        )

    def __truediv__(self, divisor: Decimal | int) -> Money:
        """Divide by an exact scalar.

        Args:
            divisor: A ``Decimal`` or ``int`` divisor. Floats are rejected.

        Returns:
            The divided amount, rounded to :data:`ARITHMETIC_PRECISION`.

        Raises:
            InvariantViolationError: If ``divisor`` is zero.
        """
        exact = _coerce_amount(divisor)
        if exact == 0:
            raise InvariantViolationError("cannot divide Money by zero")
        return Money(
            amount=_MONEY_CONTEXT.divide(self.amount, exact), currency=self.currency
        )

    def __neg__(self) -> Money:
        """Return the additive inverse."""
        return Money(amount=-self.amount, currency=self.currency)

    def __abs__(self) -> Money:
        """Return the absolute amount."""
        return Money(amount=abs(self.amount), currency=self.currency)

    def __lt__(self, other: Money) -> bool:
        """Compare amounts within one currency."""
        self._require_same_currency(other)
        return self.amount < other.amount

    def __le__(self, other: Money) -> bool:
        """Compare amounts within one currency."""
        self._require_same_currency(other)
        return self.amount <= other.amount

    def __gt__(self, other: Money) -> bool:
        """Compare amounts within one currency."""
        self._require_same_currency(other)
        return self.amount > other.amount

    def __ge__(self, other: Money) -> bool:
        """Compare amounts within one currency."""
        self._require_same_currency(other)
        return self.amount >= other.amount

    def __str__(self) -> str:
        """Render as ``<amount> <CODE>``, round-trippable through :meth:`of`."""
        return f"{self.amount} {self.currency.value}"
