"""The sizing invariants: what may never be exceeded, wherever sizing happens.

**Ratified ADR-0024 Option C.** The invariant lives once in the kernel, reachable
by every domain package because all of them depend inward on ``core``; the
*application* lives in exactly one package, and the Founder named **`risk`**.

That resolves a real collision. `architecture.md` §4.9 and `skill.md` §9 assigned
fractional Kelly with hard caps to ``portfolio``; §9.2's pre-trade table and
`roadmap.md` P7.1 T3 assigned the same controls to ``risk``. **Two
implementations of one cap do not raise when they disagree** — they size wrong,
and every downstream number stays plausible while resting on a position neither
module believes it authorised.

Structural, not tested-for
--------------------------

`skill.md` §9's ceilings are enforced by making the violation **unconstructible**
rather than by rejecting it at a call site:

* **There is no full Kelly.** :class:`KellyFraction` exposes no ``full()``, and
  its validated constructor refuses anything above one half. A caller cannot
  reach full Kelly by any public path, so no call site has to remember not to.
* **There is no way to widen a cap.** :class:`PositionCap` has
  :meth:`~PositionCap.tighten` and no relax method — not a guarded one, an
  absent one. The M5.1 ``RetirementCriteria`` precedent, and a reflective test
  keeps the surface that way.

Stdlib only. ``core`` admits no Polars and no numpy by contract 1 and by an AST
purity scan, and these are ``Decimal`` scalars precisely so they can live here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError

#: The hard ceiling on any Kelly fraction. **Half, never full.**
#:
#: `skill.md` §9: full Kelly assumes the probabilities are *known*. Under
#: estimation error it over-bets catastrophically — overestimating edge by ~10%
#: can nearly double the recommended bet, and betting at twice-Kelly drives the
#: excess growth rate to **zero**. Half-Kelly captures roughly 75% of the growth
#: rate at about half the volatility and drawdown.
#:
#: This is a STRUCTURAL ceiling, not an operating value. What fraction to run —
#: a half or a quarter — is configured.
MAX_KELLY_FRACTION: Final = Decimal("0.5")

#: The hard ceiling on any single position, as a fraction of the portfolio.
#:
#: `skill.md` §9 names **15-20%** as the standard band. 20% is the band's upper
#: bound, so it is the CEILING and never a target. The operating value is
#: configured and has no default.
MAX_POSITION_FRACTION: Final = Decimal("0.20")


@dataclass(frozen=True, slots=True)
class KellyFraction:
    """The fraction of the Kelly bet actually taken.

    **Full Kelly is unconstructible.** There is no ``full()`` constructor, and
    the only way to build one at all -- the dataclass initialiser -- refuses
    anything above :data:`MAX_KELLY_FRACTION`. A call site cannot opt out of the
    ceiling, so none has to be trusted to respect it.

    Attributes:
        value: The fraction, in ``(0, 0.5]``.

    Raises:
        InvariantViolationError: If the value is outside that interval.
    """

    value: Decimal

    def __post_init__(self) -> None:
        """Refuse a fraction outside ``(0, MAX_KELLY_FRACTION]``.

        Raises:
            InvariantViolationError: If the fraction is not strictly positive, or
                exceeds the `skill.md` §9 ceiling.
        """
        if self.value <= 0:
            raise InvariantViolationError(
                f"a Kelly fraction must be strictly positive; got {self.value}. "
                f"A zero or negative fraction is not a smaller bet, it is a "
                f"different instruction, and this type does not express it."
            )
        if self.value > MAX_KELLY_FRACTION:
            raise InvariantViolationError(
                f"a Kelly fraction of {self.value} exceeds the structural "
                f"ceiling of {MAX_KELLY_FRACTION}. skill.md 9: full Kelly "
                f"assumes KNOWN probabilities; under estimation error it "
                f"over-bets catastrophically, and betting at twice-Kelly drives "
                f"excess growth to zero. Half-Kelly captures ~75% of the growth "
                f"rate at about half the volatility. This ceiling is not "
                f"configurable and there is no constructor that reaches it."
            )

    @classmethod
    def half(cls) -> KellyFraction:
        """Return the one-half fraction.

        Returns:
            The ceiling itself, which is the most aggressive value expressible.
        """
        return cls(MAX_KELLY_FRACTION)

    @classmethod
    def quarter(cls) -> KellyFraction:
        """Return the one-quarter fraction.

        Returns:
            A quarter-Kelly fraction.
        """
        return cls(Decimal("0.25"))

    def apply(self, edge: Decimal) -> Decimal:
        """Scale a full-Kelly edge estimate down to the fraction taken.

        Args:
            edge: The full-Kelly fraction of capital the edge would justify.

        Returns:
            The fraction actually taken.
        """
        return edge * self.value


@dataclass(frozen=True, slots=True)
class PositionCap:
    """A hard ceiling on one position's share of the portfolio.

    **Tighten-only.** :meth:`tighten` is the only mutator and there is no relax
    method to guard — the M5.1 ``RetirementCriteria`` idiom, and
    ``tests/core/test_sizing.py`` keeps the public surface that way by
    inspection rather than by convention.

    Attributes:
        fraction: Maximum share of the portfolio, in ``(0, 0.20]``.

    Raises:
        InvariantViolationError: If the fraction is outside that interval.
    """

    fraction: Decimal

    def __post_init__(self) -> None:
        """Refuse a cap outside ``(0, MAX_POSITION_FRACTION]``.

        Raises:
            InvariantViolationError: If the cap is not strictly positive, or
                exceeds the `skill.md` §9 ceiling.
        """
        if self.fraction <= 0:
            raise InvariantViolationError(
                f"a position cap must be strictly positive; got {self.fraction}. "
                f"A zero cap forbids every position, which is a kill switch and "
                f"belongs in P7.1, not in a sizing constraint."
            )
        if self.fraction > MAX_POSITION_FRACTION:
            raise InvariantViolationError(
                f"a position cap of {self.fraction} exceeds the structural "
                f"ceiling of {MAX_POSITION_FRACTION}. skill.md 9 names 15-20% as "
                f"the standard band and 20% is its UPPER BOUND, so it is the "
                f"ceiling rather than a target. There is no path that widens it."
            )

    def tighten(self, fraction: Decimal) -> PositionCap:
        """Return a copy with a **stricter** cap.

        The only mutator on this class. It refuses every loosening move, which is
        why no relax method needs guarding: one does not exist.

        Args:
            fraction: The new cap. Must be strictly lower than the current.

        Returns:
            A new, stricter cap.

        Raises:
            InvariantViolationError: If the argument would loosen or leave the
                cap unchanged.
        """
        if fraction >= self.fraction:
            raise InvariantViolationError(
                f"tighten() refuses {fraction}: the current cap is "
                f"{self.fraction}, and tighten only tightens. Widening a "
                f"position cap is not expressible on this type by any path — "
                f"skill.md 10 makes Risk of Ruin the master constraint, and "
                f"survival dominates growth."
            )
        return PositionCap(fraction)

    def binds(self, proposed: Decimal) -> bool:
        """Report whether this cap would bind on a proposed size.

        Args:
            proposed: The uncapped share of the portfolio.

        Returns:
            True if the proposal exceeds the cap.
        """
        return proposed > self.fraction


@dataclass(frozen=True, slots=True)
class VolatilityForecast:
    """A forward volatility estimate, with the instant it was knowable.

    **This type exists because of a contract, and the contract is right.**
    Contract 2 makes ``strategies | portfolio | risk`` independent siblings, so
    ``qrp.risk`` cannot import ``qrp.portfolio`` — and volatility targeting needs
    a forecast that ``portfolio`` computes from its ``Covariance``.

    The resolution is Option C's own shape, applied again: a minimal frozen value
    object in ``core`` that ``portfolio`` **produces** and ``risk``
    **consumes**. Both import ``core``; no sibling edge is created; the runtime
    wires them at the application layer, where composition belongs.

    **There is deliberately no second estimator.** Computing volatility inside
    ``risk`` would be the ADR-0013 failure shape in a new place — two
    implementations disagreeing about a boundary case, nothing raising, and the
    position simply wrong.

    Attributes:
        annualised: Forecast annualised volatility, strictly positive.
        available_ts: When the platform could first have known this forecast.

    Raises:
        InvariantViolationError: If the forecast is not strictly positive.
    """

    annualised: Decimal
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the forecast and its knowability.

        Raises:
            InvariantViolationError: If the volatility is not strictly positive.
        """
        if self.annualised <= 0:
            raise InvariantViolationError(
                f"a volatility forecast must be strictly positive; got "
                f"{self.annualised}. Zero volatility makes the inverse-vol scale "
                f"undefined, and a negative one is not a quantity this expresses."
            )
        require_utc(self.available_ts, "available_ts")


@dataclass(frozen=True, slots=True)
class RelativeAllocation:
    """A relative risk allocation that makes **no claim on capital**.

    M6.1a's ``TargetWeights`` lives in ``qrp.portfolio`` and contract 2 makes
    ``strategies | portfolio | risk`` independent siblings, so ``qrp.risk``
    cannot reach it. This is the same resolution :class:`VolatilityForecast`
    uses: the payload crossing that boundary is **kernel-resident**, produced by
    ``portfolio`` and consumed by ``risk``, and neither imports the other.

    **It is deliberately not a second weight computation.** It carries what
    M6.1a produced; nothing here recomputes covariance, HRP or weights.

    Attributes:
        weights: Instrument identifier to relative weight. Each strictly
            positive; the collection is not required to sum to one, because
            gross-exposure scaling is the caller's business and normalising here
            would silently change an allocation the portfolio engine chose.
        asof: The decision instant the allocation was computed for.
        available_ts: The maximum over the constituent inputs'.

    Raises:
        InvariantViolationError: If empty, if any weight is not strictly
            positive, or if the allocation claims to predate its inputs.
    """

    weights: Mapping[str, Decimal]
    asof: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the allocation and its knowability.

        Raises:
            InvariantViolationError: If the allocation is empty or holds a
                non-positive weight.
        """
        if not self.weights:
            raise InvariantViolationError(
                "a relative allocation must name at least one instrument; an "
                "empty allocation is not a flat book, it is an absent decision."
            )
        negative = sorted(k for k, v in self.weights.items() if v <= 0)
        if negative:
            raise InvariantViolationError(
                f"these instruments carry a non-positive relative weight: "
                f"{negative}. A short is expressed by the signal's side, not by "
                f"a negative risk weight, and a zero weight is an absent "
                f"position rather than a sized one."
            )
        require_utc(self.asof, "asof")
        require_utc(self.available_ts, "available_ts")
