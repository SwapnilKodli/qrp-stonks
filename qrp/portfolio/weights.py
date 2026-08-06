"""Portfolio weights, and the knowability they inherit from their signals.

**These weights are a relative risk allocation. They are not position sizes.**
They sum to one and carry no claim on capital: no notional, no leverage, no
exposure. Converting a weight into capital at risk requires a Kelly fraction and
a volatility target, and **who owns that conversion is an open question** —
`architecture.md` §4.9 assigns it to ``portfolio`` while §9.2's pre-trade row
assigns it to ``risk``. That conflict is recorded in ADR-0024 and is the
Founder's to settle (`governance.md` §9). Nothing here anticipates either answer.

**Knowability propagates as a maximum.** ``TargetWeights.available_ts`` is the
maximum over the ``available_ts`` of the signals that produced the allocation —
the M4.1 rule, applied to :class:`~qrp.strategies.signals.Signal` in M5.1, and
one layer further out here. An allocation is actionable only once the last
signal feeding it was knowable.

**Why signals arrive structurally rather than by import.** import-linter contract
6 makes ``qrp.portfolio`` and ``qrp.strategies`` mutually import-independent, so
this module cannot name the concrete ``Signal`` type. :class:`KnowableSignal`
declares the one attribute allocation actually needs. Being a ``Protocol``, it is
satisfied structurally: the concrete signal type conforms without either package
importing the other, which is the ports-and-adapters idiom rather than a way
around the contract.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Protocol, runtime_checkable

from qrp.core.event import Timestamp, require_utc
from qrp.portfolio.errors import AllocationError

#: Tolerance on the sum-to-one invariant. Weights come out of floating-point
#: linear algebra, so an exact comparison would reject arithmetic that is
#: correct. Wide enough to admit accumulated rounding over a few thousand
#: assets, far too narrow to admit an allocation that forgot a constituent.
WEIGHT_SUM_TOLERANCE: Final = 1e-9


@runtime_checkable
class KnowableSignal(Protocol):
    """Anything carrying the instant it became actionable.

    Deliberately one attribute wide. A broader Protocol would re-declare parts of
    the strategy layer's value object here, and two declarations of the same
    shape drift — the failure ADR-0013 exists to prevent, in miniature.
    """

    @property
    def available_ts(self) -> Timestamp:
        """When the information behind this signal became knowable."""
        ...


@dataclass(frozen=True, slots=True)
class Weights:
    """A relative risk allocation across named assets.

    Sums to one. **Not a position size** — see the module docstring.

    Attributes:
        assets: Asset identifiers, in the order the values correspond to.
        values: The weight per asset, non-negative and summing to one.
    """

    assets: tuple[str, ...]
    values: tuple[float, ...]

    def __post_init__(self) -> None:
        """Validate the allocation is well formed.

        Raises:
            AllocationError: If the allocation is empty, mismatched, carries a
                duplicate or non-finite entry, is negative, or does not sum to
                one within :data:`WEIGHT_SUM_TOLERANCE`.
        """
        if not self.assets:
            raise AllocationError("an allocation over no assets is not an allocation")
        if len(self.assets) != len(self.values):
            raise AllocationError(
                f"allocation has {len(self.assets)} assets but "
                f"{len(self.values)} weights; the two are positional and must "
                f"correspond"
            )
        if len(set(self.assets)) != len(self.assets):
            raise AllocationError(
                f"allocation names an asset twice: {sorted(self.assets)}. Two "
                f"rows for one asset make its true weight the sum of both, which "
                f"no caller reading a single row would know."
            )
        self._validate_values()

    def _validate_values(self) -> None:
        """Validate the numeric half of the invariant.

        Raises:
            AllocationError: If a weight is non-finite or negative, or the
                allocation does not sum to one.
        """
        for asset, value in zip(self.assets, self.values, strict=True):
            if not math.isfinite(value):
                raise AllocationError(
                    f"weight for {asset!r} is {value}, which is not finite. A "
                    f"non-finite weight means the estimator degenerated upstream."
                )
            if value < 0.0:
                raise AllocationError(
                    f"weight for {asset!r} is {value}, which is negative. This "
                    f"allocator is long-only; a short is a sizing decision and "
                    f"sizing is not this package's to make (ADR-0024)."
                )

        total = math.fsum(self.values)
        if abs(total - 1.0) > WEIGHT_SUM_TOLERANCE:
            raise AllocationError(
                f"weights sum to {total!r}, not 1 within "
                f"{WEIGHT_SUM_TOLERANCE}. A relative allocation that does not "
                f"sum to one is either missing a constituent or double-counting "
                f"one; neither is recoverable downstream."
            )

    def weight_of(self, asset: str) -> float:
        """Return one asset's weight.

        Args:
            asset: The asset identifier.

        Returns:
            Its weight.

        Raises:
            KeyError: If the asset is not in this allocation.
        """
        try:
            return self.values[self.assets.index(asset)]
        except ValueError:
            raise KeyError(
                f"{asset!r} is not in this allocation, which covers "
                f"{sorted(self.assets)}"
            ) from None


@dataclass(frozen=True, slots=True)
class TargetWeights:
    """An allocation bound to the signals that produced it, with its knowability.

    Attributes:
        weights: The relative risk allocation.
        asof: The decision instant the allocation was computed for.
        available_ts: The maximum over the constituent signals' ``available_ts``.
            Enforced as a constructor invariant, not computed on demand, so a
            caller cannot assemble one that claims to have been actionable
            before its inputs existed.
    """

    weights: Weights
    asof: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the temporal fields.

        Raises:
            AllocationError: If ``available_ts`` is after ``asof``.
        """
        require_utc(self.asof, "asof")
        require_utc(self.available_ts, "available_ts")
        if self.available_ts > self.asof:
            raise AllocationError(
                f"allocation available_ts {self.available_ts.isoformat()} is "
                f"after asof {self.asof.isoformat()}. An allocation cannot become "
                f"actionable after the instant it was computed for; this means a "
                f"signal it rests on was not knowable at the decision instant."
            )

    @classmethod
    def from_signals(
        cls,
        weights: Weights,
        signals: Sequence[KnowableSignal],
        asof: Timestamp,
    ) -> TargetWeights:
        """Build an allocation whose knowability is the maximum over its signals'.

        The maximum, never the minimum or any single signal's: an allocation is
        actionable only once the **last** signal feeding it was knowable, and
        anything less would claim a decision could have been taken before its
        inputs existed.

        Args:
            weights: The relative risk allocation.
            signals: The signals the allocation rests on. Must be non-empty —
                an allocation attributed to no signal has no knowability to
                inherit, and defaulting it to ``asof`` would invent one.
            asof: The decision instant.

        Returns:
            The bound allocation.

        Raises:
            AllocationError: If no signals were supplied, or a signal was not
                knowable at ``asof``.
        """
        require_utc(asof, "asof")
        if not signals:
            raise AllocationError(
                "an allocation must name the signals it rests on. With none, "
                "available_ts would have to default to asof, which would assert "
                "the allocation was knowable at the decision instant without any "
                "evidence that it was."
            )

        latest = max(require_utc(s.available_ts, "available_ts") for s in signals)
        if latest > asof:
            raise AllocationError(
                f"a constituent signal is knowable only at {latest.isoformat()}, "
                f"after the decision instant {asof.isoformat()}. The strategy "
                f"layer asserts this at its own boundary (M5.1), so a signal "
                f"reaching allocation with a later knowability did not come "
                f"through it."
            )
        return cls(weights=weights, asof=asof, available_ts=latest)
