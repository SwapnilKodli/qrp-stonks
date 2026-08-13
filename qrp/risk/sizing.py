"""Applying the sizing invariants: fractional Kelly, the cap, volatility target.

**Ratified ADR-0024 Option C, the applier half.** The invariants live in
``qrp.core.sizing``; this module is the one place that applies them. `governance.md`
§9 makes sizing non-delegable, and a second applier would be two implementations
of one control disagreeing without raising.

**Nothing here can refuse a position.** The Risk Engine's veto is P7.1a and does
not exist yet, so what this produces is a **proposal**, not an authorisation.

What it does not do
-------------------

* **No arithmetic is restated.** :meth:`~qrp.core.sizing.KellyFraction.apply`
  holds the Kelly scaling and is called, not reimplemented.
* **No second estimator.** Weights come from ``portfolio`` as a
  :class:`~qrp.core.sizing.RelativeAllocation`; volatility comes as a
  :class:`~qrp.core.sizing.VolatilityForecast`. Both are kernel-resident because
  contract 2 makes ``strategies | portfolio | risk`` independent siblings, and
  recomputing either here would be the ADR-0013 failure shape in a new place.
* **No order, notional or leverage figure.** Output is a fraction of the
  portfolio per instrument. Translating that into quantity needs a broker and a
  price, and both are P9.

The cap binding is recorded, not silent
---------------------------------------

A position that was cut to the cap must be **distinguishable on the output**
from one that happened to sit below it. ADR-0010's precedent: veto rate had to
be answerable from order state rather than by a join against another table, and
an unrecorded cap event is a sizing decision nobody can audit afterwards.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.core.sizing import (
    KellyFraction,
    PositionCap,
    RelativeAllocation,
    VolatilityForecast,
)


@dataclass(frozen=True, slots=True)
class SizingPolicy:
    """The operating values, every one of them required.

    **No field has a default.** `skill.md` §14 fixes de-sizing thresholds before
    deployment, when the operator is calm, precisely so they cannot be softened
    while a strategy is losing — and a silently-defaulted risk parameter is worse
    than a missing one, because the missing one fails loudly at construction.

    The structural ceilings are **not** here. They are enforced by the types in
    ``qrp.core.sizing``: a :class:`~qrp.core.sizing.KellyFraction` above one half
    and a :class:`~qrp.core.sizing.PositionCap` above 0.20 are unconstructible,
    so this class cannot express a policy that violates `skill.md` §9.

    Attributes:
        kelly: The fraction of the Kelly bet taken.
        cap: The per-position ceiling actually in force.
        volatility_target: Target annualised portfolio volatility.
        max_leverage: The bound on inverse-volatility scaling. **Required.**

    Raises:
        InvariantViolationError: If the target or the bound is not strictly
            positive.
    """

    kelly: KellyFraction
    cap: PositionCap
    volatility_target: Decimal
    max_leverage: Decimal

    def __post_init__(self) -> None:
        """Validate the two scalar operating values.

        Raises:
            InvariantViolationError: If either is not strictly positive.
        """
        if self.volatility_target <= 0:
            raise InvariantViolationError(
                f"volatility_target must be strictly positive; got "
                f"{self.volatility_target}. A zero target scales every position "
                f"to nothing, which is a kill switch and belongs in P7.1."
            )
        if self.max_leverage <= 0:
            raise InvariantViolationError(
                f"max_leverage must be strictly positive; got "
                f"{self.max_leverage}. skill.md 9 warns that inverse-volatility "
                f"scaling feeds back in a crisis: as realised volatility falls "
                f"the scale rises, and the deleveraging when it reverses is "
                f"itself destabilising. The bound is what makes that finite, so "
                f"it is required rather than optional."
            )


@dataclass(frozen=True, slots=True)
class SizedPosition:
    """One instrument's share of the portfolio, and how it got there.

    Attributes:
        instrument: The instrument identifier.
        fraction: Share of the portfolio, after Kelly, volatility targeting and
            the cap.
        uncapped_fraction: What the same inputs produced **before** the cap. Equal
            to ``fraction`` when the cap did not bind.
        cap_bound: Whether the cap cut this position. Recorded rather than
            inferable, so an audit does not have to re-derive it.
    """

    instrument: str
    fraction: Decimal
    uncapped_fraction: Decimal
    cap_bound: bool


@dataclass(frozen=True, slots=True)
class SizedAllocation:
    """Capital at risk per instrument, with its knowability.

    Attributes:
        positions: One :class:`SizedPosition` per instrument.
        asof: The decision instant.
        available_ts: The **maximum** over every input's ``available_ts``,
            enforced as a constructor invariant rather than computed on demand,
            so a caller cannot assemble an allocation claiming to have been
            actionable before its inputs existed. This continues the chain
            feature -> signal -> target weight -> size.

    Raises:
        InvariantViolationError: If the allocation is empty or the timestamps are
            not UTC.
    """

    positions: tuple[SizedPosition, ...]
    asof: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the allocation and its temporal fields.

        Raises:
            InvariantViolationError: If empty.
        """
        if not self.positions:
            raise InvariantViolationError(
                "a sized allocation must hold at least one position; an empty "
                "one is not a flat book, it is an absent decision."
            )
        require_utc(self.asof, "asof")
        require_utc(self.available_ts, "available_ts")

    @property
    def capped(self) -> tuple[SizedPosition, ...]:
        """Return only the positions the cap actually cut.

        Returns:
            Positions whose ``cap_bound`` is set.
        """
        return tuple(position for position in self.positions if position.cap_bound)


def volatility_scale(forecast: VolatilityForecast, policy: SizingPolicy) -> Decimal:
    """Return the bounded inverse-volatility exposure scale.

    Gross exposure scales as ``target / forecast``, so it **decreases
    monotonically** as forecast volatility rises. The scale is then capped at
    ``policy.max_leverage``.

    `skill.md` §9's caveat, stated rather than assumed: inverse-volatility
    targeting **feeds back**. A quiet market raises the scale, and the
    deleveraging when volatility reverts is itself destabilising and correlated
    across everyone running the same rule. The bound is what keeps that finite,
    which is why it is required rather than defaulted.

    Args:
        forecast: The volatility forecast.
        policy: The operating values.

    Returns:
        A strictly positive scale, never above ``policy.max_leverage``.
    """
    raw = policy.volatility_target / forecast.annualised
    return min(raw, policy.max_leverage)


def size(
    allocation: RelativeAllocation,
    edges: Mapping[str, Decimal],
    forecast: VolatilityForecast,
    policy: SizingPolicy,
) -> SizedAllocation:
    """Turn a relative allocation into capital at risk.

    The order is **Kelly, then volatility targeting, then the cap** — the cap is
    last because it is the hard constraint, and applying it before a scaling step
    would let that step push a position back above it.

    Args:
        allocation: The relative weights from ``portfolio``.
        edges: Full-Kelly edge estimate per instrument. Every instrument in the
            allocation must appear.
        forecast: The volatility forecast from ``portfolio``.
        policy: The configured operating values.

    Returns:
        The sized allocation, with each cap binding recorded.

    Raises:
        InvariantViolationError: If an instrument has no edge estimate. Sizing a
            position on a missing edge would mean inventing one, and the whole
            point of `skill.md` §9's fractional Kelly is that the edge is
            *estimated* and therefore uncertain.
    """
    missing = sorted(set(allocation.weights) - set(edges))
    if missing:
        raise InvariantViolationError(
            f"no edge estimate for {missing}. Every instrument in the allocation "
            f"needs one: Kelly sizes on edge, and defaulting a missing edge to "
            f"zero or to the mean would be inventing the input the whole "
            f"calculation rests on."
        )

    scale = volatility_scale(forecast, policy)
    positions = tuple(
        _size_one(instrument, weight, edges[instrument], scale, policy)
        for instrument, weight in sorted(allocation.weights.items())
    )
    return SizedAllocation(
        positions=positions,
        asof=allocation.asof,
        available_ts=max(allocation.available_ts, forecast.available_ts),
    )


def _size_one(
    instrument: str,
    weight: Decimal,
    edge: Decimal,
    scale: Decimal,
    policy: SizingPolicy,
) -> SizedPosition:
    """Size one instrument, recording whether the cap bound.

    Args:
        instrument: The identifier.
        weight: Its relative risk weight.
        edge: Its full-Kelly edge estimate.
        scale: The bounded volatility scale.
        policy: The operating values.

    Returns:
        The sized position.
    """
    # KellyFraction.apply holds the arithmetic. Restating `edge * fraction` here
    # would be a second implementation of the one thing ADR-0024 exists to keep
    # singular.
    uncapped = policy.kelly.apply(edge) * weight * scale
    bound = policy.cap.binds(uncapped)
    return SizedPosition(
        instrument=instrument,
        fraction=policy.cap.fraction if bound else uncapped,
        uncapped_fraction=uncapped,
        cap_bound=bound,
    )
