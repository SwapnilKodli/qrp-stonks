"""The cost model: the exponent proved behaviourally, and no silent zero.

The centrepiece is
:func:`test_doubling_the_order_multiplies_temporary_impact_by_root_two`, which
asserts the square-root law **by observing the ratio** rather than by reading the
configured exponent back. Reading the config back would pass on any
implementation that stored the number and used a different one.
"""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
from collections.abc import Callable
from decimal import Decimal
from typing import Final

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.backtesting.costs import (
    FINANCING_DAYS_PER_YEAR,
    CostModel,
    CostSchedule,
    Side,
    TradeCost,
)
from qrp.backtesting.impact import (
    MAX_TEMPORARY_EXPONENT,
    SQUARE_ROOT_EXPONENT,
    LinearPermanentImpact,
    SquareRootImpact,
    TemporaryImpactExponent,
)
from qrp.core.exceptions import FloatPrecisionError, InvariantViolationError
from qrp.core.money import Currency, Money

USD: Final = Currency("USD")

#: `skill.md` Core Axiom 1's list, which is the shape the decomposition must have.
AXIOM_1_FRICTIONS: Final = (
    "spread",
    "commission",
    "exchange_fee",
    "regulatory_fee",
    "tax",
    "financing",
    "slippage",
    "temporary_impact",
    "permanent_impact",
)


def _priced(model: CostModel, quantity: Decimal) -> TradeCost:
    """Price a trade of the given size against a fixed market.

    Args:
        model: The cost model.
        quantity: Order size.

    Returns:
        The decomposed cost.
    """
    return model.evaluate(
        price=Money.of("100", USD),
        quantity=quantity,
        side=Side.BUY,
        volatility=Decimal("0.02"),
        market_volume=Decimal(1_000_000),
        financed_days=Decimal(5),
    )


def test_doubling_the_order_multiplies_temporary_impact_by_root_two(
    model: CostModel,
) -> None:
    """The square-root law, asserted **behaviourally**.

    Impact is a fraction of *notional*, and notional doubles with size too, so the
    money figure carries both effects. The exponent lives in the fraction, which
    is what this reads.

    Args:
        model: The default model.
    """
    base = _priced(model, Decimal(10_000))
    doubled = _priced(model, Decimal(20_000))

    fraction_ratio = (doubled.temporary_impact.amount / Decimal(20_000)) / (
        base.temporary_impact.amount / Decimal(10_000)
    )

    assert abs(fraction_ratio - Decimal(2).sqrt()) < Decimal("1e-20")
    assert fraction_ratio < Decimal(2)


def test_quadrupling_the_order_doubles_temporary_impact(model: CostModel) -> None:
    """Four times the size is twice the impact fraction, not four times.

    Args:
        model: The default model.
    """
    base = _priced(model, Decimal(10_000))
    quadrupled = _priced(model, Decimal(40_000))

    fraction_ratio = (quadrupled.temporary_impact.amount / Decimal(40_000)) / (
        base.temporary_impact.amount / Decimal(10_000)
    )

    assert abs(fraction_ratio - Decimal(2)) < Decimal("1e-20")


def test_permanent_impact_is_linear_in_participation(model: CostModel) -> None:
    """The other half, and the one where linearity is correct.

    Args:
        model: The default model.
    """
    base = _priced(model, Decimal(10_000))
    doubled = _priced(model, Decimal(20_000))

    fraction_ratio = (doubled.permanent_impact.amount / Decimal(20_000)) / (
        base.permanent_impact.amount / Decimal(10_000)
    )

    assert fraction_ratio == Decimal(2)


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    smaller=st.integers(min_value=1, max_value=50_000),
    larger=st.integers(min_value=1, max_value=50_000),
)
def test_temporary_impact_is_monotone_increasing_in_participation(
    smaller: int, larger: int
) -> None:
    """More participation is never less impact, for any pair of sizes.

    Args:
        smaller: One order size.
        larger: Another.
    """
    impact = SquareRootImpact(
        coefficient=Decimal("1"), exponent=TemporaryImpactExponent.square_root()
    )
    low, high = sorted((Decimal(smaller), Decimal(larger)))

    assert impact.fraction(Decimal("0.02"), low, Decimal(1_000_000)) <= impact.fraction(
        Decimal("0.02"), high, Decimal(1_000_000)
    )


def test_a_linear_temporary_impact_model_is_unconstructible() -> None:
    """The M6.1a pattern: the affordance is absent, not guarded."""
    with pytest.raises(InvariantViolationError, match="LINEAR temporary model"):
        TemporaryImpactExponent(Decimal(1))


@pytest.mark.parametrize("value", ["0.39", "0.71", "0", "1", "2", "-0.5"])
def test_an_exponent_outside_the_empirical_band_is_refused(value: str) -> None:
    """`skill.md` §12's band is ~0.4 to 0.7 and the type holds exactly that.

    Args:
        value: The rejected exponent.
    """
    with pytest.raises(InvariantViolationError, match="empirically supported band"):
        TemporaryImpactExponent(Decimal(value))


@pytest.mark.parametrize("value", ["0.4", "0.5", "0.6", "0.7"])
def test_the_empirical_band_itself_is_accepted(value: str) -> None:
    """The negative control, including Almgren 2005's and Kyle-Obizhaeva's ~0.6.

    Args:
        value: An accepted exponent.
    """
    assert TemporaryImpactExponent(Decimal(value)).value == Decimal(value)


def test_the_band_excludes_one_by_construction() -> None:
    """The upper bound is what makes linear-temporary unrepresentable."""
    assert Decimal(1) > MAX_TEMPORARY_EXPONENT
    assert Decimal("0.5") == SQUARE_ROOT_EXPONENT


def test_permanent_impact_has_no_exponent_at_all() -> None:
    """The conflation cannot happen in the other direction either.

    A permanent model with a configurable exponent could be made square-root,
    which is the same mistake facing the other way.
    """
    fields = {field.name for field in dataclasses.fields(LinearPermanentImpact)}

    assert fields == {"coefficient"}
    assert "exponent" not in fields


def test_the_two_impact_models_share_no_base_class() -> None:
    """Neither can be passed where the other is expected."""
    temporary_bases = set(SquareRootImpact.__mro__) - {object}
    permanent_bases = set(LinearPermanentImpact.__mro__) - {object}

    assert not temporary_bases & permanent_bases


def test_every_axiom_1_friction_is_named_and_separately_readable(
    model: CostModel,
) -> None:
    """An aggregate number cannot be sensitivity-tested per component.

    Args:
        model: The default model.
    """
    cost = _priced(model, Decimal(10_000))

    assert tuple(name for name, _ in cost.named_components()) == AXIOM_1_FRICTIONS
    assert all(value.amount > 0 for _, value in cost.named_components())


def test_the_total_is_derived_from_the_components(model: CostModel) -> None:
    """Stored alongside, the two could disagree; derived, they cannot.

    Args:
        model: The default model.
    """
    cost = _priced(model, Decimal(10_000))
    summed = Money.zero(USD)
    for _, component in cost.named_components():
        summed = summed + component

    assert cost.total == summed
    assert "total" not in {field.name for field in dataclasses.fields(TradeCost)}


def test_no_schedule_field_has_a_default() -> None:
    """An unset friction rate fails at construction; there is no silent zero.

    Asserted by inspecting every field rather than by omitting one at a call
    site: this holds for fields added later too, not just the one a test
    remembered to drop.
    """
    for field in dataclasses.fields(CostSchedule):
        assert field.default is dataclasses.MISSING, field.name
        assert field.default_factory is dataclasses.MISSING, field.name

    for parameter in inspect.signature(CostSchedule).parameters.values():
        assert parameter.default is inspect.Parameter.empty, parameter.name


def test_no_impact_parameter_has_a_default() -> None:
    """``Y`` and the permanent coefficient are configured, never invented."""
    for cls in (SquareRootImpact, LinearPermanentImpact):
        for parameter in inspect.signature(cls).parameters.values():
            assert parameter.default is inspect.Parameter.empty, (
                f"{cls.__name__}.{parameter.name}"
            )


def test_omitting_a_schedule_rate_fails_loudly() -> None:
    """The runtime half of the same claim.

    The constructor is reached through a ``Callable[..., CostSchedule]`` binding
    rather than directly: omitting a required argument inline is a static error,
    and silencing it would need a `type: ignore` contributing.md 13 forbids. The
    binding changes nothing at runtime, which is where the refusal happens.
    """
    construct: Callable[..., CostSchedule] = CostSchedule

    with pytest.raises(TypeError, match="slippage_rate"):
        construct(
            half_spread=Decimal("0.0005"),
            commission_rate=Decimal("0.0002"),
            exchange_fee_rate=Decimal("0.00003"),
            regulatory_fee_rate=Decimal("0.0000229"),
            tax_rate=Decimal("0.005"),
            tax_on_sells_only=False,
            financing_rate_annual=Decimal("0.05"),
        )


def test_a_negative_rate_is_refused(schedule: CostSchedule) -> None:
    """A rebate modelled as a negative cost subsidises every trade.

    Args:
        schedule: The base schedule.
    """
    with pytest.raises(InvariantViolationError, match="are negative"):
        dataclasses.replace(schedule, commission_rate=Decimal("-0.0001"))


def test_a_zero_impact_coefficient_is_refused() -> None:
    """Free trading at any size is the archetypal backtest lie."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        SquareRootImpact(
            coefficient=Decimal(0), exponent=TemporaryImpactExponent.square_root()
        )


def test_costs_are_money_and_money_refuses_a_float(model: CostModel) -> None:
    """`Money` never accepts a float, and no cost path hands it one.

    Args:
        model: The default model.
    """
    cost = _priced(model, Decimal(10_000))

    assert all(isinstance(value, Money) for _, value in cost.named_components())
    assert all(
        isinstance(value.amount, Decimal) for _, value in cost.named_components()
    )
    # Same `Callable[...]` binding, same reason: `Money` declares `Decimal`, so
    # passing a float inline is a static error rather than the runtime refusal
    # this test is about.
    construct: Callable[..., Money] = Money
    with pytest.raises(FloatPrecisionError):
        construct(amount=0.01, currency=USD)


def test_the_tax_applies_to_sells_only_when_configured_that_way(
    schedule: CostSchedule,
) -> None:
    """UK stamp duty is buy-side; some transaction taxes are sell-side.

    Args:
        schedule: The base schedule.
    """
    sells_only = CostModel(
        temporary=SquareRootImpact(
            coefficient=Decimal("1"), exponent=TemporaryImpactExponent.square_root()
        ),
        permanent=LinearPermanentImpact(coefficient=Decimal("0.1")),
        schedule=dataclasses.replace(schedule, tax_on_sells_only=True),
    )

    def priced(side: Side) -> TradeCost:
        """Price the same trade on one side or the other.

        Args:
            side: Buy or sell.

        Returns:
            The decomposed cost.
        """
        return sells_only.evaluate(
            price=Money.of("100", USD),
            quantity=Decimal(10_000),
            side=side,
            volatility=Decimal("0.02"),
            market_volume=Decimal(1_000_000),
            financed_days=Decimal(5),
        )

    bought = priced(Side.BUY)
    sold = priced(Side.SELL)

    assert bought.tax == Money.zero(USD)
    assert sold.tax.amount > 0


def test_financing_accrues_on_the_stated_basis(model: CostModel) -> None:
    """ACT/365, named rather than buried in a division.

    Args:
        model: The default model.
    """
    cost = _priced(model, Decimal(10_000))
    expected = (
        Decimal(100)
        * Decimal(10_000)
        * model.schedule.financing_rate_annual
        * Decimal(5)
        / FINANCING_DAYS_PER_YEAR
    )

    assert cost.financing.amount == expected


def test_a_zero_financed_period_costs_nothing(model: CostModel) -> None:
    """The boundary: an unfinanced trade accrues no financing.

    Args:
        model: The default model.
    """
    cost = model.evaluate(
        price=Money.of("100", USD),
        quantity=Decimal(10_000),
        side=Side.BUY,
        volatility=Decimal("0.02"),
        market_volume=Decimal(1_000_000),
        financed_days=Decimal(0),
    )

    assert cost.financing == Money.zero(USD)


def test_an_empty_market_is_refused_rather_than_priced_as_free(
    model: CostModel,
) -> None:
    """Participation is undefined at zero volume; zero impact would be a lie.

    Args:
        model: The default model.
    """
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        model.evaluate(
            price=Money.of("100", USD),
            quantity=Decimal(10_000),
            side=Side.BUY,
            volatility=Decimal("0.02"),
            market_volume=Decimal(0),
            financed_days=Decimal(0),
        )


def test_a_non_positive_price_is_refused(model: CostModel) -> None:
    """A cost expressed as a fraction of zero notional is not a cost.

    Args:
        model: The default model.
    """
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        model.evaluate(
            price=Money.of("0", USD),
            quantity=Decimal(10_000),
            side=Side.BUY,
            volatility=Decimal("0.02"),
            market_volume=Decimal(1_000_000),
            financed_days=Decimal(0),
        )


def test_a_negative_quantity_is_refused(model: CostModel) -> None:
    """Direction is the side, not the sign of the size.

    Args:
        model: The default model.
    """
    with pytest.raises(InvariantViolationError, match="non-negative"):
        _priced(model, Decimal(-1))


@settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(
    quantity=st.integers(min_value=0, max_value=100_000),
    volume=st.integers(min_value=1, max_value=10_000_000),
    days=st.integers(min_value=0, max_value=365),
)
def test_total_cost_is_never_negative(
    model: CostModel, quantity: int, volume: int, days: int
) -> None:
    """Every friction reduces expected value, for every reachable input.

    Args:
        model: The default model.
        quantity: Order size.
        volume: Market volume.
        days: Financing period.
    """
    cost = model.evaluate(
        price=Money.of("100", USD),
        quantity=Decimal(quantity),
        side=Side.BUY,
        volatility=Decimal("0.02"),
        market_volume=Decimal(volume),
        financed_days=Decimal(days),
    )

    assert cost.total.amount >= 0


@pytest.mark.parametrize("code", ["USD", "EUR", "JPY"])
def test_costs_carry_the_price_currency(model: CostModel, code: str) -> None:
    """A cost is denominated in the currency of the trade that incurred it.

    Args:
        model: The default model.
        code: The currency to price in.
    """
    currency = Currency(code)
    cost = model.evaluate(
        price=Money.of("100", currency),
        quantity=Decimal(10_000),
        side=Side.BUY,
        volatility=Decimal("0.02"),
        market_volume=Decimal(1_000_000),
        financed_days=Decimal(0),
    )

    assert {value.currency for _, value in cost.named_components()} == {currency}
    assert cost.total.currency is currency


def test_a_cost_spanning_two_currencies_is_unconstructible() -> None:
    """Summing them would need an exchange rate, which would be invented."""
    usd = Money.of("1", USD)
    eur = Money.of("1", Currency("EUR"))

    with pytest.raises(InvariantViolationError, match="span"):
        TradeCost(
            spread=usd,
            commission=eur,
            exchange_fee=usd,
            regulatory_fee=usd,
            tax=usd,
            financing=usd,
            slippage=usd,
            temporary_impact=usd,
            permanent_impact=usd,
            golden_master_safe=True,
        )


def test_a_negative_component_is_unconstructible() -> None:
    """A negative friction would make the backtest profit from trading."""
    usd = Money.of("1", USD)

    with pytest.raises(InvariantViolationError, match="are negative"):
        TradeCost(
            spread=Money.of("-1", USD),
            commission=usd,
            exchange_fee=usd,
            regulatory_fee=usd,
            tax=usd,
            financing=usd,
            slippage=usd,
            temporary_impact=usd,
            permanent_impact=usd,
            golden_master_safe=True,
        )


def digest_of(cost: TradeCost) -> str:
    """Hash a decomposed cost, component by component.

    Args:
        cost: The cost to hash.

    Returns:
        A hexadecimal SHA-256 digest.
    """
    running = hashlib.sha256()
    for name, value in cost.named_components():
        running.update(f"{name}={value.amount}\n".encode())
    return running.hexdigest()


def test_repeated_evaluation_is_bit_identical(model: CostModel) -> None:
    """`skill.md` §17: the same inputs must produce the same number, always.

    Args:
        model: The default model.
    """
    assert digest_of(_priced(model, Decimal(10_000))) == digest_of(
        _priced(model, Decimal(10_000))
    )


def test_the_default_path_is_marked_reproducible_and_the_swept_one_is_not(
    schedule: CostSchedule,
) -> None:
    """The §0.2 marking rides on the value, not on a comment.

    Args:
        schedule: The base schedule.
    """
    exact = CostModel(
        temporary=SquareRootImpact(
            coefficient=Decimal("1"), exponent=TemporaryImpactExponent.square_root()
        ),
        permanent=LinearPermanentImpact(coefficient=Decimal("0.1")),
        schedule=schedule,
    )
    swept = CostModel(
        temporary=SquareRootImpact(
            coefficient=Decimal("1"), exponent=TemporaryImpactExponent(Decimal("0.6"))
        ),
        permanent=LinearPermanentImpact(coefficient=Decimal("0.1")),
        schedule=schedule,
    )

    assert exact.is_golden_master_safe
    assert not swept.is_golden_master_safe
    assert _priced(exact, Decimal(10_000)).golden_master_safe
    assert not _priced(swept, Decimal(10_000)).golden_master_safe


def test_decimal_sqrt_and_decimal_pow_agree_at_one_half() -> None:
    """The branch is an exactness choice, not a different formula.

    At δ = 1/2 the two spellings give the same digits on this build; the reason
    to take ``sqrt`` is that the specification *guarantees* it, while it permits
    ``pow`` with a non-integer exponent to be one ulp off.
    """
    participation = Decimal(250_000) / Decimal(10_000_000)

    assert participation.sqrt() == participation ** Decimal("0.5")


def test_a_negative_financed_period_is_refused(model: CostModel) -> None:
    """Financing runs forward; a negative period would rebate the trade.

    Args:
        model: The default model.
    """
    with pytest.raises(InvariantViolationError, match="non-negative"):
        model.evaluate(
            price=Money.of("100", USD),
            quantity=Decimal(10_000),
            side=Side.BUY,
            volatility=Decimal("0.02"),
            market_volume=Decimal(1_000_000),
            financed_days=Decimal(-1),
        )


def test_a_negative_permanent_coefficient_is_refused() -> None:
    """Buying that moves the price down is not a cost model."""
    with pytest.raises(InvariantViolationError, match="non-negative"):
        LinearPermanentImpact(coefficient=Decimal("-0.1"))


def test_a_zero_permanent_coefficient_is_allowed() -> None:
    """The negative control: an instrument with no lasting footprint is legal.

    Unlike ``Y``, γ may legitimately be zero — permanent impact is the part some
    venues and instruments genuinely do not exhibit. That asymmetry is why the
    two coefficients are validated differently.
    """
    assert LinearPermanentImpact(coefficient=Decimal(0)).fraction(
        Decimal(1_000), Decimal(1_000_000)
    ) == Decimal(0)


def test_a_negative_volatility_is_refused() -> None:
    """Volatility is a magnitude; a negative one is not a smaller market."""
    impact = SquareRootImpact(
        coefficient=Decimal("1"), exponent=TemporaryImpactExponent.square_root()
    )

    with pytest.raises(InvariantViolationError, match="non-negative"):
        impact.fraction(Decimal("-0.02"), Decimal(1_000), Decimal(1_000_000))
