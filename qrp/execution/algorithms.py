"""Execution schedules, benchmarked against **arrival price** and nothing else.

`architecture.md` §10.2 lists TWAP, VWAP, POV, Implementation Shortfall and the
Almgren-Chriss optimal schedule. `skill.md` §12 says which benchmark to measure
them against, and why:

    *"**Prefer arrival-price/IS benchmarking** because VWAP/TWAP benchmarks can
    be influenced by the trade itself."*

That is not a preference here, it is the only thing implementable. There is
exactly one benchmarking function — :func:`slippage_against_arrival` — and no
``slippage_against_vwap``, no ``vwap_benchmark`` and no parameter selecting one.
A large order *moves* the volume-weighted average price it would be measured
against, so a VWAP benchmark grades a trade partly on its own impact and reports
the worst executions as adequate.

A schedule that tracks volume is not a benchmark that uses it
--------------------------------------------------------------

:func:`vwap_schedule` is still here, and the distinction matters.
*Scheduling* against a volume profile is a legitimate way to decide **when** to
trade — it is where the liquidity is. *Benchmarking* against the realised VWAP is
a way to decide **how well** you traded, and that is what §12 rules out. This
module does the first and refuses the second.

Every schedule is exact
-----------------------

Slice quantities are :class:`~decimal.Decimal` and **sum exactly to the order
quantity**. The rounding residue lands on the final slice rather than being
spread, so a schedule can be read as "these are the child orders" without a
reader having to wonder where the missing share went. P8.1b's arithmetic rule
applies unchanged: a quantity that round-trips through a float is not the
quantity that was ordered.

Almgren-Chriss, and where it stops being valid
------------------------------------------------

:func:`implementation_shortfall_schedule` implements the closed form `skill.md`
§12 quotes — ``X(t) = X₀·sinh(κ(T-t))/sinh(κT)`` with ``κ = √(λsigma²/η)`` — and
inherits its assumptions:

* **Linear temporary impact**, which P8.1b's cost model deliberately makes
  unrepresentable because the empirical law is a square root. The trajectory is
  therefore *the wrong shape at large size*, front-loading less than a
  square-root cost would justify, and it is offered as the published schedule
  rather than as this platform's cost opinion.
* **Constant volatility over the horizon**, which `skill.md` §3's volatility
  clustering contradicts directly.
* **A risk aversion the caller states.** There is no default: ``λ`` sets the
  whole trajectory, from risk-neutral and back-loaded to risk-averse and
  front-loaded, and a value that arrived without anyone choosing it is a sizing
  decision nobody made.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Money
from qrp.core.order import OrderSide

#: The one benchmark this module measures against. `skill.md` §12.
ARRIVAL_PRICE_BENCHMARK: Final = "arrival-price"


@dataclass(frozen=True, slots=True)
class ArrivalPrice:
    """The price at the decision instant — the benchmark, and the only one.

    Attributes:
        price: What the instrument was worth when the decision was made. Not the
            first fill's price: a trade that waits and then pays more has paid
            for the waiting, and a benchmark taken at the first fill hides that.
        side: Which way the order goes, so slippage carries the right sign
            without the caller having to remember which direction is bad.
    """

    price: Money
    side: OrderSide

    def __post_init__(self) -> None:
        """Refuse a non-positive arrival price.

        Raises:
            InvariantViolationError: If the price is at or below zero.
        """
        if self.price.amount <= 0:
            raise InvariantViolationError(
                f"an arrival price must be strictly positive; got {self.price}. "
                f"Slippage is expressed as a fraction of it, and a zero "
                f"denominator would report every execution as infinitely bad."
            )


@dataclass(frozen=True, slots=True)
class ScheduleSlice:
    """One child order of a schedule.

    Attributes:
        index: Position in the schedule, from zero.
        quantity: How much to work in this slice. Strictly positive — a
            zero-quantity slice is not an instruction.
    """

    index: int
    quantity: Decimal

    def __post_init__(self) -> None:
        """Refuse an empty slice.

        Raises:
            InvariantViolationError: If the quantity is not strictly positive.
        """
        if self.quantity <= 0:
            raise InvariantViolationError(
                f"schedule slice {self.index} has quantity {self.quantity}. A "
                f"zero or negative slice is not a child order, and a schedule "
                f"carrying one would report more slices than it will send."
            )


@dataclass(frozen=True, slots=True)
class ExecutionSchedule:
    """A plan for working one order, and the algorithm that produced it.

    Attributes:
        algorithm: Which schedule this is.
        slices: The child orders, in order.
        total_quantity: What the parent order was for. Carried so the exactness
            claim below can be checked by a reader rather than trusted.

    Raises:
        InvariantViolationError: If there are no slices, or if they do not sum
            exactly to the total.
    """

    algorithm: str
    slices: tuple[ScheduleSlice, ...]
    total_quantity: Decimal

    def __post_init__(self) -> None:
        """Refuse an empty or inexact schedule.

        Raises:
            InvariantViolationError: If empty, or if the slices do not sum to the
                total.
        """
        if not self.slices:
            raise InvariantViolationError(
                f"the {self.algorithm} schedule has no slices. An empty schedule "
                f"executes nothing while reporting that a plan exists."
            )
        scheduled = sum((item.quantity for item in self.slices), Decimal(0))
        if scheduled != self.total_quantity:
            raise InvariantViolationError(
                f"the {self.algorithm} schedule works {scheduled} against a "
                f"parent order of {self.total_quantity}. A schedule that does "
                f"not sum to its parent either leaves quantity unworked or works "
                f"quantity nobody ordered; both look like a rounding artefact and "
                f"neither is."
            )

    @property
    def slice_count(self) -> int:
        """Return how many child orders the schedule holds.

        Returns:
            The slice count.
        """
        return len(self.slices)


@dataclass(frozen=True, slots=True)
class VolumeProfile:
    """Expected share of the horizon's volume in each slice.

    Attributes:
        shares: One fraction per slice, each strictly positive, summing to one.
            **Supplied, never estimated here**: a volume forecast is a modelling
            question that belongs upstream, and deriving one inside a scheduler
            would hide it from every gate that scrutinises a model.

    Raises:
        InvariantViolationError: If empty, if any share is not strictly positive,
            or if the shares do not sum to one.
    """

    shares: tuple[Decimal, ...]

    def __post_init__(self) -> None:
        """Validate the profile.

        Raises:
            InvariantViolationError: If empty, non-positive, or not summing to one.
        """
        if not self.shares:
            raise InvariantViolationError("a volume profile needs at least one slice.")
        if any(share <= 0 for share in self.shares):
            raise InvariantViolationError(
                f"every volume share must be strictly positive; got "
                f"{[str(share) for share in self.shares]}. A zero-volume slice is "
                f"a period with no liquidity, which is a reason not to schedule "
                f"there rather than a share of zero."
            )
        total = sum(self.shares, Decimal(0))
        if total != Decimal(1):
            raise InvariantViolationError(
                f"the volume shares sum to {total}, not one. A profile that does "
                f"not sum to one silently rescales the order."
            )


@dataclass(frozen=True, slots=True)
class ParticipationRate:
    """What fraction of market volume the order is willing to be.

    Attributes:
        value: In ``(0, 1]``. **No default**: participation is the single lever
            that trades impact against timing risk, and one that arrived without
            anyone choosing it is `skill.md` §12's *"planned, not assumed away"*
            failing at the first step.

    Raises:
        InvariantViolationError: If outside ``(0, 1]``.
    """

    value: Decimal

    def __post_init__(self) -> None:
        """Refuse a rate outside the interval.

        Raises:
            InvariantViolationError: If not in ``(0, 1]``.
        """
        if not (Decimal(0) < self.value <= Decimal(1)):
            raise InvariantViolationError(
                f"a participation rate must lie in (0, 1]; got {self.value}. "
                f"Above one the order would have to be more than all the volume."
            )


@dataclass(frozen=True, slots=True)
class ImplementationShortfallParameters:
    """The Almgren-Chriss inputs. Every one required, none defaulted.

    Attributes:
        risk_aversion: ``λ``. Strictly positive; at zero the trader is risk
            neutral and the closed form degenerates to the linear (TWAP)
            trajectory, which :func:`twap_schedule` already expresses.
        volatility: ``sigma`` over the execution horizon. Strictly positive.
        temporary_impact: ``η``, the linear temporary-impact coefficient.
            Strictly positive. **See this module's docstring**: P8.1b makes
            linear temporary impact unrepresentable in the cost model because the
            empirical law is a square root, so this coefficient parameterises the
            published schedule rather than this platform's cost opinion.
        slices: How many child orders. At least two — a one-slice "schedule" is
            an immediate order and has no trajectory.

    Raises:
        InvariantViolationError: If any parameter is out of range.
    """

    risk_aversion: Decimal
    volatility: Decimal
    temporary_impact: Decimal
    slices: int

    def __post_init__(self) -> None:
        """Validate the parameters.

        Raises:
            InvariantViolationError: If any is out of range.
        """
        for name, value in (
            ("risk_aversion", self.risk_aversion),
            ("volatility", self.volatility),
            ("temporary_impact", self.temporary_impact),
        ):
            if value <= 0:
                raise InvariantViolationError(
                    f"{name} must be strictly positive; got {value}. The "
                    f"Almgren-Chriss decay rate is sqrt(risk_aversion * "
                    f"volatility^2 / temporary_impact), and a non-positive term "
                    f"makes it undefined rather than merely extreme."
                )
        if self.slices < 2:
            raise InvariantViolationError(
                f"an implementation-shortfall schedule needs at least two "
                f"slices; got {self.slices}. One slice is an immediate order, "
                f"which has no trajectory to optimise."
            )


def _distribute(quantity: Decimal, weights: tuple[Decimal, ...]) -> tuple[Decimal, ...]:
    """Split a quantity across weights, exactly.

    The residue lands on the **last** slice rather than being spread, so a reader
    can see where it went. Zero-quantity slices are dropped by the caller.

    Args:
        quantity: The parent quantity.
        weights: One weight per slice, summing to one.

    Returns:
        One quantity per slice, summing exactly to ``quantity``.
    """
    allocated = [
        (quantity * weight).quantize(Decimal("1e-9")) for weight in weights[:-1]
    ]
    allocated.append(quantity - sum(allocated, Decimal(0)))
    return tuple(allocated)


def _schedule(
    algorithm: str, quantity: Decimal, weights: tuple[Decimal, ...]
) -> ExecutionSchedule:
    """Build a schedule from weights, dropping empty slices.

    Args:
        algorithm: The schedule's name.
        quantity: The parent quantity.
        weights: One weight per slice, summing to one.

    Returns:
        The schedule.

    Raises:
        InvariantViolationError: If the parent quantity is not strictly positive,
            or if every slice rounded to nothing.
    """
    if quantity <= 0:
        raise InvariantViolationError(
            f"a schedule needs a strictly positive parent quantity; got {quantity}."
        )
    parts = _distribute(quantity, weights)
    slices = tuple(
        ScheduleSlice(index=index, quantity=part)
        for index, part in enumerate(parts)
        if part > 0
    )
    # `slices` is never empty: `parts` sums exactly to `quantity`, which is
    # strictly positive, so at least one part must be. A guard here would be one
    # that cannot fire -- the fourth of that class this repository has removed
    # rather than shipped as a claim the code does not make.
    if sum((item.quantity for item in slices), Decimal(0)) != quantity:
        # Reached when rounding pushes the earlier allocations past the parent
        # quantity and the residue on the final slice comes out non-positive, so
        # dropping it loses quantity. Rebuild with the residue on the last
        # surviving slice rather than shipping a schedule that does not sum.
        # Measured: 2.8e-9 across four slices takes this branch.
        kept = list(slices[:-1])
        worked = sum((item.quantity for item in kept), Decimal(0))
        kept.append(ScheduleSlice(index=slices[-1].index, quantity=quantity - worked))
        slices = tuple(kept)
    return ExecutionSchedule(
        algorithm=algorithm, slices=slices, total_quantity=quantity
    )


def twap_schedule(quantity: Decimal, slices: int) -> ExecutionSchedule:
    """Split a quantity evenly across time.

    `skill.md` §12: *"even over time; simple, predictable, **ignores volume**"* —
    which is the blind spot, not an oversight. A TWAP that keeps working through
    a liquidity drought pays for it.

    Args:
        quantity: The parent quantity.
        slices: How many equal periods.

    Returns:
        The schedule.

    Raises:
        InvariantViolationError: If fewer than one slice.
    """
    if slices < 1:
        raise InvariantViolationError(
            f"a TWAP schedule needs at least one slice; got {slices}."
        )
    weight = Decimal(1) / Decimal(slices)
    return _schedule("twap", quantity, tuple(weight for _ in range(slices)))


def vwap_schedule(quantity: Decimal, profile: VolumeProfile) -> ExecutionSchedule:
    """Split a quantity in proportion to expected volume.

    **A schedule, not a benchmark.** See this module's docstring: trading where
    the liquidity is, is sound; grading the trade against the average price it
    helped set is what `skill.md` §12 rules out, and there is no function here
    that does it.

    Args:
        quantity: The parent quantity.
        profile: Expected volume shares, supplied rather than estimated here.

    Returns:
        The schedule.
    """
    return _schedule("vwap", quantity, profile.shares)


def participation_schedule(
    quantity: Decimal, forecast_volume: tuple[Decimal, ...], rate: ParticipationRate
) -> ExecutionSchedule:
    """Work a fixed fraction of forecast volume, and report if that is not enough.

    Args:
        quantity: The parent quantity.
        forecast_volume: Expected market volume in each period. Strictly
            positive, supplied rather than estimated here.
        rate: What fraction of it to be.

    Returns:
        The schedule, in proportion to the achievable participation.

    Raises:
        InvariantViolationError: If the forecast is empty or non-positive, or if
            the horizon cannot absorb the order at this rate. The last is a
            **capacity** finding, not an error to route around: `skill.md` §12
            bounds capacity by the square-root law and says participation must be
            planned rather than assumed away.
    """
    if not forecast_volume:
        raise InvariantViolationError(
            "a participation schedule needs a volume forecast for at least one period."
        )
    if any(volume <= 0 for volume in forecast_volume):
        raise InvariantViolationError(
            f"every forecast volume must be strictly positive; got "
            f"{[str(volume) for volume in forecast_volume]}."
        )
    capacity = sum(forecast_volume, Decimal(0)) * rate.value
    if capacity < quantity:
        raise InvariantViolationError(
            f"working {quantity} at {rate.value} of forecast volume needs "
            f"{quantity / rate.value} of volume, and this horizon forecasts "
            f"{sum(forecast_volume, Decimal(0))} -- a capacity of {capacity}. "
            f"Extend the horizon, raise the rate deliberately, or size down. "
            f"skill.md 12: capacity is bounded by the square-root law and "
            f"participation must be planned, not assumed away."
        )
    total = sum(forecast_volume, Decimal(0))
    return _schedule(
        "pov", quantity, tuple(volume / total for volume in forecast_volume)
    )


def implementation_shortfall_schedule(
    quantity: Decimal, parameters: ImplementationShortfallParameters
) -> ExecutionSchedule:
    """Build the Almgren-Chriss (2000) optimal trajectory.

    ``X(t) = X₀·sinh(κ(T-t))/sinh(κT)`` with ``κ = √(λsigma²/η)``, the closed form
    `skill.md` §12 quotes. The slice quantities are the differences of the
    holdings trajectory, so a risk-averse trader front-loads and a nearly
    risk-neutral one approaches TWAP.

    **The assumptions are in this module's docstring**, and the linear-impact one
    matters: at large size the true cost is a square root, so this trajectory
    front-loads less than the real cost curve would justify.

    Args:
        quantity: The parent quantity.
        parameters: The Almgren-Chriss inputs.

    Returns:
        The schedule.
    """
    kappa = math.sqrt(
        float(parameters.risk_aversion)
        * float(parameters.volatility) ** 2
        / float(parameters.temporary_impact)
    )
    horizon = float(parameters.slices)
    denominator = math.sinh(kappa * horizon)
    holdings = [
        math.sinh(kappa * (horizon - step)) / denominator
        for step in range(parameters.slices + 1)
    ]
    weights = tuple(
        Decimal(str(holdings[step] - holdings[step + 1]))
        for step in range(parameters.slices)
    )
    # The trajectory is exact in the reals and the float arithmetic is not, so
    # the weights are renormalised before distribution. `_schedule` then makes
    # the slices sum exactly to the parent quantity.
    total = sum(weights, Decimal(0))
    return _schedule(
        "implementation-shortfall",
        quantity,
        tuple(weight / total for weight in weights),
    )


def slippage_against_arrival(
    fills: tuple[tuple[Decimal, Money], ...], arrival: ArrivalPrice
) -> Decimal:
    """Return implementation shortfall as a fraction of the arrival price.

    **The only benchmarking function in this package**, by design. `skill.md`
    §12: a VWAP or TWAP benchmark can be influenced by the trade being measured,
    and a large order moves the very average it would be graded against.

    Positive means the execution **cost** money against the decision price:
    paying up on a buy, or selling into weakness on a sell. The sign is derived
    from :attr:`ArrivalPrice.side` rather than from the caller, because a
    convention a caller has to remember is a convention that gets inverted.

    Args:
        fills: ``(quantity, price)`` for each execution.
        arrival: The decision-instant price and the order's side.

    Returns:
        The signed shortfall, as a fraction of the arrival price.

    Raises:
        InvariantViolationError: If there are no fills, if a quantity is not
            strictly positive, or if a fill is priced in a different currency
            from the arrival price.
    """
    if not fills:
        raise InvariantViolationError(
            "implementation shortfall needs at least one fill. A shortfall of "
            "zero over no executions is not a good execution; it is no execution."
        )
    executed = Decimal(0)
    cost = Decimal(0)
    for quantity, price in fills:
        if quantity <= 0:
            raise InvariantViolationError(
                f"a fill quantity must be strictly positive; got {quantity}."
            )
        if price.currency is not arrival.price.currency:
            raise InvariantViolationError(
                f"a fill priced in {price.currency.value} cannot be measured "
                f"against an arrival price in {arrival.price.currency.value}. "
                f"Converting silently would fold an exchange rate into a "
                f"execution-quality number."
            )
        executed += quantity
        cost += quantity * price.amount
    average = cost / executed
    direction = Decimal(1) if arrival.side is OrderSide.BUY else Decimal(-1)
    return direction * (average - arrival.price.amount) / arrival.price.amount
