"""Assessing a strategy against the criteria it promised — `skill.md` §14.

The gap this closes
-------------------

M5.1 built :class:`~qrp.strategies.lifecycle.RetirementCriteria`: frozen,
tighten-only, with no ``relax`` and no setter, because *the moment a human wants
to move a retirement threshold is precisely the moment it is about to trigger*.

**Nothing has ever evaluated against them.** The criteria existed, the discipline
was documented, and no code compared a strategy's realised behaviour to what it
promised. This module does that, and does **only** that.

Propose, never dispose
----------------------

`skill.md` Axiom 6 and `governance.md` §9.2: adaptive components **may propose
but never dispose**. `architecture.md` §18.1 gives the Learning plane the right
to write learning records and the explicit prohibition on writing a model or
registry alias, placing an order, or touching live capital.

So there is no path in this package that retires, disables, resizes, promotes or
deploys anything. The output is an :class:`Assessment` carrying its evidence and,
at most, a :class:`Proposal` **requesting that a human look**. Acting on it is a
`governance.md` §9 red line and stays with the Founder.

``tests/architecture/test_evaluation_proposes_never_disposes.py`` enforces that
by walking this package's AST, and every rule in it is run against a planted
violation.

The criteria arrive structurally, because they cannot arrive by name
----------------------------------------------------------------------

`.importlinter` contract 9 forbids ``qrp.evaluation`` from importing
``qrp.strategies``, so :class:`~qrp.strategies.lifecycle.RetirementCriteria` is
**unreachable by name from here** — and contract 8 forbids the reverse edge, so
it cannot be pushed the other way either.

:class:`RetirementCriteriaLike` is therefore a structural view of it, and
M5.1's type satisfies it without either side importing the other. **No threshold
is declared in this package**: the numbers stay where the Founder put them, and
a test that can see both planes passes a real ``RetirementCriteria`` through and
lets ``mypy --strict`` check the conformance. That is the ``as_risk_port`` idiom
M-RUNTIME.1 U1 used at the other boundary.

Knowability, and why it matters for a retirement decision
-----------------------------------------------------------

ADR-0013 Option B moved the knowability guard into ``qrp/knowability`` so that
every layer — including this plane, which contract 9 cuts off from
``qrp.data`` — could reach it. **This is the learning plane's first use of it.**

:func:`observed_at` restricts the observations to what was knowable at the
assessment instant. Assessing a strategy as of 1 June using a drawdown figure
that only became known on the 15th is hindsight, and it is the shape in which a
retirement decision gets justified by data nobody had at the time.

No LLM
------

`skill.md` Axiom 6 and `tech_stack.md` §3.9. The learning plane is where a
language model feels most natural and is most dangerous: a summariser that ranks
strategies is a promotion decision wearing prose. Asserted structurally in
``tests/architecture/test_no_llm_in_the_learning_plane.py``.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final, Protocol, runtime_checkable

import polars as pl

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.knowability import (
    AVAILABLE_TS_COLUMN,
    filter_to_knowable,
    require_knowable_at_write,
)

#: Version of the canonical rendering :func:`digest` hashes. Bumped whenever the
#: rendering changes, so a digest from an older shape cannot silently compare
#: equal to a newer one.
ASSESSMENT_VERSION: Final = 1

#: The columns an observation frame carries, besides ``available_ts``.
OBSERVATION_COLUMNS: Final = (
    "strategy_key",
    "max_drawdown",
    "sharpe",
    "days_underwater",
    "observations",
)


@runtime_checkable
class RetirementCriteriaLike(Protocol):
    """A structural view of `skill.md` §14's pre-committed retirement criteria.

    A :class:`~typing.Protocol` rather than an import, because `.importlinter`
    contract 9 forbids this package from reaching ``qrp.strategies``. M5.1's
    :class:`~qrp.strategies.lifecycle.RetirementCriteria` satisfies it as it
    stands; neither side imports the other, and ``mypy --strict`` checks the
    conformance where a test can see both.

    **No number is declared here.** The thresholds are the Founder's and live in
    the object passed in.
    """

    @property
    def max_drawdown(self) -> Decimal:
        """Return the drawdown beyond which the strategy was to be retired."""

    @property
    def min_sharpe(self) -> Decimal:
        """Return the realised Sharpe below which it was to be retired."""

    @property
    def max_days_underwater(self) -> int:
        """Return the days below the high-water mark that were to end it."""


class Direction(StrEnum):
    """Which way a realised figure has to move to breach its criterion.

    Declared rather than inferred: two of the three criteria breach upward and
    one downward, and a rule that guessed from the numbers would invert silently
    the first time a threshold and an observation were equal.
    """

    #: A higher reading breaches: drawdown, days underwater.
    ABOVE_IS_BREACH = "ABOVE_IS_BREACH"

    #: A lower reading breaches: realised Sharpe.
    BELOW_IS_BREACH = "BELOW_IS_BREACH"


@dataclass(frozen=True, slots=True)
class RealisedBehaviour:
    """What a strategy actually did — **observed, never computed here**.

    Contract 9 cuts this package off from ``qrp.optimization``, so it cannot
    compute a Sharpe and does not try. The figures are produced where they are
    owned and handed in, which is also what keeps a second implementation of any
    of them from appearing on the research side.

    Attributes:
        strategy_key: Which strategy.
        max_drawdown: Realised peak-to-trough loss, as a positive fraction.
        sharpe: Realised Sharpe over the observation window.
        days_underwater: The longest run of consecutive days below the prior
            high-water mark.
        observations: How many return observations the Sharpe rests on. Carried
            because `skill.md` §13 makes the number meaningless without its
            sample, and a Sharpe over eleven days is not evidence of anything.
        asof: The instant the behaviour is being read as of.
        available_ts: When these figures could first have been known.

    Raises:
        InvariantViolationError: If the key is blank, a figure is impossible, or
            the knowability postdates the ``asof``.
    """

    strategy_key: str
    max_drawdown: Decimal
    sharpe: Decimal
    days_underwater: int
    observations: int
    asof: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the observation.

        Raises:
            InvariantViolationError: If the observation is unusable.
        """
        require_utc(self.asof, "asof")
        require_utc(self.available_ts, "available_ts")
        if not self.strategy_key.strip():
            raise InvariantViolationError(
                "a realised observation must name its strategy. A figure nobody "
                "can attribute cannot be compared to the criteria that strategy "
                "promised."
            )
        if not Decimal(0) <= self.max_drawdown <= Decimal(1):
            raise InvariantViolationError(
                f"a realised drawdown must lie in [0, 1]; got "
                f"{self.max_drawdown}. It is a positive fraction of peak equity, "
                f"so a negative value is a sign error and above one is a loss "
                f"larger than the book."
            )
        if self.days_underwater < 0:
            raise InvariantViolationError(
                f"days underwater cannot be negative; got {self.days_underwater}."
            )
        if self.observations < 1:
            raise InvariantViolationError(
                f"a realised figure over {self.observations} observations is not "
                f"a measurement. skill.md 13 makes the sample part of the number."
            )
        if self.available_ts > self.asof:
            raise InvariantViolationError(
                f"this observation became knowable at "
                f"{self.available_ts.isoformat()}, after the assessment instant "
                f"{self.asof.isoformat()}. Assessing a strategy with figures "
                f"nobody had at the time is hindsight, and it is the shape in "
                f"which a retirement decision gets justified after the fact."
            )


@dataclass(frozen=True, slots=True)
class Comparison:
    """One criterion, the figure it was compared against, and the verdict.

    `skill.md` §13: the number never travels alone. A comparison that reported
    only ``breached`` would have to be re-derived by anyone who wanted to check
    it, and a reader under pressure re-derives nothing.

    Attributes:
        criterion: Which promise this is.
        observed: What the strategy actually did.
        threshold: What it promised. **The Founder's number, carried through.**
        direction: Which way is worse.
        breached: Whether the promise was broken.
        detail: A human-readable statement of the comparison.
    """

    criterion: str
    observed: Decimal
    threshold: Decimal
    direction: Direction
    breached: bool
    detail: str


class ProposedAction(StrEnum):
    """What this package is willing to say, and neither member acts.

    There is deliberately no ``RETIRE``, no ``DISABLE`` and no ``RESIZE``: a
    member with such a name would be one ``if`` away from a caller treating it as
    an instruction, and `governance.md` §9 makes that decision non-delegable.
    """

    #: Nothing was breached. Keep watching.
    CONTINUE_OBSERVING = "CONTINUE_OBSERVING"

    #: A pre-committed criterion was breached. **A request for a person to
    #: look**, not an instruction and not a state change.
    REQUEST_HUMAN_REVIEW = "REQUEST_HUMAN_REVIEW"


@dataclass(frozen=True, slots=True)
class Proposal:
    """A request, addressed to a human, carrying everything it rests on.

    Attributes:
        strategy_key: Which strategy.
        action: What is being asked for — never what is being done.
        rationale: Why, in words, naming every breached criterion.
        evidence: The comparisons behind it, so the rationale can be checked
            rather than believed.
        asof: The assessment instant.

    Raises:
        InvariantViolationError: If the rationale is blank, or if the action and
            the evidence disagree.
    """

    strategy_key: str
    action: ProposedAction
    rationale: str
    evidence: tuple[Comparison, ...]
    asof: Timestamp

    def __post_init__(self) -> None:
        """Refuse a proposal its own evidence does not support.

        Raises:
            InvariantViolationError: If the rationale is blank, or if the action
                contradicts the comparisons.
        """
        if not self.rationale.strip():
            raise InvariantViolationError(
                "a proposal needs a written rationale. It is addressed to a "
                "person who has to decide, and a request with no stated reason "
                "cannot be argued with -- only complied with or ignored."
            )
        breached = any(item.breached for item in self.evidence)
        wants_review = self.action is ProposedAction.REQUEST_HUMAN_REVIEW
        if breached != wants_review:
            raise InvariantViolationError(
                f"this proposal asks for {self.action.value} while its evidence "
                f"shows breached={breached}. The action and the comparisons are "
                f"one fact recorded twice, and a request that outruns its "
                f"evidence is how a strategy gets retired on a number nobody "
                f"checked."
            )


@dataclass(frozen=True, slots=True)
class Assessment:
    """One strategy, read against its own promises, at one instant.

    Attributes:
        behaviour: What was observed.
        comparisons: One per criterion, in a fixed order.

    Raises:
        InvariantViolationError: If there are no comparisons.
    """

    behaviour: RealisedBehaviour
    comparisons: tuple[Comparison, ...]

    def __post_init__(self) -> None:
        """Refuse an assessment that compared nothing.

        Raises:
            InvariantViolationError: If empty.
        """
        if not self.comparisons:
            raise InvariantViolationError(
                "an assessment with no comparisons found no breaches, which is "
                "exactly what a healthy strategy looks like. A pass with nothing "
                "to compare should say so rather than report health."
            )

    @property
    def breaches(self) -> tuple[Comparison, ...]:
        """Return the promises that were broken.

        Returns:
            The breached comparisons, in comparison order. Empty when the
            strategy is inside every criterion it promised.
        """
        return tuple(item for item in self.comparisons if item.breached)

    @property
    def any_breached(self) -> bool:
        """Return whether any pre-committed criterion was breached.

        Returns:
            ``True`` if at least one promise was broken.
        """
        return bool(self.breaches)

    def proposal(self) -> Proposal:
        """Return what this assessment is willing to ask for.

        **It asks. Nothing here acts**, and nothing downstream in this package
        can: see the module docstring and the AST gate that enforces it.

        Returns:
            A proposal carrying its evidence.
        """
        broken = self.breaches
        if broken:
            named = ", ".join(item.criterion for item in broken)
            rationale = (
                f"{self.behaviour.strategy_key} breached {len(broken)} "
                f"pre-committed criterion/criteria ({named}) over "
                f"{self.behaviour.observations} observations as of "
                f"{self.behaviour.asof.isoformat()}. skill.md 14 fixed these "
                f"before deployment, when the operator was calm. This is a "
                f"request that a person look, and nothing else: GOVERNANCE.md 9 "
                f"makes the disposition non-delegable."
            )
            action = ProposedAction.REQUEST_HUMAN_REVIEW
        else:
            rationale = (
                f"{self.behaviour.strategy_key} is inside every pre-committed "
                f"criterion over {self.behaviour.observations} observations as "
                f"of {self.behaviour.asof.isoformat()}. Inside a criterion is "
                f"not evidence the strategy works -- skill.md 18 makes live "
                f"performance evidence, never proof."
            )
            action = ProposedAction.CONTINUE_OBSERVING
        return Proposal(
            strategy_key=self.behaviour.strategy_key,
            action=action,
            rationale=rationale,
            evidence=self.comparisons,
            asof=self.behaviour.asof,
        )


def _compare(
    criterion: str,
    observed: Decimal,
    threshold: Decimal,
    direction: Direction,
    unit: str,
) -> Comparison:
    """Build one comparison.

    Args:
        criterion: Which promise.
        observed: The realised figure.
        threshold: The promised bound.
        direction: Which way breaches.
        unit: What the figures are measured in, for the detail line.

    Returns:
        The comparison.
    """
    breached = (
        observed > threshold
        if direction is Direction.ABOVE_IS_BREACH
        else observed < threshold
    )
    relation = "above" if direction is Direction.ABOVE_IS_BREACH else "below"
    verdict = "BREACHED" if breached else "within"
    return Comparison(
        criterion=criterion,
        observed=observed,
        threshold=threshold,
        direction=direction,
        breached=breached,
        detail=(
            f"{criterion}: realised {observed} {unit} against a promised "
            f"{threshold} {unit} -- {verdict} (breach is {relation} the "
            f"threshold)."
        ),
    )


def assess(
    behaviour: RealisedBehaviour, criteria: RetirementCriteriaLike
) -> Assessment:
    """Read one strategy against the criteria it promised.

    Args:
        behaviour: What the strategy actually did.
        criteria: What it promised, from `skill.md` §14's pre-committed set.
            Supplied structurally — see :class:`RetirementCriteriaLike`.

    Returns:
        The assessment, carrying one comparison per criterion.
    """
    return Assessment(
        behaviour=behaviour,
        comparisons=(
            _compare(
                "max-drawdown",
                behaviour.max_drawdown,
                criteria.max_drawdown,
                Direction.ABOVE_IS_BREACH,
                "fraction of peak equity",
            ),
            _compare(
                "min-sharpe",
                behaviour.sharpe,
                criteria.min_sharpe,
                Direction.BELOW_IS_BREACH,
                "realised Sharpe",
            ),
            _compare(
                "max-days-underwater",
                Decimal(behaviour.days_underwater),
                Decimal(criteria.max_days_underwater),
                Direction.ABOVE_IS_BREACH,
                "days",
            ),
        ),
    )


def observed_at(frame: pl.DataFrame, asof: Timestamp) -> tuple[RealisedBehaviour, ...]:
    """Read the realised behaviour that was knowable at an assessment instant.

    **The learning plane's first use of** ``qrp/knowability``. ADR-0013 Option B
    moved the guard out of ``qrp.data.validation`` precisely so this plane —
    which contract 9 cuts off from ``qrp.data`` entirely — could reach it, and
    until now nothing here did.

    Both modes are used, and both are load-bearing:

    * :func:`~qrp.knowability.require_knowable_at_write` is fail-closed. A row
      whose knowability cannot be established can never be filtered correctly
      afterwards, so it is refused rather than admitted.
    * :func:`~qrp.knowability.filter_to_knowable` drops rows that became known
      *after* the assessment instant. Assessing a strategy as of 1 June using a
      drawdown figure that surfaced on the 15th is hindsight, and it is the
      shape in which a retirement decision gets justified by data nobody had.

    Args:
        frame: The observations, carrying :data:`OBSERVATION_COLUMNS` and
            ``available_ts``.
        asof: The assessment instant. Mandatory; there is no default on this
            path, as there is none anywhere the guard is used.

    Returns:
        One observation per knowable row, sorted by strategy key so two reads
        over the same state produce the identical order.

    Raises:
        InvariantViolationError: If a column is missing, if the guard refuses
            the frame, or if nothing in it was knowable at ``asof``.
    """
    require_utc(asof, "asof")
    missing = sorted(set(OBSERVATION_COLUMNS) - set(frame.columns))
    if missing:
        raise InvariantViolationError(
            f"the observation frame is missing {missing}. A strategy cannot be "
            f"read against a criterion nothing reports."
        )
    require_knowable_at_write(frame)
    knowable = filter_to_knowable(frame, asof)
    if not knowable.height:
        raise InvariantViolationError(
            f"nothing in this frame was knowable at {asof.isoformat()}, so the "
            f"assessment would find no breaches -- which is indistinguishable "
            f"from a set of healthy strategies. A pass with nothing to read "
            f"should say so."
        )
    rows = knowable.sort("strategy_key").iter_rows(named=True)
    return tuple(
        RealisedBehaviour(
            strategy_key=str(row["strategy_key"]),
            max_drawdown=Decimal(str(row["max_drawdown"])),
            sharpe=Decimal(str(row["sharpe"])),
            days_underwater=int(row["days_underwater"]),
            observations=int(row["observations"]),
            asof=asof,
            available_ts=row[AVAILABLE_TS_COLUMN],
        )
        for row in rows
    )


def canonical(assessment: Assessment) -> str:
    """Render an assessment as a stable, reproducible string.

    Every ordering is derived from the comparison order the assessment already
    fixed, never from iteration over a set or a dict — P8.1d's rule, because
    CPython randomises ``str`` hashing per process.

    Args:
        assessment: The assessment.

    Returns:
        The canonical rendering.
    """
    behaviour = assessment.behaviour
    lines = [
        f"version={ASSESSMENT_VERSION}",
        f"strategy={behaviour.strategy_key}",
        f"asof={behaviour.asof.isoformat()}",
        f"available_ts={behaviour.available_ts.isoformat()}",
        f"observations={behaviour.observations}",
    ]
    lines.extend(
        f"comparison={item.criterion}|{item.observed}|{item.threshold}"
        f"|{item.direction.value}|{item.breached}"
        for item in assessment.comparisons
    )
    return "\n".join(lines)


def digest(assessment: Assessment) -> str:
    """Return a content digest of an assessment.

    SHA-256 over :func:`canonical`, never :func:`hash` — the builtin is salted
    per process and would make a digest a property of the run.

    Args:
        assessment: The assessment.

    Returns:
        The hexadecimal digest.
    """
    return hashlib.sha256(canonical(assessment).encode("utf-8")).hexdigest()
