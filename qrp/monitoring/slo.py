"""`architecture.md` §11.1's SLO table, as code rather than as a table.

§11.1 has been written since P0 and nothing implemented it. `skill.md` §14 makes
post-deployment monitoring an **operator discipline** rather than a dashboard,
and §11.3 already has the kill switch consuming breaches — P7.1b built that FSM
and nothing feeds it.

A monitor is a pure function, and that is the whole design
------------------------------------------------------------

Every monitor here is a **threshold rule over an observation the caller
supplies**: no clock is read, no socket is opened, no process is inspected. That
is not a limitation dressed as a principle — it is what makes a monitor testable,
deterministic and free of the dependency `skill.md` §17's reproducibility rule
would otherwise have to accommodate.

It also makes the honest answer to *"which SLOs are measurable here?"* precise.
**Every rule in §11.1 is implemented.** What differs per row is whether anything
in this repository **produces the observation** it consumes, and that is recorded
per row in :data:`SERVICE_LEVELS` rather than left for a reader to infer from
what is missing. See :func:`unproduced_signals`.

Two rows are worth calling out because their absence is a finding rather than a
gap:

* **Order ack latency has no producer, and P9.1 is why.**
  :class:`~qrp.execution.journal.JournalEntry` deliberately carries no timestamp:
  its digest must be reproducible and a clock is not. So the journal records
  *that* an order was submitted and acknowledged and cannot say *when*. Measuring
  ack latency needs a separate timing channel, and inventing one inside the
  journal would break the property that makes recovery verifiable.
* **System CPU and RAM have no producer without a new dependency.** Reading them
  portably means ``psutil``, and this milestone may not add one. The rules are
  implemented and the collection is named as blocked.

Breaches are records, not log lines
-------------------------------------

`architecture.md` §11.3 routes a risk breach to an *auto kill-switch transition*,
and :class:`~qrp.risk.kill_switch.BreakerPolicy` keys off **control names** —
``soft_controls``, ``hard_controls`` and ``emergency_controls`` are all
``frozenset[str]``. So :class:`BreachRecord` carries a ``control`` field with
exactly that meaning, shaped like :class:`~qrp.risk.limits.LimitBreach`'s, and a
policy can key off it without a translation step.

**The transition is deliberately not wired here.** Advancing the kill switch is a
runtime concern and P10's; what this module owes P10 is a record with the right
shape, and what it must not do is make a live-capital state change from a
monitoring package.

No LLM, anywhere
----------------

`skill.md` Axiom 6 and `tech_stack.md` §3.9. A monitor decides whether a number
crossed a line. There is nothing here to interpret and nothing here that could
interpret.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError


class Severity(StrEnum):
    """How bad a reading is, in §11.1's own three levels."""

    #: Within the SLO. Nothing to do.
    HEALTHY = "HEALTHY"

    #: §11.1's *Warn* column. `architecture.md` §11.3: the on-call channel.
    WARN = "WARN"

    #: §11.1's *Page* column. §11.3: the on-call engineer, and for a risk breach
    #: a kill-switch transition and an immutable record.
    PAGE = "PAGE"


class Direction(StrEnum):
    """Which way a signal has to move to be worse.

    Explicit rather than inferred from the numbers, because both directions
    occur in §11.1 — freshness and drift are worse when high, connectivity
    uptime is worse when low — and a rule that guessed from the ordering of two
    thresholds would invert silently the first time they were equal.
    """

    #: Higher readings are worse: latency, drift, drawdown.
    ABOVE_IS_WORSE = "ABOVE_IS_WORSE"

    #: Lower readings are worse: uptime, availability.
    BELOW_IS_WORSE = "BELOW_IS_WORSE"


class Producer(StrEnum):
    """Whether anything in this repository produces a signal's observations."""

    #: Something here emits it today.
    AVAILABLE = "AVAILABLE"

    #: Nothing here emits it, and the reason is recorded on the SLO.
    BLOCKED = "BLOCKED"


@dataclass(frozen=True, slots=True)
class Threshold:
    """The two levels a signal is compared against, with no defaults.

    `governance.md` §9 makes production safety non-delegable and `skill.md` §14
    fixes thresholds before deployment, when the operator is calm. A monitoring
    threshold that arrived without anyone choosing it decides when somebody is
    woken up.

    Attributes:
        warn: The level at which §11.1's *Warn* column applies.
        page: The level at which its *Page* column applies.
        direction: Which way is worse.
        basis: Why these levels. Required and non-blank — §11.1 marks its own
            numbers *illustrative*, so a value copied from it without a stated
            reason is a placeholder wearing a decision's clothes.

    Raises:
        InvariantViolationError: If the basis is blank, or if ``page`` is not at
            least as severe as ``warn``.
    """

    warn: Decimal
    page: Decimal
    direction: Direction
    basis: str

    def __post_init__(self) -> None:
        """Validate the levels.

        Raises:
            InvariantViolationError: If the basis is blank or the levels are
                ordered the wrong way for the direction.
        """
        if not self.basis.strip():
            raise InvariantViolationError(
                "a monitoring threshold needs a written basis. architecture.md "
                "11.1 marks its own numbers 'illustrative', so a level copied "
                "from it with no stated reason is a placeholder that looks like "
                "a decision -- and this one decides when somebody is woken up."
            )
        if self.direction is Direction.ABOVE_IS_WORSE and self.page < self.warn:
            raise InvariantViolationError(
                f"page ({self.page}) is below warn ({self.warn}) on a signal "
                f"where higher is worse, so every page-level reading would warn "
                f"first and no reading could ever page."
            )
        if self.direction is Direction.BELOW_IS_WORSE and self.page > self.warn:
            raise InvariantViolationError(
                f"page ({self.page}) is above warn ({self.warn}) on a signal "
                f"where lower is worse, so no reading could ever page."
            )

    def severity(self, value: Decimal) -> Severity:
        """Return the severity of one reading.

        Args:
            value: The observed value.

        Returns:
            ``PAGE``, ``WARN`` or ``HEALTHY``. The page level is checked first,
            so a reading past both is a page rather than a warn.
        """
        if self.direction is Direction.ABOVE_IS_WORSE:
            if value >= self.page:
                return Severity.PAGE
            return Severity.WARN if value >= self.warn else Severity.HEALTHY
        if value <= self.page:
            return Severity.PAGE
        return Severity.WARN if value <= self.warn else Severity.HEALTHY


@dataclass(frozen=True, slots=True)
class ServiceLevelObjective:
    """One row of `architecture.md` §11.1, with its producer recorded.

    Four of these fields are §11.1's four cells **verbatim** — :attr:`row`,
    :attr:`objective`, :attr:`warn_cell` and :attr:`page_cell`. They are carried
    as text rather than paraphrased so that
    ``tests/monitoring/test_slo.py::test_the_slo_table_matches_the_document``
    can parse the section and compare, in both directions, without transcribing
    anything a second time. A number edited in §11.1 and not here fails that
    test; a row added or removed there fails it too.

    Attributes:
        signal: The stable identifier. **This is the key
            :class:`~qrp.risk.kill_switch.BreakerPolicy` matches on**, so it is a
            slug rather than a display label.
        row: §11.1's *Signal* column, verbatim.
        unit: What the value is measured in, so a reading cannot be compared
            against a threshold in different units without somebody noticing.
            Not in §11.1 — several of its cells state a unit inside the number
            ("p99 <250ms") and nothing states one for the value being read.
        objective: §11.1's *SLO* column, verbatim. Kept as prose because §11.1
            states several of them as prose ("~0", "within budget") and turning
            those into numbers here would be inventing them.
        warn_cell: §11.1's *Warn* column, verbatim.
        page_cell: §11.1's *Page* column, verbatim.
        threshold: The Warn and Page levels as comparable numbers. Where §11.1's
            cell is prose ("1 drop", "sustained gaps") the number is this
            module's reading of it, and the threshold's ``basis`` says so.
        producer: Whether anything in this repository emits this observation.
        producer_note: Where the observation comes from, or why nothing produces
            it. Required and non-blank.

    Raises:
        InvariantViolationError: If any text field is blank.
    """

    signal: str
    row: str
    unit: str
    objective: str
    warn_cell: str
    page_cell: str
    threshold: Threshold
    producer: Producer
    producer_note: str

    def __post_init__(self) -> None:
        """Refuse an unnamed or unexplained objective.

        Raises:
            InvariantViolationError: If a text field is blank.
        """
        for name, value in (
            ("signal", self.signal),
            ("row", self.row),
            ("unit", self.unit),
            ("objective", self.objective),
            ("warn_cell", self.warn_cell),
            ("page_cell", self.page_cell),
            ("producer_note", self.producer_note),
        ):
            if not value.strip():
                raise InvariantViolationError(
                    f"a service-level objective needs a {name}. An SLO whose "
                    f"producer is unrecorded reads as measured when it may not "
                    f"be, which is the difference between monitoring and the "
                    f"appearance of it."
                )


@dataclass(frozen=True, slots=True)
class Observation:
    """One reading of one signal.

    Attributes:
        signal: Which §11.1 row this reads.
        value: The reading.
        observed_at: When it was taken. Supplied, never read from a clock — this
            package reads no clock, so an observation carries its own instant and
            a replay produces the identical assessment.
        source: What produced it. Required and non-blank: a reading nobody can
            attribute cannot be reproduced or disbelieved.

    Raises:
        InvariantViolationError: If the signal or source is blank, or the
            timestamp is not UTC.
    """

    signal: str
    value: Decimal
    observed_at: Timestamp
    source: str

    def __post_init__(self) -> None:
        """Validate the reading.

        Raises:
            InvariantViolationError: If unnamed, unsourced or not UTC.
        """
        if not self.signal.strip():
            raise InvariantViolationError("an observation must name its signal.")
        if not self.source.strip():
            raise InvariantViolationError(
                f"the observation of {self.signal!r} has no recorded source. A "
                f"reading nobody can attribute cannot be reproduced, and cannot "
                f"be disbelieved either."
            )
        require_utc(self.observed_at, "observed_at")


@dataclass(frozen=True, slots=True)
class BreachRecord:
    """A structured breach, shaped for what consumes it.

    `architecture.md` §11.3 routes a risk breach to a kill-switch transition, and
    :class:`~qrp.risk.kill_switch.BreakerPolicy` classifies **control names** —
    ``soft_controls``, ``hard_controls`` and ``emergency_controls`` are all
    ``frozenset[str]``. :attr:`control` is a name of exactly that kind, with the
    same meaning :class:`~qrp.risk.limits.LimitBreach` gives it, so
    ``frozenset(r.control for r in records) & policy.hard_controls`` is the whole
    of the join.

    **Nothing here advances the kill switch, and the remaining step is not a
    detail.** ``KillSwitch.observe`` takes a
    :class:`~qrp.risk.kill_switch.RiskRuling`, not a breach record, so wiring
    this to a transition means deciding whether a monitoring breach *is* a risk
    ruling — whether a stale market-data feed should degrade the same machine a
    Risk Engine veto degrades. That is a live-capital decision, `governance.md`
    §9 makes it non-delegable, and this module records the breach and stops.

    Attributes:
        control: The signal name, matching the §11.1 row and usable as a
            ``BreakerPolicy`` key.
        severity: ``WARN`` or ``PAGE``. A healthy reading produces no record.
        observed: What was read.
        threshold: The level that was crossed.
        direction: Which way is worse, so the comparison is reconstructable.
        observed_at: When the reading was taken.
        source: What produced the reading.
        basis: Why the threshold is where it is.
        detail: A human-readable statement, as ``LimitBreach.detail`` carries.

    Raises:
        InvariantViolationError: If the severity is ``HEALTHY``. A healthy
            reading is not a breach, and a record claiming otherwise would page
            somebody about a number inside its own objective.
    """

    control: str
    severity: Severity
    observed: Decimal
    threshold: Decimal
    direction: Direction
    observed_at: Timestamp
    source: str
    basis: str
    detail: str

    def __post_init__(self) -> None:
        """Refuse a breach that is not one.

        Raises:
            InvariantViolationError: If the severity is ``HEALTHY``.
        """
        if self.severity is Severity.HEALTHY:
            raise InvariantViolationError(
                f"a breach record for {self.control!r} carries severity HEALTHY. "
                f"A reading inside its objective is not a breach, and a record "
                f"saying it is would page somebody about a number that is fine."
            )


@dataclass(frozen=True, slots=True)
class Assessment:
    """One signal, one reading, one verdict.

    Attributes:
        objective: The §11.1 row.
        observation: The reading.
        severity: The verdict.
    """

    objective: ServiceLevelObjective
    observation: Observation
    severity: Severity

    @property
    def is_healthy(self) -> bool:
        """Return whether the reading is inside its objective.

        Returns:
            ``True`` when nothing is wrong.
        """
        return self.severity is Severity.HEALTHY

    @property
    def breach(self) -> BreachRecord | None:
        """Return the breach record, or ``None`` when healthy.

        Returns:
            A structured record a kill-switch policy can key off, or ``None``.
        """
        if self.is_healthy:
            return None
        crossed = (
            self.objective.threshold.page
            if self.severity is Severity.PAGE
            else self.objective.threshold.warn
        )
        worse = (
            "at or above"
            if self.objective.threshold.direction is Direction.ABOVE_IS_WORSE
            else "at or below"
        )
        return BreachRecord(
            control=self.objective.signal,
            severity=self.severity,
            observed=self.observation.value,
            threshold=crossed,
            direction=self.objective.threshold.direction,
            observed_at=self.observation.observed_at,
            source=self.observation.source,
            basis=self.objective.threshold.basis,
            detail=(
                f"{self.objective.signal} read {self.observation.value} "
                f"{self.objective.unit}, {worse} the {self.severity.value} level "
                f"{crossed} {self.objective.unit}. Objective: "
                f"{self.objective.objective}."
            ),
        )


def assess(objective: ServiceLevelObjective, observation: Observation) -> Assessment:
    """Compare one reading against one objective.

    Args:
        objective: The §11.1 row.
        observation: The reading.

    Returns:
        The assessment, whose :attr:`Assessment.breach` is ``None`` when healthy.

    Raises:
        InvariantViolationError: If the observation reads a different signal. A
            latency reading compared against a drift threshold produces a number
            with a severity attached and no meaning at all.
    """
    if observation.signal != objective.signal:
        raise InvariantViolationError(
            f"an observation of {observation.signal!r} was compared against the "
            f"objective for {objective.signal!r}. Two signals with different "
            f"units and different directions cannot share a threshold, and the "
            f"result would be a severity with no meaning behind it."
        )
    return Assessment(
        objective=objective,
        observation=observation,
        severity=objective.threshold.severity(observation.value),
    )


def assess_all(
    objectives: Mapping[str, ServiceLevelObjective],
    observations: tuple[Observation, ...],
) -> tuple[Assessment, ...]:
    """Assess a batch of readings, in signal order.

    Args:
        objectives: The objectives, by signal name.
        observations: The readings.

    Returns:
        One assessment per reading, sorted by signal so two passes over the same
        state read identically — P8.1d's ordering rule.

    Raises:
        InvariantViolationError: If a reading has no objective, or if the batch
            is empty. A pass over no readings finds no breaches, which is
            indistinguishable from a healthy system.
    """
    if not observations:
        raise InvariantViolationError(
            "a monitoring pass over zero observations finds zero breaches, which "
            "is exactly what a healthy system looks like. A pass with nothing to "
            "read should say so rather than report health."
        )
    unknown = sorted({item.signal for item in observations} - set(objectives))
    if unknown:
        raise InvariantViolationError(
            f"these readings have no objective to be compared against: "
            f"{unknown}. A signal nobody set a threshold for cannot breach, so "
            f"it would be silently healthy forever."
        )
    return tuple(
        assess(objectives[item.signal], item)
        for item in sorted(observations, key=lambda item: item.signal)
    )


def breaches(assessments: tuple[Assessment, ...]) -> tuple[BreachRecord, ...]:
    """Return the breach records from a batch of assessments.

    Args:
        assessments: What one pass found.

    Returns:
        The breaches, in the order assessed. Empty when everything is healthy.
    """
    return tuple(
        assessment.breach for assessment in assessments if assessment.breach is not None
    )


def unproduced_signals(
    objectives: Mapping[str, ServiceLevelObjective],
) -> tuple[tuple[str, str], ...]:
    """Return the signals nothing in this repository produces, with the reason.

    **Named rather than omitted.** A monitoring package that silently implements
    a subset reads as covering §11.1 when it covers part of it, and the part it
    covers is the part that happened to be easy.

    Args:
        objectives: The objectives to inspect.

    Returns:
        ``(signal, reason)`` for each blocked row, sorted by signal.
    """
    return tuple(
        (objective.signal, objective.producer_note)
        for objective in sorted(objectives.values(), key=lambda item: item.signal)
        if objective.producer is Producer.BLOCKED
    )


#: The §11.1 signal names, as constants, so a caller cannot key off a typo. Each
#: is also the ``BreakerPolicy`` control name for that signal.
MARKET_DATA_FRESHNESS: Final = "market-data-freshness"
ORDER_ACK_LATENCY: Final = "order-ack-latency"
BROKER_CONNECTIVITY: Final = "broker-connectivity"
SYSTEM_CPU: Final = "system-cpu"
SYSTEM_RAM: Final = "system-ram"
DATA_QUALITY_GAP_RATE: Final = "data-quality-gap-rate"
MODEL_DRIFT_PSI: Final = "model-drift-psi"
INTRADAY_DRAWDOWN: Final = "intraday-drawdown"

#: Every row of `architecture.md` §11.1, in order, keyed by signal name.
#:
#: **The Warn and Page levels are §11.1's own**, transcribed with its numbers and
#: its units, and each carries a basis saying exactly that. §11.1 calls them
#: *illustrative*, so they are the document's illustration rather than the
#: Founder's decision — ``docs/monitoring.md`` records which ones a real
#: deployment must replace, and :class:`Threshold` refuses a blank basis so a
#: replacement cannot arrive unexplained.
SERVICE_LEVELS: Final[Mapping[str, ServiceLevelObjective]] = {
    MARKET_DATA_FRESHNESS: ServiceLevelObjective(
        signal=MARKET_DATA_FRESHNESS,
        row="Market-data freshness",
        unit="seconds",
        objective="<2s",
        warn_cell=">5s",
        page_cell=">15s",
        threshold=Threshold(
            warn=Decimal(5),
            page=Decimal(15),
            direction=Direction.ABOVE_IS_WORSE,
            basis=(
                "architecture.md 11.1's own Warn (>5s) and Page (>15s), "
                "transcribed. The section marks its numbers illustrative; a "
                "deployment against a real feed must set them from that feed's "
                "measured behaviour."
            ),
        ),
        producer=Producer.BLOCKED,
        producer_note=(
            "no live market-data feed exists: ADR-0030 sets a zero budget for "
            "paid data. qrp.data.realtime.gaps.GapDetector would emit this "
            "against a running subscription, and nothing subscribes."
        ),
    ),
    ORDER_ACK_LATENCY: ServiceLevelObjective(
        signal=ORDER_ACK_LATENCY,
        row="Order ack latency",
        unit="milliseconds",
        objective="p99 <250ms",
        warn_cell=">500ms",
        page_cell=">2s",
        threshold=Threshold(
            warn=Decimal(500),
            page=Decimal(2000),
            direction=Direction.ABOVE_IS_WORSE,
            basis=(
                "architecture.md 11.1's own Warn (>500ms) and Page (>2s), "
                "transcribed, and illustrative there."
            ),
        ),
        producer=Producer.BLOCKED,
        producer_note=(
            "P9.1's journal deliberately carries NO timestamp -- its digest must "
            "be reproducible and a clock is not -- so it records that an order "
            "was submitted and acknowledged and cannot say when. Measuring this "
            "needs a separate timing channel; putting a clock in the journal "
            "would break the property that makes recovery verifiable."
        ),
    ),
    BROKER_CONNECTIVITY: ServiceLevelObjective(
        signal=BROKER_CONNECTIVITY,
        row="Broker connectivity",
        unit="fraction of the window connected",
        objective="99.9%",
        warn_cell="1 drop",
        page_cell="repeated drops",
        threshold=Threshold(
            warn=Decimal("0.999"),
            page=Decimal("0.99"),
            direction=Direction.BELOW_IS_WORSE,
            basis=(
                "architecture.md 11.1 states Warn as '1 drop' and Page as "
                "'repeated drops', which are counts rather than a rate. Expressed "
                "here as connected fraction so one rule shape covers every row: "
                "the SLO figure 99.9% is the warn level, and 99% stands for "
                "'repeated'. That translation is this module's, not the "
                "document's, and a deployment should set both from its broker's "
                "measured behaviour."
            ),
        ),
        producer=Producer.BLOCKED,
        producer_note=(
            "no broker adapter exists. ADR-0030 defers M9.2's IBKR, Alpaca and "
            "CCXT adapters indefinitely -- they need funded accounts."
        ),
    ),
    SYSTEM_CPU: ServiceLevelObjective(
        signal=SYSTEM_CPU,
        row="System CPU",
        unit="fraction utilised",
        objective="<70%",
        warn_cell=">85%",
        page_cell=">95%",
        threshold=Threshold(
            warn=Decimal("0.85"),
            page=Decimal("0.95"),
            direction=Direction.ABOVE_IS_WORSE,
            basis="architecture.md 11.1's own Warn (>85%) and Page (>95%).",
        ),
        producer=Producer.BLOCKED,
        producer_note=(
            "reading host utilisation portably needs psutil, and this milestone "
            "may not add a dependency. The rule is implemented; the collection "
            "is a one-line adapter behind a tech_stack.md decision."
        ),
    ),
    SYSTEM_RAM: ServiceLevelObjective(
        signal=SYSTEM_RAM,
        row="RAM",
        unit="fraction utilised",
        objective="<75%",
        warn_cell=">85%",
        page_cell=">95%",
        threshold=Threshold(
            warn=Decimal("0.85"),
            page=Decimal("0.95"),
            direction=Direction.ABOVE_IS_WORSE,
            basis="architecture.md 11.1's own Warn (>85%) and Page (>95%).",
        ),
        producer=Producer.BLOCKED,
        producer_note=(
            "same as system-cpu: portable memory utilisation needs psutil, and "
            "no dependency may be added here."
        ),
    ),
    DATA_QUALITY_GAP_RATE: ServiceLevelObjective(
        signal=DATA_QUALITY_GAP_RATE,
        row="Data-quality gap rate",
        unit="gaps per window",
        objective="~0",
        warn_cell="any gap",
        page_cell="sustained gaps",
        threshold=Threshold(
            warn=Decimal(1),
            page=Decimal(3),
            direction=Direction.ABOVE_IS_WORSE,
            basis=(
                "architecture.md 11.1 states Warn as 'any gap' -- one -- and "
                "Page as 'sustained gaps'. Three stands for sustained; that "
                "number is this module's translation of the word and not the "
                "document's, and a deployment should set it from its feed."
            ),
        ),
        producer=Producer.AVAILABLE,
        producer_note=(
            "qrp.data.realtime.gaps.GapDetector emits gap detections today, over "
            "any sequenced stream. It needs no venue: a replayed stream produces "
            "the same detections as a live one."
        ),
    ),
    MODEL_DRIFT_PSI: ServiceLevelObjective(
        signal=MODEL_DRIFT_PSI,
        row="Model drift (PSI)",
        unit="population stability index",
        objective="<0.1",
        warn_cell="0.1\u20130.25",  # an EN DASH, as 11.1 writes it
        page_cell=">0.25",
        threshold=Threshold(
            warn=Decimal("0.1"),
            page=Decimal("0.25"),
            direction=Direction.ABOVE_IS_WORSE,
            basis=(
                "architecture.md 11.1's own bands: Warn 0.1-0.25, Page >0.25. "
                "These are the conventional credit-scoring bands and the section "
                "names them; qrp.monitoring.drift records what they do and do "
                "not mean."
            ),
        ),
        producer=Producer.AVAILABLE,
        producer_note=(
            "qrp.monitoring.drift computes it from two supplied distributions. "
            "Needs no venue and no subscription -- a reference sample and a "
            "current one are enough."
        ),
    ),
    INTRADAY_DRAWDOWN: ServiceLevelObjective(
        signal=INTRADAY_DRAWDOWN,
        row="Intraday drawdown",
        unit="fraction of the drawdown limit consumed",
        objective="within budget",
        warn_cell="50% of limit",
        page_cell="at limit",
        threshold=Threshold(
            warn=Decimal("0.5"),
            page=Decimal(1),
            direction=Direction.ABOVE_IS_WORSE,
            basis=(
                "architecture.md 11.1's own Warn ('50% of limit') and Page ('at "
                "limit'), expressed as the fraction of the limit consumed so the "
                "rule needs no knowledge of what the limit is. The limit itself "
                "is qrp.risk.limits.DrawdownLimit's and stays the Founder's."
            ),
        ),
        producer=Producer.AVAILABLE,
        producer_note=(
            "qrp.risk.limits.BookState carries equity and peak_equity, and "
            "DrawdownLimit carries the bound -- so the consumed fraction is a "
            "division over things the risk package already holds."
        ),
    ),
}
