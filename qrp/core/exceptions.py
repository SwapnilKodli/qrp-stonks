"""Domain exception hierarchy for the QRP kernel.

Every exception raised by ``qrp.core`` descends from :class:`QRPError`, so callers
can distinguish a domain-invariant violation from an arbitrary runtime failure.

Each exception names the invariant it defends and, where useful, the offending
values. That matters more here than anywhere else in the platform: these messages
are read by whoever trips the guard, often years from now, and a message that says
only "invalid" forces them to re-derive the rule from source.

CONTRIBUTING.md 7.1 forbids bare ``except`` and silently swallowed errors. In a
quant system a caught-and-suppressed error is a money leak (skill.md 17).
"""

from __future__ import annotations


class QRPError(Exception):
    """Root of every error raised by the Quantitative Research Platform."""


class DomainError(QRPError):
    """A domain invariant declared in ``qrp.core`` was violated."""


class InvariantViolationError(DomainError):
    """A value object was constructed in a state its type forbids.

    Raised for general structural invariants that have no more specific error,
    such as a non-positive tick size or an empty identifier.
    """


class FloatPrecisionError(DomainError):
    """A binary floating-point value was supplied where exact decimals are required.

    Binary floating point cannot represent most decimal fractions exactly, so a
    float amount is a silent, compounding correctness defect in monetary
    arithmetic. See :mod:`qrp.core.money`.
    """


class CurrencyMismatchError(DomainError):
    """An operation combined two different currencies.

    Money of different currencies is not commensurable without an exchange rate,
    and an implicit rate would be an invented market assumption.
    """


class InvalidOrderStateTransitionError(DomainError):
    """An order was moved between states the lifecycle FSM does not connect.

    The legal transitions are fixed by ARCHITECTURE.md 10.1. An order that could
    skip states could reach a venue without having passed the Risk Engine.
    """


class MonotonicityViolationError(DomainError):
    """Event time moved backwards.

    The platform runs on a single monotonic event clock (ARCHITECTURE.md 8.3).
    Out-of-order time is how look-ahead enters a backtest unnoticed.
    """


class LeakageError(DomainError):
    """Information was used before the platform could have known it.

    Raised when ``available_ts`` precedes ``event_ts``, or when a read would
    return data whose ``available_ts`` is later than the requested ``asof``.
    This is the structural look-ahead guard of ARCHITECTURE.md 8.3, and the
    reason ``asof`` is mandatory on every historical read (ARCHITECTURE.md 6.3).
    """
