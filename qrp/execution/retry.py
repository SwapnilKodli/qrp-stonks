"""Bounded exponential backoff with jitter, for idempotent operations only.

`architecture.md` §10.2: *"bounded exponential backoff with jitter; **only
idempotent operations retried**"*. `contributing.md` §23 names retry-to-mask-
flakiness an anti-pattern, and the distinction between the two is exactly the
word *idempotent*: a retry is a **transport** remedy. Retrying because the socket
dropped is correct; retrying because the answer was wrong is a way of not
noticing that the answer was wrong.

The non-idempotent case is unspellable
---------------------------------------

:class:`RetryableOperation` enumerates the operations that are idempotent **by
construction**, and there is no member for anything else. A caller who wants to
retry a non-idempotent action has nothing to name it with — the M6.1a pattern
that made mean-variance optimisation unrepresentable, applied to the one place
where a retry can create a second order.

``SUBMIT`` is on the list because
:attr:`~qrp.core.order.Order.client_order_id` is derived from order content
(`architecture.md` §10.2), so a re-submission of the same intent is recognised
and acknowledged as a duplicate rather than booked twice. That is the property
that makes it retryable; without it the entry would not belong here.

The jitter has no random number generator
------------------------------------------

`skill.md` §17 requires a run twice to be bit-identical, and P8.1c established the
house rule: any stochastic element derives from the **content** of the thing it
concerns, never from a global RNG, a call counter, or a clock. So the jitter for
attempt *n* of operation *o* on correlation *c* is a SHA-256 of those three,
reduced to a fraction. Two processes retrying the same operation still stagger
differently — different correlations give different digests — while one process
replaying its own history produces the identical schedule.

**What this does and does not buy.** Deterministic jitter spreads retries across
*orders*, which is what stops a reconnect storm from synchronising. It does not
spread them across *processes retrying the same order*, because two processes
retrying the same order id will compute the same delay. That is stated rather
than discovered: the platform is single-writer per order by design, and if that
ever stops being true this is one of the places that has to change.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

from qrp.core.exceptions import InvariantViolationError

#: Separator for the jitter preimage.
_FIELD_SEPARATOR: Final = "\x1f"

#: Resolution of the derived jitter fraction. A 32-bit slice of the digest is far
#: more granularity than a millisecond delay can express, which is the point: the
#: rounding happens once, at the end, rather than being baked into the draw.
_JITTER_RESOLUTION: Final = 2**32


class RetryableOperation(StrEnum):
    """The operations that may be retried, because each is idempotent.

    **This enumeration is the guarantee.** Adding a member is a claim that the
    operation named is idempotent, and it should be as hard to make carelessly as
    writing it here makes it.
    """

    #: Submitting an order. Idempotent on the deterministic client order id: the
    #: venue recognises a repeat and acknowledges it as a duplicate.
    SUBMIT = "SUBMIT"

    #: Cancelling a working order. Cancelling an already-cancelled order is a
    #: no-op at every venue this platform would talk to.
    CANCEL = "CANCEL"

    #: Reading positions. A read changes nothing.
    READ_POSITIONS = "READ_POSITIONS"

    #: Reading working orders. Likewise.
    READ_OPEN_ORDERS = "READ_OPEN_ORDERS"


@dataclass(frozen=True, slots=True)
class BackoffPolicy:
    """A bounded exponential backoff schedule, in which **no field has a default**.

    A retry budget that arrived without anyone choosing it is a decision about how
    long a disconnected runtime keeps trying before it tells somebody, and
    `governance.md` §9 makes production safety non-delegable.

    Attributes:
        base_delay_ms: The first delay, in milliseconds. Strictly positive.
        multiplier: What each delay is multiplied by. Strictly above one — at one
            the backoff is not exponential, and below one it converges on hammering
            the venue.
        maximum_delay_ms: The ceiling every delay is clamped to. At least the base.
        maximum_attempts: How many attempts in total, including the first. At
            least one, and **bounded**: an unbounded retry is an outage nobody is
            paged for.
        jitter_fraction: How much of each delay may be added as jitter, in
            ``[0, 1)``. Zero is expressible and must be **written**: it says the
            callers of this policy will never synchronise, which is a claim.

    Raises:
        InvariantViolationError: If any field is outside its range.
    """

    base_delay_ms: int
    multiplier: Decimal
    maximum_delay_ms: int
    maximum_attempts: int
    jitter_fraction: Decimal

    def __post_init__(self) -> None:
        """Validate the schedule.

        Raises:
            InvariantViolationError: If any field is outside its range.
        """
        if self.base_delay_ms <= 0:
            raise InvariantViolationError(
                f"the base delay must be strictly positive; got "
                f"{self.base_delay_ms} ms. A zero first delay retries "
                f"immediately, which is the behaviour backoff exists to remove."
            )
        if self.multiplier <= 1:
            raise InvariantViolationError(
                f"the backoff multiplier must be strictly above one; got "
                f"{self.multiplier}. At one the delay never grows and at less "
                f"than one it shrinks -- neither is a backoff, and both hammer a "
                f"venue that is already struggling."
            )
        if self.maximum_delay_ms < self.base_delay_ms:
            raise InvariantViolationError(
                f"the maximum delay {self.maximum_delay_ms} ms is below the base "
                f"delay {self.base_delay_ms} ms, so the first attempt would "
                f"already be clamped and the schedule would be constant."
            )
        if self.maximum_attempts < 1:
            raise InvariantViolationError(
                f"a retry policy needs at least one attempt; got "
                f"{self.maximum_attempts}. Zero attempts is not a cautious "
                f"policy, it is an operation that never runs."
            )
        if not (Decimal(0) <= self.jitter_fraction < Decimal(1)):
            raise InvariantViolationError(
                f"the jitter fraction must lie in [0, 1); got "
                f"{self.jitter_fraction}. At one the jitter can double a delay, "
                f"which makes the stated maximum untrue."
            )


def jitter_fraction_for(
    operation: RetryableOperation, correlation: str, attempt: int
) -> Decimal:
    """Return the jitter fraction for one attempt, derived from content.

    A pure function of its three arguments: no RNG, no seed, no clock. Two
    different orders retrying the same operation stagger; one order replaying its
    own history does not move.

    Args:
        operation: Which operation is being retried.
        correlation: What it concerns — a client order id, or an account
            identifier for an account-level read.
        attempt: Which attempt this is, from zero.

    Returns:
        A fraction in ``[0, 1)``.
    """
    preimage = _FIELD_SEPARATOR.join((operation.value, correlation, str(attempt)))
    digest = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
    return Decimal(int(digest[:8], 16)) / Decimal(_JITTER_RESOLUTION)


def backoff_schedule(
    policy: BackoffPolicy, operation: RetryableOperation, correlation: str
) -> tuple[int, ...]:
    """Return the delay before each retry, in milliseconds.

    The schedule has ``maximum_attempts - 1`` entries: the first attempt is not
    preceded by a delay, and a policy of one attempt yields an empty schedule
    rather than a delay before a retry that never happens.

    Args:
        policy: The bounded schedule.
        operation: Which idempotent operation is being retried. There is no way
            to name a non-idempotent one.
        correlation: What the retries concern.

    Returns:
        One delay per retry, oldest first.

    Raises:
        InvariantViolationError: If the correlation is blank. A retry schedule
            nobody can attribute to an order cannot be reconciled against one.
    """
    if not correlation.strip():
        raise InvariantViolationError(
            "a retry schedule needs a correlation. The jitter derives from it, "
            "and a schedule with no subject cannot be matched back to the order "
            "whose submission it was staggering."
        )
    delays: list[int] = []
    delay = Decimal(policy.base_delay_ms)
    for attempt in range(policy.maximum_attempts - 1):
        clamped = min(delay, Decimal(policy.maximum_delay_ms))
        jitter = (
            clamped
            * policy.jitter_fraction
            * jitter_fraction_for(operation, correlation, attempt)
        )
        delays.append(int((clamped + jitter).to_integral_value()))
        delay = delay * policy.multiplier
    return tuple(delays)
