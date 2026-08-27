"""Factor return attribution — `skill.md` §19.3's second instrument.

§19.3: *"decompose realized PnL into factor exposures x factor returns plus a
residual (specific) term, so that a drawdown can be diagnosed as factor (beta
you were paid to hold, §8 Ilmanen) versus alpha decay (§19.5)."*

.. code-block:: text

    realised = sum over factors of (exposure_k * factor_return_k) + specific

The residual is derived, never supplied
----------------------------------------

:attr:`FactorAttribution.specific` is computed as ``realised - sum(...)``.
There is no argument through which a caller can state it, so it cannot be
asserted independently of the factors that leave it over. This matters because
the residual is the number people want to be alpha.

**It is not called alpha, and there is no field or method here that is.** The
residual is *everything the factor set does not span*: add a factor and it
shrinks, mis-estimate an exposure and it absorbs the error. `skill.md` §19.5's
distinction between alpha decay and an ordinary drawdown is a **sample-size**
question that this decomposition does not answer and is not evidence for.

The exposure must be knowable before the return it explains
-------------------------------------------------------------

An exposure fitted over the same window it explains is in-sample, and the
residual then absorbs the fitting error and looks like skill. This is
look-ahead wearing an attribution's clothes, so it is refused rather than
warned about: every :class:`FactorExposure` carries an ``estimated_asof``, and
:func:`factor_attribution` refuses one estimated after the period began.

That is the platform's ``asof ≡ decision_ts`` rule (`architecture.md` §5.2)
applied to a diagnostic, and it is the one place a diagnostic can leak into a
decision — a drawdown diagnosed as *factor* rather than *alpha decay* is a
reason to keep a book running.

Where it stops being valid — `skill.md` Core Axiom 5
------------------------------------------------------

* **The factor set is a choice and the residual is its complement.** A book
  with a large specific term under a three-factor model may have none under a
  five-factor one. The residual measures the model, not the manager.
* **Correlated factors split their contribution arbitrarily.** §19.3 makes this
  point about SHAP and it is the same defect here: `skill.md` §7's ten momentum
  indicators are roughly one factor, and a decomposition over all ten
  distributes one contribution across ten columns in whatever way the exposures
  happened to be estimated.
* **Exposures are inputs, not fitted here.** Fitting them inside the
  attribution would make the residual an artefact of this module's estimator
  and would be a second implementation of something `qrp.ml` owns.
* **It is one period, and linear.** No compounding, no chain-linking, no
  interaction between factors.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.optimization import PanelMetric

#: The fewest factors a decomposition says anything with. **One.** With none,
#: the residual is the whole realised return and the report would say "all of it
#: is specific" about a decomposition that was never performed.
MIN_FACTORS = 1


@dataclass(frozen=True, slots=True)
class FactorExposure:
    """One factor, the book's loading on it, and that factor's realised return.

    Attributes:
        factor: The factor's name.
        exposure: The book's loading. Supplied, never fitted here.
        factor_return: What the factor returned over the period.
        estimated_asof: When the exposure was estimated. UTC, and it must be at
            or before the period it explains — see :func:`factor_attribution`.
        estimation_note: How it was estimated and over what window. Required and
            non-blank: an exposure whose provenance nobody wrote down cannot be
            checked for the in-sample fit that would make the residual look like
            skill.

    Raises:
        InvariantViolationError: If the name or the note is blank, or the
            timestamp is not UTC.
    """

    factor: str
    exposure: Decimal
    factor_return: Decimal
    estimated_asof: Timestamp
    estimation_note: str

    def __post_init__(self) -> None:
        """Refuse an unnamed or unexplained exposure.

        Raises:
            InvariantViolationError: If a text field is blank or the timestamp
                is not UTC.
        """
        if not self.factor.strip():
            raise InvariantViolationError("a factor exposure needs a factor name.")
        if not self.estimation_note.strip():
            raise InvariantViolationError(
                f"the exposure to {self.factor!r} has no recorded estimation "
                f"note. An exposure fitted over the window it explains makes the "
                f"residual absorb the fit and look like skill, and without a "
                f"note nobody can tell whether that is what happened."
            )
        require_utc(self.estimated_asof, "estimated_asof")

    @property
    def contribution(self) -> Decimal:
        """Return this factor's contribution to the realised return.

        Returns:
            ``exposure * factor_return``.
        """
        return self.exposure * self.factor_return


@dataclass(frozen=True, slots=True)
class FactorAttribution:
    """Realised return split into factor contributions and what is left over.

    Attributes:
        contributions: One ``(factor, contribution)`` pair per factor, in the
            order supplied.
        specific: The residual. **Derived, never supplied** — see the module
            docstring on why it is not called alpha.
        realised: The return being decomposed, net of cost.
        period_start: The start of the period. UTC.
        period_end: The end of the period. UTC.
        factors_note: What the factor set is and what it deliberately omits.
            Required and non-blank, because the residual is the complement of
            this set and means nothing without it.

    Raises:
        InvariantViolationError: If the contributions plus the residual do not
            reconstruct the realised return exactly, or if the note is blank.
    """

    contributions: tuple[tuple[str, Decimal], ...]
    specific: Decimal
    realised: Decimal
    period_start: Timestamp
    period_end: Timestamp
    factors_note: str

    def __post_init__(self) -> None:
        """Refuse a decomposition that does not add up.

        Raises:
            InvariantViolationError: If the identity fails or the note is blank.
        """
        if not self.factors_note.strip():
            raise InvariantViolationError(
                "a factor attribution needs a note saying what the factor set "
                "is. The residual is that set's complement -- 'specific' means "
                "'not spanned by these factors' and nothing at all without them."
            )
        explained = sum((value for _, value in self.contributions), Decimal(0))
        if explained + self.specific != self.realised:
            raise InvariantViolationError(
                f"the decomposition does not reconstruct the realised return: "
                f"factors explain {explained}, the residual is {self.specific}, "
                f"and the two sum to {explained + self.specific} against a "
                f"realised {self.realised}."
            )

    @property
    def explained(self) -> Decimal:
        """Return the part the factor set accounts for.

        Returns:
            The sum of the factor contributions.
        """
        return sum((value for _, value in self.contributions), Decimal(0))

    def panel(self) -> tuple[PanelMetric, ...]:
        """Render the decomposition as `skill.md` §13 panel metrics.

        Returns:
            One metric per factor, plus the explained total and the residual,
            each carrying what it does not see.
        """
        per_factor = tuple(
            PanelMetric(
                name=f"factor-contribution:{factor}",
                value=value,
                blind_spot=(
                    f"exposure times factor return, linear and one period. "
                    f"Correlated factors split one contribution across several "
                    f"columns arbitrarily (skill.md 7: ten momentum indicators "
                    f"are roughly one factor), so this column's size is partly a "
                    f"property of what else is in the set: {self.factors_note}"
                ),
            )
            for factor, value in self.contributions
        )
        return (
            *per_factor,
            PanelMetric(
                name="factor-explained",
                value=self.explained,
                blind_spot=(
                    "what THIS factor set spans. A different set moves it "
                    "without the book changing, and skill.md 8's point stands: "
                    "beta you were paid to hold is still a return, it is just "
                    "not evidence of skill."
                ),
            ),
            PanelMetric(
                name="specific-return",
                value=self.specific,
                blind_spot=(
                    "everything the factor set does not span -- NOT alpha. Add a "
                    "factor and it shrinks; mis-estimate an exposure and it "
                    "absorbs the error. skill.md 19.5 makes alpha decay a "
                    "sample-size question, which this number is not evidence "
                    "about in either direction."
                ),
            ),
        )


def factor_attribution(
    realised: Decimal,
    exposures: tuple[FactorExposure, ...],
    period_start: Timestamp,
    period_end: Timestamp,
    factors_note: str,
) -> FactorAttribution:
    """Decompose a realised return into factor contributions and a residual.

    Args:
        realised: The return being decomposed, **net of cost**.
        exposures: The factor loadings and factor returns.
        period_start: The start of the period the return was realised over. UTC.
        period_end: The end of it. UTC.
        factors_note: What the factor set is and what it omits.

    Returns:
        The decomposition, with the residual derived rather than supplied.

    Raises:
        InvariantViolationError: If there are no factors, if a factor repeats,
            if the period is not ordered, or if any exposure was estimated
            **after** the period began. The last is the load-bearing one: an
            exposure fitted over the window it explains makes the residual
            absorb the fit, and a drawdown then reads as *factor* rather than
            *alpha decay* on the strength of a look-ahead.
    """
    require_utc(period_start, "period_start")
    require_utc(period_end, "period_end")
    if period_end <= period_start:
        raise InvariantViolationError(
            f"the attribution period ends at {period_end.isoformat()}, at or "
            f"before its start {period_start.isoformat()}. A return realised "
            f"over no elapsed time is not one."
        )
    if len(exposures) < MIN_FACTORS:
        raise InvariantViolationError(
            f"a factor attribution needs at least {MIN_FACTORS} factor. With "
            f"none the residual is the whole realised return, and the report "
            f"would say 'all of it is specific' about a decomposition that was "
            f"never performed."
        )
    names = [exposure.factor for exposure in exposures]
    if len(set(names)) != len(names):
        raise InvariantViolationError(
            f"the factor set repeats a factor: "
            f"{sorted({name for name in names if names.count(name) > 1})}. One "
            f"factor entered twice is counted twice, and the residual absorbs "
            f"the difference."
        )
    late = sorted(
        exposure.factor
        for exposure in exposures
        if exposure.estimated_asof > period_start
    )
    if late:
        raise InvariantViolationError(
            f"these exposures were estimated after the period they explain "
            f"began: {late}. An exposure fitted over its own window is "
            f"in-sample, the residual absorbs the fit and looks like skill, and "
            f"a drawdown then reads as 'factor' rather than 'alpha decay' on the "
            f"strength of a look-ahead. architecture.md 5.2: asof is the "
            f"decision instant, and a diagnostic that changes a decision is a "
            f"decision."
        )
    contributions = tuple(
        (exposure.factor, exposure.contribution) for exposure in exposures
    )
    explained = sum((value for _, value in contributions), Decimal(0))
    return FactorAttribution(
        contributions=contributions,
        specific=realised - explained,
        realised=realised,
        period_start=period_start,
        period_end=period_end,
        factors_note=factors_note,
    )
