"""Domain primitives and ports; imports nothing internal (ARCHITECTURE.md 3.2).

The kernel every other package depends on and none may reach around. It is
dependency-free by contract: standard library only, no I/O, no wall-clock read, no
randomness. Time enters through :class:`~qrp.core.clock.Clock`.

The ubiquitous language is fixed here and used verbatim throughout the platform —
``Instrument``, ``Order``, ``Fill``, ``Bar``, ``Event``, ``Money``, ``Clock``. No
synonyms: never ``Trade`` for ``Fill``, ``Candle`` for ``Bar``, or ``Price`` for
``Money`` (CONTRIBUTING.md 7.1). See ``docs/domain.md`` for the glossary.

Exports are curated rather than wildcarded, so the kernel's public surface is
something a reader can enumerate.
"""

from __future__ import annotations

from qrp.core.bar import Bar
from qrp.core.clock import Clock
from qrp.core.di import (
    CompositionError,
    ContainerPort,
    DuplicateRegistrationError,
    PluginDeclaration,
    Registration,
    UnregisteredPortError,
)
from qrp.core.event import Event, Timestamp, require_utc
from qrp.core.exceptions import (
    CurrencyMismatchError,
    DomainError,
    FloatPrecisionError,
    InvalidOrderStateTransitionError,
    InvariantViolationError,
    LeakageError,
    MonotonicityViolationError,
    QRPError,
)
from qrp.core.fill import Fill
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.logging import LoggerPort, LogLevel, LogRecord
from qrp.core.money import ARITHMETIC_PRECISION, ROUNDING_MODE, Currency, Money
from qrp.core.order import (
    LEGAL_TRANSITIONS,
    TERMINAL_STATES,
    ClientOrderId,
    Order,
    OrderIdentity,
    OrderSide,
    OrderState,
    OrderType,
    TimeInForce,
    derive_client_order_id,
    transition,
)

__all__ = [
    "ARITHMETIC_PRECISION",
    "LEGAL_TRANSITIONS",
    "ROUNDING_MODE",
    "TERMINAL_STATES",
    "AssetClass",
    "Bar",
    "ClientOrderId",
    "Clock",
    "CompositionError",
    "ContainerPort",
    "Currency",
    "CurrencyMismatchError",
    "DomainError",
    "DuplicateRegistrationError",
    "Event",
    "Fill",
    "FloatPrecisionError",
    "Instrument",
    "InstrumentId",
    "InvalidOrderStateTransitionError",
    "InvariantViolationError",
    "LeakageError",
    "LogLevel",
    "LogRecord",
    "LoggerPort",
    "Money",
    "MonotonicityViolationError",
    "Order",
    "OrderIdentity",
    "OrderSide",
    "OrderState",
    "OrderType",
    "PluginDeclaration",
    "QRPError",
    "Registration",
    "TimeInForce",
    "Timestamp",
    "UnregisteredPortError",
    "derive_client_order_id",
    "require_utc",
    "transition",
]
