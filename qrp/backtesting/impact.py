"""Market impact: square-root **temporary**, linear **permanent**.

`architecture.md` §8.2 states both halves in one sentence, and conflating them is
the mistake this module is shaped to prevent:

    square-root law ``I ≈ Y·σ·√(Q/V)`` (temporary impact exponent ≈ 0.5), plus
    **linear permanent impact per Almgren-Chriss**.

So *"linear impact is forbidden"* means **linear temporary impact is
unrepresentable**. Linear *permanent* impact is correct and required. The two are
separately typed here, share no base class, and neither can stand in for the
other — a reader who conflates them will think the model is wrong, and a caller
who conflates them will price large orders as though they were small ones.

The exponent
------------

`skill.md` §12 gives the honest picture: the empirical exponent runs roughly
**0.4 to 0.7**, with Almgren et al. (2005) ≈ 0.6 and Kyle & Obizhaeva (2016) ≈
0.6. Sato & Kanazawa (*Phys. Rev. Lett.* 135, 257401, 2025; arXiv:2411.13965),
using **all trading accounts for all liquid Tokyo Stock Exchange stocks over
eight years**, find δ = 1/2 within statistical errors at both the individual-stock
and individual-trader level, rejecting the Gabaix-Gopikrishnan-Plerou-Stanley and
Farmer-Gerig-Lillo-Waelbroeck non-universality models.

**δ = 1/2 is therefore the default.** The exponent is configurable *only* so that
`skill.md` §11's required sensitivity-to-cost-assumptions can be run, and
:class:`TemporaryImpactExponent` admits only the empirically supported band.
**One is not in that band**, so a linear temporary model has no expression.

Reproducibility, and why the default path is exact
--------------------------------------------------

Everything here is ``Decimal``. **No float appears anywhere in this module.**
That matters more than it might look:

* ``Decimal.sqrt()`` is documented as *"correctly rounded using the
  ROUND_HALF_EVEN rounding mode"*, and CPython's ``decimal`` is libmpdec, a
  software implementation of the General Decimal Arithmetic specification. Its
  result is therefore a function of the inputs and the context precision alone —
  identical on every platform, with no libm involved.
* ``Decimal.__pow__`` with a **non-integer** exponent is not in that class. The
  General Decimal Arithmetic specification defines ``power`` with a non-integral
  exponent as inexact and *almost always* correctly rounded, which permits a
  one-ulp difference. It is deterministic for one libmpdec version and is **not**
  guaranteed across versions.

So the δ = 1/2 path reaches ``sqrt`` and the configurable path reaches ``pow``,
and that is exactly the line P8.1c's golden master has to respect.
:attr:`TemporaryImpactExponent.is_golden_master_safe` carries the distinction on
the value itself, and it propagates to every cost computed from it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.core.exceptions import InvariantViolationError

#: The exponent Sato & Kanazawa (2025) confirm across eight years of Tokyo Stock
#: Exchange data, at both stock and trader level. The default, and the only value
#: that reaches ``Decimal.sqrt``.
SQUARE_ROOT_EXPONENT: Final = Decimal("0.5")

#: The lower end of `skill.md` §12's stated empirical range.
MIN_TEMPORARY_EXPONENT: Final = Decimal("0.4")

#: The upper end. **Deliberately below one**: a temporary-impact exponent of one
#: is a linear model, `skill.md` §12 names linear impact for large size as an
#: anti-pattern, and `architecture.md` §8.2 reserves linearity for *permanent*
#: impact. Excluding it here is what makes a linear temporary model
#: unconstructible rather than merely discouraged.
MAX_TEMPORARY_EXPONENT: Final = Decimal("0.7")


@dataclass(frozen=True, slots=True)
class TemporaryImpactExponent:
    """The δ in ``I ≈ Y·σ·(Q/V)^δ``, bounded to the empirical band.

    **A linear temporary model is unconstructible.** ``δ = 1`` lies outside
    ``[0.4, 0.7]`` and the constructor refuses it, so no call site has to
    remember not to reach for it.

    Attributes:
        value: The exponent, in ``[0.4, 0.7]``.

    Raises:
        InvariantViolationError: If the exponent is outside the band.
    """

    value: Decimal

    def __post_init__(self) -> None:
        """Refuse an exponent outside `skill.md` §12's empirical range.

        Raises:
            InvariantViolationError: If outside ``[0.4, 0.7]``.
        """
        if not (MIN_TEMPORARY_EXPONENT <= self.value <= MAX_TEMPORARY_EXPONENT):
            raise InvariantViolationError(
                f"a temporary-impact exponent of {self.value} lies outside the "
                f"empirically supported band [{MIN_TEMPORARY_EXPONENT}, "
                f"{MAX_TEMPORARY_EXPONENT}]. skill.md 12 reports estimates from "
                f"~0.4 to 0.7 (Almgren et al. 2005 ~0.6; Kyle & Obizhaeva 2016 "
                f"~0.6) and Sato & Kanazawa (2025) confirm delta = 1/2 across "
                f"eight years of Tokyo Stock Exchange data. In particular an "
                f"exponent of 1 is a LINEAR temporary model, which skill.md 12 "
                f"names an anti-pattern because it drastically underestimates the "
                f"cost of large orders -- architecture.md 8.2 reserves linearity "
                f"for PERMANENT impact, which LinearPermanentImpact provides."
            )

    @classmethod
    def square_root(cls) -> TemporaryImpactExponent:
        """Return δ = 1/2, the default and the only exact path.

        Returns:
            The square-root exponent.
        """
        return cls(SQUARE_ROOT_EXPONENT)

    @property
    def is_golden_master_safe(self) -> bool:
        """Whether this exponent's arithmetic is bit-reproducible.

        ``True`` only at δ = 1/2, which reaches ``Decimal.sqrt`` — correctly
        rounded, and a function of the inputs and precision alone. Any other
        value reaches ``Decimal.__pow__`` with a non-integer exponent, which the
        specification permits to be one ulp off.

        Returns:
            Whether the value is exactly one half.
        """
        return self.value == SQUARE_ROOT_EXPONENT


@dataclass(frozen=True, slots=True)
class SquareRootImpact:
    """Temporary impact: ``I = Y·σ·(Q/V)^δ``, as a fraction of price.

    `skill.md` §12 calls the square-root law *"one of the most robust
    regularities in finance, holding across equities, futures, options, and
    crypto, across decades and venues"*, and draws the consequence this class
    exists to enforce: **capacity is bounded by the √-law**, so participation and
    horizon must be planned rather than assumed away.

    Attributes:
        coefficient: ``Y``, of order unity per `skill.md` §12. **No default** —
            it is calibrated against real execution data this repository does not
            have, so it is configured and nothing here invents one.
        exponent: δ. Defaults to nothing; pass
            :meth:`TemporaryImpactExponent.square_root` for the standard law.

    Raises:
        InvariantViolationError: If the coefficient is not strictly positive.
    """

    coefficient: Decimal
    exponent: TemporaryImpactExponent

    def __post_init__(self) -> None:
        """Refuse a non-positive coefficient.

        Raises:
            InvariantViolationError: If ``Y`` is not strictly positive.
        """
        if self.coefficient <= 0:
            raise InvariantViolationError(
                f"the impact coefficient Y must be strictly positive; got "
                f"{self.coefficient}. skill.md 12 puts Y at order unity; a zero "
                f"coefficient asserts that trading is free at any size, which is "
                f"the archetypal way a backtest lies (skill.md 11)."
            )

    @property
    def is_golden_master_safe(self) -> bool:
        """Whether this model's arithmetic is bit-reproducible.

        Returns:
            The exponent's own answer; nothing else here is inexact.
        """
        return self.exponent.is_golden_master_safe

    def fraction(
        self, volatility: Decimal, quantity: Decimal, market_volume: Decimal
    ) -> Decimal:
        """Return temporary impact as a fraction of price.

        At δ = 1/2 this evaluates ``Decimal.sqrt``, which is correctly rounded.
        At any other exponent it evaluates ``Decimal.__pow__``, which is not, and
        :attr:`is_golden_master_safe` says so.

        Args:
            volatility: σ, the instrument's volatility over the trading horizon.
            quantity: ``Q``, the metaorder size in the same units as the volume.
            market_volume: ``V``, market volume over the same horizon.

        Returns:
            Impact as a fraction of price, non-negative.

        Raises:
            InvariantViolationError: If volatility is negative, quantity is
                negative, or volume is not strictly positive. A zero volume makes
                participation undefined, and returning zero impact there would
                price an infinitely large order in an empty market as free.
        """
        participation = _participation(quantity, market_volume, volatility)
        if self.exponent.is_golden_master_safe:
            scaled = participation.sqrt()
        else:
            scaled = participation**self.exponent.value
        return self.coefficient * volatility * scaled


@dataclass(frozen=True, slots=True)
class LinearPermanentImpact:
    """Permanent impact: ``I = γ·(Q/V)``, as a fraction of price.

    **Linear by design, per Almgren-Chriss and `architecture.md` §8.2.** This is
    the half of the model where linearity is *correct*, and it is a separate type
    from :class:`SquareRootImpact` with no shared base, so neither can be passed
    where the other is expected.

    There is deliberately **no exponent field**. A permanent-impact model with a
    configurable exponent could be made square-root, which would be the same
    conflation facing the other way.

    Attributes:
        coefficient: ``γ``. **No default**, for the same reason ``Y`` has none.

    Raises:
        InvariantViolationError: If the coefficient is negative.
    """

    coefficient: Decimal

    def __post_init__(self) -> None:
        """Refuse a negative coefficient.

        Raises:
            InvariantViolationError: If γ is negative.
        """
        if self.coefficient < 0:
            raise InvariantViolationError(
                f"the permanent-impact coefficient must be non-negative; got "
                f"{self.coefficient}. Negative permanent impact asserts that "
                f"buying moves the price down, which is not a cost model."
            )

    @property
    def is_golden_master_safe(self) -> bool:
        """Whether this model's arithmetic is bit-reproducible.

        Returns:
            Always ``True``: multiplication and division are correctly rounded.
        """
        return True

    def fraction(self, quantity: Decimal, market_volume: Decimal) -> Decimal:
        """Return permanent impact as a fraction of price.

        Args:
            quantity: ``Q``, the metaorder size.
            market_volume: ``V``, market volume over the same horizon.

        Returns:
            Impact as a fraction of price, non-negative.

        Raises:
            InvariantViolationError: If quantity is negative or volume is not
                strictly positive.
        """
        return self.coefficient * _participation(quantity, market_volume, Decimal(0))


def _participation(
    quantity: Decimal, market_volume: Decimal, volatility: Decimal
) -> Decimal:
    """Return ``Q / V`` after validating all three inputs.

    Shared by both impact models so the validation cannot drift between them —
    two copies of a bounds check are two chances to disagree.

    Args:
        quantity: ``Q``, non-negative.
        market_volume: ``V``, strictly positive.
        volatility: σ, non-negative. Passed even where unused so one function
            validates the whole input triple.

    Returns:
        The participation rate.

    Raises:
        InvariantViolationError: If any input is out of range.
    """
    if quantity < 0:
        raise InvariantViolationError(
            f"an order quantity must be non-negative; got {quantity}. Direction "
            f"is the order's side, not the sign of its size."
        )
    if volatility < 0:
        raise InvariantViolationError(
            f"volatility must be non-negative; got {volatility}."
        )
    if market_volume <= 0:
        raise InvariantViolationError(
            f"market volume must be strictly positive; got {market_volume}. "
            f"Participation is undefined in an empty market, and returning zero "
            f"impact there would price an arbitrarily large order as free -- "
            f"skill.md 12: capacity is bounded by the square-root law."
        )
    return quantity / market_volume
