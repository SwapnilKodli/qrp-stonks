"""Net-of-cost returns, their moments, and the raw Sharpe that cannot decide.

`skill.md` §13 makes two demands that this module exists to make structural:
*"always report net-of-cost"*, and *"prefer Deflated Sharpe for go/no-go
decisions"* — which is a preference only if raw Sharpe is still reachable, and a
guarantee if it is not.

Net of cost, from the event-driven tier only
--------------------------------------------

`architecture.md` §8.1: the event-driven engine is *"the only engine whose
results feed DSR/PBO gates"*. :func:`net_of_cost` is the single constructor of
:class:`NetReturnSeries`, and it calls
:func:`~qrp.backtesting.golden.require_event_driven` on whatever it is handed.
A :class:`~qrp.backtesting.screen.ScreenResult` is refused **by type**, with the
reason: the screen prices with one blended rate that omits the square-root impact
term, so it is systematically optimistic about size.

That check is possible here and was not possible in ``qrp.ml.validation``.
`.importlinter` contract 2 places ``optimization`` directly **above**
``backtesting``, so this package can see both tiers' result types; ``ml`` sits
below both and can see neither. P8.2 recorded that gap and named this package as
where it closes.

**No second cost model.** The costs subtracted here are the ones P8.1b's
:class:`~qrp.backtesting.costs.CostModel` already measured and the run already
carries. This module divides them by capital; it does not price anything.

Raw Sharpe is a diagnostic
--------------------------

There is exactly one Sharpe type here — :class:`SharpeDiagnostic` — and it has no
ordering, no ``__bool__``, no ``passes``, and no ``evaluate``. Nothing in
:mod:`qrp.optimization.gates` accepts one. It is the M6.1a pattern that made
mean-variance optimisation unspellable, and the same pattern that made
:class:`~qrp.risk.measures.ValueAtRisk` unable to bind a limit: **the number
still exists and is still reported; what is removed is the path from it to a
decision.**

`skill.md` §11 is explicit about why: *"Report DSR, not raw Sharpe, for any
strategy selected from many trials."* A Sharpe that can be compared to a
threshold will eventually be compared to one.

Conventions, stated because they change the numbers
----------------------------------------------------

* Sharpe is **per-observation and not annualised**. Annualising requires a
  periods-per-year figure this module has no way to know, and the Deflated Sharpe
  formula in :mod:`qrp.optimization.metrics` is defined on the per-observation
  ratio. Annualising one input and not the other is a silent error of ``√252``.
* The standard deviation uses **ddof = 1**. The t-statistic and the Sharpe are
  then consistent: ``t = SR · √T``.
* The risk-free rate is **not** subtracted here. `skill.md` §13 defines Sharpe on
  excess return; supplying an already-excess gross series is the caller's job,
  and doing it here would require a rate series this module cannot source
  point-in-time.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from qrp.backtesting.golden import require_event_driven
from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Money

#: The fewest observations a Sharpe may be computed from. **Two**, because the
#: sample standard deviation at ddof = 1 divides by ``T - 1``. This is a floor on
#: arithmetic validity and emphatically not a floor on *statistical* validity;
#: the Deflated Sharpe is what carries sample length into the decision.
MIN_OBSERVATIONS = 2


@dataclass(frozen=True, slots=True)
class NetReturnSeries:
    """Per-period returns with the event-driven run's measured costs removed.

    Attributes:
        values: Net returns, one per period, in the run's delivery order.
        cost_drag: Total cost subtracted, as a fraction of capital. Carried so a
            report can state how much of the gross edge the costs took — the
            figure `skill.md` §11 calls *"the most common way retail-grade
            backtests lie"* when it is missing.
        events_delivered: The run's event count, kept as the provenance stamp of
            which event-driven run these returns were netted against.

    Raises:
        InvariantViolationError: If fewer than :data:`MIN_OBSERVATIONS` values.
    """

    values: tuple[Decimal, ...]
    cost_drag: Decimal
    events_delivered: int

    def __post_init__(self) -> None:
        """Refuse a series too short to have a second moment.

        Raises:
            InvariantViolationError: If fewer than :data:`MIN_OBSERVATIONS`.
        """
        if len(self.values) < MIN_OBSERVATIONS:
            raise InvariantViolationError(
                f"a net return series needs at least {MIN_OBSERVATIONS} "
                f"observations; got {len(self.values)}. A standard deviation at "
                f"ddof = 1 divides by T - 1, so one observation has no dispersion "
                f"and a Sharpe computed from it would be a division by zero "
                f"presented as an infinite ratio."
            )

    @property
    def observations(self) -> int:
        """Return the sample length.

        Returns:
            How many periods the series holds.
        """
        return len(self.values)


def net_of_cost(
    gross: Sequence[Decimal], run: object, capital: Money
) -> NetReturnSeries:
    """Net a gross return series against an event-driven run's measured costs.

    **The provenance seam.** `architecture.md` §8.1 permits only the event-driven
    tier to feed a DSR or PBO gate, and this is the one constructor of the type
    those gates consume. ``run`` is annotated ``object`` for the reason
    :func:`~qrp.backtesting.golden.require_event_driven` gives: a caller who has
    lost track of which tier produced a result is the caller this must stop, and
    a narrower annotation would only stop the ones who already knew.

    Args:
        gross: Gross per-period returns, as fractions of capital, aligned one to
            one with the run's delivered rows.
        run: The backtest result whose costs are subtracted. Must be a
            :class:`~qrp.backtesting.golden.ReferenceRun`.
        capital: The capital base the returns and costs are fractions of.

    Returns:
        The net series, with its cost drag and its provenance stamp.

    Raises:
        InvariantViolationError: If ``run`` did not come from the event-driven
            tier, if the gross series does not align with the run's rows, or if
            the capital base is not strictly positive.
    """
    reference = require_event_driven(run)
    if len(gross) != len(reference.rows):
        raise InvariantViolationError(
            f"the gross return series has {len(gross)} periods and the run "
            f"delivered {len(reference.rows)} rows. Netting misaligned series "
            f"subtracts one period's cost from another period's return, which "
            f"produces a plausible number from an incorrect pairing."
        )
    if capital.amount <= 0:
        raise InvariantViolationError(
            f"the capital base must be strictly positive; got {capital}. Costs "
            f"are converted to return fractions by dividing by it."
        )
    costs = tuple(Decimal(row.total_cost) / capital.amount for row in reference.rows)
    return NetReturnSeries(
        values=tuple(period - cost for period, cost in zip(gross, costs, strict=True)),
        cost_drag=sum(costs, Decimal(0)),
        events_delivered=reference.events_delivered,
    )


@dataclass(frozen=True, slots=True)
class SharpeDiagnostic:
    """The raw Sharpe ratio and the moments a deflation needs — **a diagnostic**.

    This type deliberately has **no ordering, no** ``__bool__``**, no**
    ``passes`` **and no** ``evaluate``. It cannot be compared to a threshold and
    nothing in :mod:`qrp.optimization.gates` accepts one, so there is no path
    from here to a verdict. `skill.md` §11: report DSR, not raw Sharpe, for
    anything selected from many trials.

    The skewness and kurtosis are carried because the Deflated Sharpe needs them,
    and because `skill.md` §13 names normality as the raw Sharpe's blind spot —
    a Sharpe reported without them hides exactly the assumption it rests on.

    Attributes:
        value: Mean over standard deviation, per observation, not annualised.
        observations: The sample length.
        skewness: Third standardised moment of the returns.
        kurtosis: Fourth standardised moment, **not** excess — a Gaussian sample
            gives 3, not 0. The Deflated Sharpe formula is stated in this form
            and converting at the wrong end is a silent error of one.
    """

    value: Decimal
    observations: int
    skewness: Decimal
    kurtosis: Decimal

    def __post_init__(self) -> None:
        """Refuse a diagnostic whose sample cannot carry a second moment.

        Enforced here rather than guarded downstream: the Deflated Sharpe scales
        by ``√(T - 1)``, and removing the affordance is cheaper than checking for
        it at every consumer.

        Raises:
            InvariantViolationError: If fewer than :data:`MIN_OBSERVATIONS`.
        """
        if self.observations < MIN_OBSERVATIONS:
            raise InvariantViolationError(
                f"a Sharpe diagnostic needs at least {MIN_OBSERVATIONS} "
                f"observations; got {self.observations}. The Deflated Sharpe "
                f"scales the excess over the expected maximum by sqrt(T - 1), "
                f"which is zero at T = 1 -- so a one-observation Sharpe deflates "
                f"to exactly one half whatever the returns were."
            )


def sharpe_ratio(series: NetReturnSeries) -> SharpeDiagnostic:
    """Compute the raw Sharpe and the moments it needs to be deflated.

    Args:
        series: The net-of-cost returns.

    Returns:
        The diagnostic. **Not a decision**, and not convertible into one.

    Raises:
        InvariantViolationError: If the returns have zero dispersion. A constant
            series has an undefined Sharpe, and returning an arbitrarily large
            one would present a division by zero as an exceptional strategy.
    """
    size = Decimal(series.observations)
    mean = sum(series.values, Decimal(0)) / size
    deviations = tuple(value - mean for value in series.values)
    variance = sum((deviation**2 for deviation in deviations), Decimal(0)) / (
        size - Decimal(1)
    )
    if variance <= 0:
        raise InvariantViolationError(
            f"the return series has zero dispersion over {series.observations} "
            f"observations, so its Sharpe ratio is undefined. A constant series "
            f"is not an infinitely good strategy; it is a series with no risk "
            f"measured, which usually means the costs or the returns did not "
            f"arrive."
        )
    deviation = variance.sqrt()
    population = sum((value - mean) ** 2 for value in series.values) / size
    scale = population.sqrt()
    third = sum(((value - mean) ** 3 for value in series.values), Decimal(0)) / size
    fourth = sum(((value - mean) ** 4 for value in series.values), Decimal(0)) / size
    return SharpeDiagnostic(
        value=mean / deviation,
        observations=series.observations,
        skewness=third / scale**3,
        kurtosis=fourth / scale**4,
    )
