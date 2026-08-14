"""Every friction, named individually, per `skill.md` Core Axiom 1.

    *Expected Value, net of ALL frictions* — brokerage, taxes, spread, slippage,
    market impact, latency, financing and sizing.

Axiom 1 lists them **individually**, and that list is the shape of this module.
An aggregate "costs" number cannot be sensitivity-tested per component, and
`skill.md` §11 names cost/impact omission **the most common way retail-grade
backtests lie**. A single scalar is how a component gets dropped without anyone
noticing: nothing changes shape, the number just gets smaller.

No silent zero
--------------

Every rate on :class:`CostSchedule` is required. There is no default and no
implicit zero, because a zero-cost backtest is the archetypal lie and a
*partially* zero one is worse — it looks like it modelled costs.

Money, never float
------------------

Costs are :class:`~qrp.core.money.Money`, which refuses a float at construction.
The rates and impact fractions are ``Decimal`` throughout — **this package
introduces no float at all**, which is stronger than needing a float boundary to
police. :func:`_cost_of` is the one named place a fraction becomes money, and it
is a multiplication of exact decimals rather than a cast.

Reproducibility
---------------

Everything on the default path is ``Decimal`` addition, subtraction,
multiplication, division and ``Decimal.sqrt`` — all correctly rounded by the
General Decimal Arithmetic specification that CPython's libmpdec implements, so
a result is a function of the inputs and the context precision alone.
:attr:`TradeCost.golden_master_safe` rides on every computed cost and reports
whether the impact model taken was in that class.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from qrp.backtesting.impact import LinearPermanentImpact, SquareRootImpact
from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Currency, Money

#: Days in a year for the financing accrual. A convention, stated rather than
#: hidden: 365 is the ACT/365 basis. Changing it changes financed cost, so it is
#: named here instead of appearing as a literal inside a division.
FINANCING_DAYS_PER_YEAR = Decimal(365)


class Side(StrEnum):
    """Which way the trade goes. Costs are side-independent; taxes are not."""

    BUY = "BUY"
    SELL = "SELL"


@dataclass(frozen=True, slots=True)
class CostSchedule:
    """Every friction rate, individually named, and none with a default.

    Each is a fraction of notional unless stated otherwise. Splitting exchange
    from regulatory fees, and both from commission, is not pedantry: they have
    different payers, different venues change them independently, and
    `skill.md` §12 notes maker rebates versus taker fees can **change the sign**
    of a strategy. A single ``fees`` field cannot express that.

    Attributes:
        half_spread: Half the quoted bid-ask spread, as a fraction of mid. The
            certain, ever-present cost (`skill.md` §12).
        commission_rate: Broker commission per unit of notional.
        exchange_fee_rate: Venue fee per unit of notional.
        regulatory_fee_rate: Statutory fee per unit of notional.
        tax_rate: Transaction tax per unit of notional. Configurable per
            `architecture.md` §8.1 — a stamp duty applies in one jurisdiction and
            not another, and on sells only in some.
        tax_on_sells_only: Whether the tax applies to sells alone. UK stamp duty
            is buy-side, some financial transaction taxes are sell-side; a model
            that cannot express the distinction gets one of them wrong.
        financing_rate_annual: Annual rate charged on financed notional.
        slippage_rate: Realised-minus-decision price as a fraction, **beyond**
            spread and impact. `skill.md` §12 requires this be measured live
            against the modelled assumption and fed back; this is the modelled
            assumption.

    Raises:
        InvariantViolationError: If any rate is negative.
    """

    half_spread: Decimal
    commission_rate: Decimal
    exchange_fee_rate: Decimal
    regulatory_fee_rate: Decimal
    tax_rate: Decimal
    tax_on_sells_only: bool
    financing_rate_annual: Decimal
    slippage_rate: Decimal

    def __post_init__(self) -> None:
        """Refuse a negative rate on any component of the schedule.

        Raises:
            InvariantViolationError: If any rate is negative. A negative friction
                is a rebate, and a rebate modelled as a negative cost silently
                subsidises every trade in the backtest.
        """
        negative = sorted(
            name
            for name in (
                "half_spread",
                "commission_rate",
                "exchange_fee_rate",
                "regulatory_fee_rate",
                "tax_rate",
                "financing_rate_annual",
                "slippage_rate",
            )
            if getattr(self, name) < 0
        )
        if negative:
            raise InvariantViolationError(
                f"these cost rates are negative: {negative}. A negative friction "
                f"is a rebate, and modelling one as a negative cost subsidises "
                f"every trade in the backtest. skill.md 12 notes maker rebates "
                f"change the sign of some strategies -- that belongs in an "
                f"explicit rebate model, not in a sign flip here."
            )

    def with_rate(self, name: str, value: Decimal) -> CostSchedule:
        """Return the schedule with one rate replaced.

        Written as an explicit construction rather than
        ``dataclasses.replace(self, **{name: value})``: the schedule holds a
        ``bool`` alongside its rates, so the keyword-splat spelling is untypeable
        under ``mypy --strict`` and would need a suppression `contributing.md`
        §13 forbids. Naming every field also means adding one to the schedule
        without deciding whether it is sweepable fails here.

        Args:
            name: The rate to replace.
            value: Its new value.

        Returns:
            A new schedule. The original is untouched.

        Raises:
            InvariantViolationError: If the name is not a rate on this schedule.
        """
        rates = {
            "half_spread": self.half_spread,
            "commission_rate": self.commission_rate,
            "exchange_fee_rate": self.exchange_fee_rate,
            "regulatory_fee_rate": self.regulatory_fee_rate,
            "tax_rate": self.tax_rate,
            "financing_rate_annual": self.financing_rate_annual,
            "slippage_rate": self.slippage_rate,
        }
        if name not in rates:
            raise InvariantViolationError(
                f"{name!r} is not a rate on this schedule. The rates are "
                f"{sorted(rates)}; `tax_on_sells_only` is a policy flag rather "
                f"than a rate and is not swept."
            )
        rates[name] = value
        return CostSchedule(
            half_spread=rates["half_spread"],
            commission_rate=rates["commission_rate"],
            exchange_fee_rate=rates["exchange_fee_rate"],
            regulatory_fee_rate=rates["regulatory_fee_rate"],
            tax_rate=rates["tax_rate"],
            tax_on_sells_only=self.tax_on_sells_only,
            financing_rate_annual=rates["financing_rate_annual"],
            slippage_rate=rates["slippage_rate"],
        )


@dataclass(frozen=True, slots=True)
class TradeCost:
    """One trade's cost, decomposed. Every component is separately readable.

    Attributes:
        spread: Half-spread crossed.
        commission: Broker commission.
        exchange_fee: Venue fee.
        regulatory_fee: Statutory fee.
        tax: Transaction tax.
        financing: Financing on held notional.
        slippage: Modelled slippage beyond spread and impact.
        temporary_impact: Square-root market impact.
        permanent_impact: Linear market impact, per Almgren-Chriss.
        golden_master_safe: Whether every operation on the path that produced
            this cost is correctly rounded, and the figure is therefore
            bit-reproducible across platforms.

    Raises:
        InvariantViolationError: If the components are not all one currency, or
            any is negative.
    """

    spread: Money
    commission: Money
    exchange_fee: Money
    regulatory_fee: Money
    tax: Money
    financing: Money
    slippage: Money
    temporary_impact: Money
    permanent_impact: Money
    golden_master_safe: bool

    def __post_init__(self) -> None:
        """Validate the decomposition.

        Raises:
            InvariantViolationError: If currencies differ or a component is
                negative.
        """
        currencies = {component.currency for component in self.components}
        if len(currencies) != 1:
            raise InvariantViolationError(
                f"a trade's cost components span "
                f"{sorted(c.value for c in currencies)}. "
                f"Summing them would need an exchange rate, and an implicit rate "
                f"is an invented market assumption."
            )
        negative = sorted(
            name for name, value in self.named_components() if value.amount < 0
        )
        if negative:
            raise InvariantViolationError(
                f"these cost components are negative: {negative}. Every friction "
                f"reduces expected value; a negative one would make the backtest "
                f"profit from trading."
            )

    def named_components(self) -> tuple[tuple[str, Money], ...]:
        """Return each component with its Axiom 1 name.

        Returns:
            ``(name, amount)`` for every friction, in a stable order.
        """
        return (
            ("spread", self.spread),
            ("commission", self.commission),
            ("exchange_fee", self.exchange_fee),
            ("regulatory_fee", self.regulatory_fee),
            ("tax", self.tax),
            ("financing", self.financing),
            ("slippage", self.slippage),
            ("temporary_impact", self.temporary_impact),
            ("permanent_impact", self.permanent_impact),
        )

    @property
    def components(self) -> tuple[Money, ...]:
        """Return every component amount.

        Returns:
            The nine frictions.
        """
        return tuple(value for _, value in self.named_components())

    @property
    def total(self) -> Money:
        """Return the summed cost.

        The aggregate is **derived** from the components rather than stored
        alongside them, so the two cannot disagree and a component cannot be
        dropped from the sum while still appearing in the record.

        Returns:
            The total cost.
        """
        total = Money.zero(self.spread.currency)
        for component in self.components:
            total = total + component
        return total


@dataclass(frozen=True, slots=True)
class CostModel:
    """The whole friction model: impact, and the schedule of everything else.

    Attributes:
        temporary: The square-root temporary-impact model.
        permanent: The linear permanent-impact model.
        schedule: Every other friction, individually rated.
    """

    temporary: SquareRootImpact
    permanent: LinearPermanentImpact
    schedule: CostSchedule

    @property
    def is_golden_master_safe(self) -> bool:
        """Whether every path through this model is bit-reproducible.

        Returns:
            Whether both impact models are in the correctly-rounded class.
        """
        return self.temporary.is_golden_master_safe and (
            self.permanent.is_golden_master_safe
        )

    def evaluate(
        self,
        *,
        price: Money,
        quantity: Decimal,
        side: Side,
        volatility: Decimal,
        market_volume: Decimal,
        financed_days: Decimal,
    ) -> TradeCost:
        """Return the decomposed cost of one trade.

        Args:
            price: The decision price.
            quantity: Order size, non-negative. Direction is ``side``.
            side: Buy or sell. Only the tax reads it.
            volatility: σ over the trading horizon.
            market_volume: ``V`` over the same horizon.
            financed_days: How long the notional is financed, in days.

        Returns:
            The cost, decomposed into all nine of Axiom 1's frictions.

        Raises:
            InvariantViolationError: If the price is non-positive or the financed
                period is negative.
        """
        if price.amount <= 0:
            raise InvariantViolationError(
                f"a decision price must be strictly positive; got {price.amount}."
            )
        if financed_days < 0:
            raise InvariantViolationError(
                f"a financed period must be non-negative; got {financed_days} days."
            )
        notional = price.amount * quantity
        rates = self.schedule
        taxed = not rates.tax_on_sells_only or side is Side.SELL
        financing_fraction = (
            rates.financing_rate_annual * financed_days / FINANCING_DAYS_PER_YEAR
        )
        return TradeCost(
            spread=_cost_of(notional, rates.half_spread, price.currency),
            commission=_cost_of(notional, rates.commission_rate, price.currency),
            exchange_fee=_cost_of(notional, rates.exchange_fee_rate, price.currency),
            regulatory_fee=_cost_of(
                notional, rates.regulatory_fee_rate, price.currency
            ),
            tax=_cost_of(
                notional, rates.tax_rate if taxed else Decimal(0), price.currency
            ),
            financing=_cost_of(notional, financing_fraction, price.currency),
            slippage=_cost_of(notional, rates.slippage_rate, price.currency),
            temporary_impact=_cost_of(
                notional,
                self.temporary.fraction(volatility, quantity, market_volume),
                price.currency,
            ),
            permanent_impact=_cost_of(
                notional,
                self.permanent.fraction(quantity, market_volume),
                price.currency,
            ),
            golden_master_safe=self.is_golden_master_safe,
        )


def _cost_of(notional: Decimal, fraction: Decimal, currency: Currency) -> Money:
    """Turn a fraction of notional into money, in the one place that does so.

    Named and single so the fraction-to-money step is inspectable rather than
    scattered through nine expressions. Both operands are exact decimals, so this
    is a multiplication and not a cast — ``Money`` refuses a float at
    construction and never sees one here.

    Args:
        notional: Price times quantity, exact.
        fraction: The friction as a fraction of notional, exact.
        currency: The currency the cost is denominated in.

    Returns:
        The cost, unquantised. ``Money.quantize()`` is the caller's step, taken
        once at the point a settleable figure is required rather than silently at
        every intermediate one.
    """
    return Money(amount=notional * fraction, currency=currency)
