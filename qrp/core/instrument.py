"""The tradable instrument value object.

Identity is FIGI-primary (ARCHITECTURE.md 6.4, 19): a ticker symbol is neither
unique nor stable across time, and reusing a delisted symbol is a classic source
of survivorship bias. CIK and LEI are carried where applicable so that filings and
counterparty data resolve without a second lookup.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import NewType

from qrp.core.exceptions import FloatPrecisionError, InvariantViolationError
from qrp.core.money import Currency

# Financial Instrument Global Identifier: the platform's primary security key.
InstrumentId = NewType("InstrumentId", str)


class AssetClass(StrEnum):
    """The asset class of a tradable instrument.

    Extended as ARCHITECTURE.md 17's expansion seams are taken up; each addition
    is a deliberate decision rather than a free-form string.
    """

    EQUITY = "EQUITY"
    FUTURE = "FUTURE"
    OPTION = "OPTION"
    FX = "FX"
    CRYPTO = "CRYPTO"
    BOND = "BOND"


def _require_positive_decimal(value: Decimal, field_name: str) -> Decimal:
    """Validate an exact, strictly positive decimal.

    Args:
        value: The value to check.
        field_name: Field name, used in the error message.

    Returns:
        The validated value.

    Raises:
        FloatPrecisionError: If the value is a float.
        InvariantViolationError: If the value is not a positive finite Decimal.
    """
    if isinstance(value, float):
        raise FloatPrecisionError(
            f"{field_name} must be exact: got float {value!r}. Tick and lot sizes "
            f"are compared for exact divisibility, which floats cannot support."
        )
    if not isinstance(value, Decimal):
        raise InvariantViolationError(
            f"{field_name} must be a Decimal; got {type(value).__name__}"
        )
    if not value.is_finite() or value <= 0:
        raise InvariantViolationError(
            f"{field_name} must be finite and positive; got {value}"
        )
    return value


def _require_non_empty(value: str, field_name: str) -> str:
    """Validate a non-empty identifier string.

    Args:
        value: The value to check.
        field_name: Field name, used in the error message.

    Returns:
        The validated value.

    Raises:
        InvariantViolationError: If the value is not a non-empty string.
    """
    if not isinstance(value, str) or not value.strip():
        raise InvariantViolationError(
            f"{field_name} must be a non-empty string; got {value!r}"
        )
    return value


@dataclass(frozen=True, slots=True, kw_only=True)
class Instrument:
    """A tradable instrument, identified primarily by FIGI.

    Attributes:
        figi: Financial Instrument Global Identifier; the primary key.
        symbol: Human-readable venue symbol. Not unique and not stable over time.
        asset_class: The instrument's asset class.
        currency: Currency in which the instrument is denominated and settled.
        tick_size: Minimum price increment, exact.
        lot_size: Minimum tradable quantity increment, exact.
        cik: SEC Central Index Key, where the issuer files with the SEC.
        lei: Legal Entity Identifier, where the issuer has one.

    Raises:
        InvariantViolationError: If an identifier is empty or a size is non-positive.
        FloatPrecisionError: If a size is supplied as a float.
    """

    figi: InstrumentId
    symbol: str
    asset_class: AssetClass
    currency: Currency
    tick_size: Decimal
    lot_size: Decimal
    cik: str | None = None
    lei: str | None = None

    def __post_init__(self) -> None:
        """Validate identifiers and exact sizes."""
        _require_non_empty(self.figi, "figi")
        _require_non_empty(self.symbol, "symbol")
        _require_positive_decimal(self.tick_size, "tick_size")
        _require_positive_decimal(self.lot_size, "lot_size")
