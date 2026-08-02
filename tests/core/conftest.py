"""Shared builders and Hypothesis strategies for the domain-kernel tests.

Everything here is deterministic. ``qrp.core`` reads no clock and draws no
randomness, so its tests must not either: a nondeterministic kernel test is a
defect in the kernel, not a flaky test to be retried (CONTRIBUTING.md 17).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from hypothesis import strategies as st

from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency, Money

# A fixed instant. Never `datetime.now()`: a test whose result depends on when it
# runs cannot be reproduced from its inputs.
FIXED_TS = datetime(2026, 1, 15, 14, 30, tzinfo=UTC)
LATER_TS = datetime(2026, 1, 15, 15, 30, tzinfo=UTC)

# Bounded to realistic monetary magnitudes at six decimal places, which is ~16
# significant digits. ARITHMETIC_PRECISION is 34, so sums and products of these
# values are exact and the algebraic properties asserted in test_money hold
# exactly rather than approximately.
MONEY_AMOUNTS = st.decimals(
    min_value=Decimal("-1000000000"),
    max_value=Decimal("1000000000"),
    allow_nan=False,
    allow_infinity=False,
    places=6,
)

SCALARS = st.integers(min_value=-1000, max_value=1000)

CURRENCIES = st.sampled_from(list(Currency))


@st.composite
def money(draw: st.DrawFn, currency: Currency = Currency.USD) -> Money:
    """Build a ``Money`` in a fixed currency.

    Args:
        draw: Hypothesis draw function.
        currency: Currency to denominate in.

    Returns:
        A generated monetary amount.
    """
    return Money(amount=draw(MONEY_AMOUNTS), currency=currency)


def build_instrument() -> Instrument:
    """Build a representative equity instrument.

    Exposed as a plain function as well as a fixture because Hypothesis rejects
    function-scoped fixtures under ``@given``: the fixture would be set up once
    for the whole test rather than once per generated example.

    Returns:
        A valid instrument.
    """
    return Instrument(
        figi=InstrumentId("BBG000B9XRY4"),
        symbol="AAPL",
        asset_class=AssetClass.EQUITY,
        currency=Currency.USD,
        tick_size=Decimal("0.01"),
        lot_size=Decimal("1"),
        cik="0000320193",
    )


@pytest.fixture
def instrument() -> Instrument:
    """A representative equity instrument."""
    return build_instrument()


# Assigning an *existing* field on a frozen dataclass raises FrozenInstanceError,
# which subclasses AttributeError. Assigning an *unknown* attribute to a
# frozen+slots dataclass raises TypeError instead, on CPython 3.13: the generated
# `__setattr__` closes over the pre-slots class object, so its zero-argument
# `super()` call fails. The guarantee under test — that no attribute can be
# injected — holds either way; only the exception type is a CPython artifact, so
# both are accepted here rather than asserting the artifact.
IMMUTABILITY_ERRORS = (AttributeError, TypeError)


def set_attribute(target: object, name: str, value: object) -> None:
    """Assign an attribute by name, to prove frozen and slotted objects refuse it.

    Routed through a helper because writing ``obj.field = value`` directly would
    be a static type error on a frozen dataclass, and suppressing that would need
    an inline ``type: ignore`` that CONTRIBUTING.md 13 forbids.

    Args:
        target: The object to mutate.
        name: Attribute name.
        value: Value to assign.

    Raises:
        AttributeError: Always, for a frozen or slotted value object.
    """
    setattr(target, name, value)


def usd(amount: str) -> Money:
    """Build a USD amount from an exact decimal literal.

    Args:
        amount: Decimal literal, e.g. ``"10.25"``.

    Returns:
        The monetary amount.
    """
    return Money.of(amount, Currency.USD)
