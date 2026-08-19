"""The go/no-go gates. All three, or no advance.

`roadmap.md` M8.3's acceptance criterion: *"no strategy/model advances without
t > 3.0 AND acceptable DSR AND acceptable PBO, all net-of-cost, always reporting
the distribution and trial count."* `architecture.md` §8.4 names the same three.

**There is no override.** No ``force``, no ``waive``, no partial-pass state, no
setter on :attr:`GoNoGo.advances` — it is a property computed from the three
outcomes. `skill.md` §14: *"The system's rules are law. Discretionary overrides
are forbidden except via the pre-defined kill switch."* An override on a
promotion gate is not a kill switch; it is the opposite one.

`governance.md` §9 makes promotion to live capital **non-delegable**, so this
module deliberately stops at a verdict. It writes nothing, promotes nothing, and
moves no registry alias. P11 and P12 own what happens next, in front of a human.

The hurdle is cited, not configured
------------------------------------

:data:`T_STATISTIC_HURDLE` is ``3.0`` and there is **no configuration path to
it.** Harvey, Liu & Zhu (2016), *Review of Financial Studies* 29(1): 5-68: *"a
newly discovered factor needs to clear a much higher hurdle, with a t-ratio
greater than 3.0."* A number taken from a paper is not a knob; making it one
would mean the first uncomfortable candidate could lower it, and `skill.md` §14
forbids renegotiating a criterion after seeing the result it fails.

The comparison is strict — ``>``, not ``>=`` — because the citation says
*greater than*.

The other two thresholds are the Founder's
-------------------------------------------

`governance.md` §9 makes promotion non-delegable, and an invented acceptance
level for DSR or PBO is a promotion decision wearing a constant's clothing. So
:class:`AcceptanceThresholds` has **no defaults**, and each threshold carries a
required written ``basis``: a value arrives with its justification attached or it
does not construct.

**No value is set anywhere in this repository.** There is no entry in
``config/`` and no constant here, because nothing in the platform calls these
gates yet — the first caller is P11's promotion path. Recording a placeholder now
would put a number in the tree that a later reader could mistake for a decision.
The two levels awaiting the Founder are named in ``docs/statistical_gates.md``.

The replication debate is live
-------------------------------

`skill.md` Register entry 1: Hou, Xue & Zhang find most published factors fail to
replicate and t ≥ 3 raises the insignificance rate to 85%; Jensen, Kelly &
Pedersen find the majority replicate under a hierarchical Bayesian treatment.
**The question is open.** This module takes the conservative side as a *stance* —
demand t ≥ 3, deflate by the search, and measure the selection procedure — not as
a settled finding.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.optimization.metrics import DeflatedSharpe, TStatistic
from qrp.optimization.pbo import BacktestOverfitting
from qrp.optimization.trials import TrialUniverse

#: Harvey, Liu & Zhu (2016), *Review of Financial Studies* 29(1): 5-68. **Not
#: configurable.** There is no override, no environment variable and no config
#: key that reaches this value.
T_STATISTIC_HURDLE: Final = Decimal("3.0")

#: The gate names, in the order a report should read them.
T_STATISTIC_GATE: Final = "t-statistic"
DEFLATED_SHARPE_GATE: Final = "deflated-sharpe"
BACKTEST_OVERFITTING_GATE: Final = "backtest-overfitting"


@dataclass(frozen=True, slots=True)
class AcceptanceThresholds:
    """The two levels `governance.md` §9 reserves to the Founder.

    Every field is required. There is no default, no ``from_defaults`` and no
    partial constructor, so a caller cannot acquire a threshold without deciding
    one — and each decision arrives with the reasoning that produced it.

    Attributes:
        deflated_sharpe_minimum: The smallest acceptable DSR, a **probability**
            in ``(0, 1)``. Not a Sharpe ratio: comparing it to one is a category
            error that would pass almost everything.
        deflated_sharpe_basis: Why that level. Required and non-blank.
        backtest_overfitting_maximum: The largest acceptable PBO, in ``[0, 1)``.
        backtest_overfitting_basis: Why that level. Required and non-blank.

    Raises:
        InvariantViolationError: If a level is outside its interval or a basis is
            blank.
    """

    deflated_sharpe_minimum: Decimal
    deflated_sharpe_basis: str
    backtest_overfitting_maximum: Decimal
    backtest_overfitting_basis: str

    def __post_init__(self) -> None:
        """Refuse an out-of-range level or an unjustified one.

        Raises:
            InvariantViolationError: If a level is outside its interval, or a
                basis is blank.
        """
        if not (Decimal(0) < self.deflated_sharpe_minimum < Decimal(1)):
            raise InvariantViolationError(
                f"the Deflated Sharpe acceptance level is a PROBABILITY and must "
                f"lie strictly inside (0, 1); got "
                f"{self.deflated_sharpe_minimum}. A value above one suggests it "
                f"was mistaken for a Sharpe ratio, in which case every candidate "
                f"would fail; a value at or below zero passes every candidate."
            )
        if not (Decimal(0) <= self.backtest_overfitting_maximum < Decimal(1)):
            raise InvariantViolationError(
                f"the PBO acceptance level must lie in [0, 1); got "
                f"{self.backtest_overfitting_maximum}. At one the gate accepts a "
                f"selection procedure that picks a below-median configuration "
                f"every single time, which is not an acceptance level."
            )
        for name, basis in (
            ("deflated_sharpe_basis", self.deflated_sharpe_basis),
            ("backtest_overfitting_basis", self.backtest_overfitting_basis),
        ):
            if not basis.strip():
                raise InvariantViolationError(
                    f"{name} is blank. GOVERNANCE.md 9 makes promotion "
                    f"non-delegable, so an acceptance threshold is the Founder's "
                    f"decision and must arrive with the reasoning that produced "
                    f"it. A number with no recorded basis is indistinguishable "
                    f"from one somebody guessed."
                )


@dataclass(frozen=True, slots=True)
class GateOutcome:
    """One gate's result, with the number and the level it was compared to.

    A gate that reports only pass or fail gets argued with. This carries what was
    observed, what it was measured against, and the source of the level.

    Attributes:
        name: Which gate.
        passed: Whether it cleared.
        observed: The measured value.
        threshold: The level it was compared to.
        basis: Where the level comes from.
    """

    name: str
    passed: bool
    observed: Decimal
    threshold: Decimal
    basis: str


@dataclass(frozen=True, slots=True)
class GoNoGo:
    """The verdict, which requires **all three gates or no advance**.

    :attr:`advances` is a property over the three outcomes. There is no field to
    set, no ``force``, no ``waive`` and no fourth state between pass and fail:
    the type cannot represent a partial pass, so no caller can construct one.

    Attributes:
        t_statistic: The t > 3.0 outcome.
        deflated_sharpe: The DSR outcome.
        backtest_overfitting: The PBO outcome.
        universe: Every trial the study ran, carried so the verdict is never read
            without the search that produced it.
    """

    t_statistic: GateOutcome
    deflated_sharpe: GateOutcome
    backtest_overfitting: GateOutcome
    universe: TrialUniverse

    @property
    def outcomes(self) -> tuple[GateOutcome, ...]:
        """Return the three outcomes in report order.

        Returns:
            The panel.
        """
        return (self.t_statistic, self.deflated_sharpe, self.backtest_overfitting)

    @property
    def advances(self) -> bool:
        """Return whether the candidate may advance.

        Returns:
            ``True`` only if every gate passed.
        """
        return all(outcome.passed for outcome in self.outcomes)

    @property
    def refusals(self) -> tuple[GateOutcome, ...]:
        """Return the gates that refused, so a report can name them.

        Returns:
            The failing outcomes, in report order. Empty when the candidate
            advances.
        """
        return tuple(outcome for outcome in self.outcomes if not outcome.passed)


def evaluate_gates(
    t: TStatistic,
    deflated: DeflatedSharpe,
    overfitting: BacktestOverfitting,
    thresholds: AcceptanceThresholds,
) -> GoNoGo:
    """Combine the three statistics into one verdict.

    Takes the **metrics**, not the raw diagnostic: every argument already carries
    its trial universe, so there is no signature here through which an undeflated
    Sharpe could reach a decision.

    Args:
        t: The t-statistic.
        deflated: The Deflated Sharpe.
        overfitting: The PBO.
        thresholds: The Founder's two acceptance levels.

    Returns:
        The verdict.

    Raises:
        InvariantViolationError: If the three statistics do not describe the same
            study. Deflating by one search and measuring overfitting on another
            produces a verdict whose parts contradict each other silently.
    """
    digests = {
        statistic.universe.trials[-1].digest for statistic in (t, deflated, overfitting)
    }
    if len(digests) != 1:
        raise InvariantViolationError(
            f"the three statistics carry {len(digests)} different trial "
            f"universes: t-statistic over {t.universe.count} trials, deflated "
            f"Sharpe over {deflated.universe.count}, PBO over "
            f"{overfitting.universe.count}. A verdict assembled from different "
            f"searches deflates by one trial count and reports another, which is "
            f"the inflation contributing.md 9 item 6 describes, arriving through "
            f"the back door."
        )
    return GoNoGo(
        t_statistic=GateOutcome(
            name=T_STATISTIC_GATE,
            passed=t.value > T_STATISTIC_HURDLE,
            observed=t.value,
            threshold=T_STATISTIC_HURDLE,
            basis=(
                "Harvey, Liu & Zhu (2016), Review of Financial Studies 29(1): "
                "5-68 -- a newly discovered factor needs a t-ratio greater "
                "than 3.0. Not configurable."
            ),
        ),
        deflated_sharpe=GateOutcome(
            name=DEFLATED_SHARPE_GATE,
            passed=deflated.value >= thresholds.deflated_sharpe_minimum,
            observed=deflated.value,
            threshold=thresholds.deflated_sharpe_minimum,
            basis=thresholds.deflated_sharpe_basis,
        ),
        backtest_overfitting=GateOutcome(
            name=BACKTEST_OVERFITTING_GATE,
            passed=overfitting.value <= thresholds.backtest_overfitting_maximum,
            observed=overfitting.value,
            threshold=thresholds.backtest_overfitting_maximum,
            basis=thresholds.backtest_overfitting_basis,
        ),
        universe=t.universe,
    )
