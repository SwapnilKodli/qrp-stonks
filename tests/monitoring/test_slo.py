"""`architecture.md` §11.1's SLO table, and the honesty of what implements it.

The load-bearing test here is :func:`test_the_slo_table_matches_the_document`.
It **parses** §11.1 out of `architecture.md` and compares it against
:data:`~qrp.monitoring.slo.SERVICE_LEVELS` in both directions, cell for cell.
Transcribing the table into the test would have made the test agree with the
module by construction and with the document by luck — the P7.1b and P9.1 idiom,
applied to a table instead of a state machine.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.monitoring.slo import (
    BROKER_CONNECTIVITY,
    CALIBRATION,
    DATA_QUALITY_GAP_RATE,
    INTRADAY_DRAWDOWN,
    MARKET_DATA_FRESHNESS,
    MODEL_DRIFT_PSI,
    MODEL_HEALTH_SHADOW_DELTA,
    ORDER_ACK_LATENCY,
    RESEARCH_SERVICE_LEVELS,
    SERVICE_LEVELS,
    SYSTEM_CPU,
    SYSTEM_RAM,
    BreachRecord,
    Direction,
    Observation,
    Producer,
    ServiceLevelObjective,
    Severity,
    Threshold,
    assess,
    assess_all,
    breaches,
    unproduced_signals,
)
from qrp.risk.kill_switch import BreakerPolicy
from qrp.risk.limits import LimitBreach

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
ARCHITECTURE: Final = REPO_ROOT / "architecture.md"
MONITORING: Final = REPO_ROOT / "qrp" / "monitoring"

#: §11.1 ends where §11.2 begins. Bounded rather than greedy, because §11.4
#: appends a second table to the same section and a greedy match would swallow
#: the research-plane rows and report a mismatch about the wrong table.
_SECTION_11_1: Final = re.compile(
    r"^### 11\.1 .*?$(.*?)^### 11\.2 ", re.MULTILINE | re.DOTALL
)

AT: Final = datetime(2026, 8, 25, 14, 30, tzinfo=UTC)


def architecture_slo_rows() -> tuple[tuple[str, str, str, str], ...]:
    """Parse §11.1's table out of ``architecture.md``.

    Returns:
        ``(signal, slo, warn, page)`` per row, in document order.
    """
    section = _SECTION_11_1.search(ARCHITECTURE.read_text(encoding="utf-8"))
    assert section is not None, (
        "architecture.md 11.1 was not found between its own heading and 11.2's. "
        "Either the section moved or the headings were renumbered; until that is "
        "resolved this comparison would pass over an empty table."
    )
    rows: list[tuple[str, str, str, str]] = []
    for line in section.group(1).splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) != 4:
            continue
        if cells[0] in {"Signal", ""} or set(cells[0]) <= {"-", ":"}:
            continue
        rows.append((cells[0], cells[1], cells[2], cells[3]))
    assert rows, (
        "architecture.md 11.1 was found but yielded no table rows. The table's "
        "shape changed and this comparison is no longer comparing anything."
    )
    return tuple(rows)


def test_the_slo_table_matches_the_document() -> None:
    """Every §11.1 row, cell for cell, in both directions.

    A row added to §11.1 and not implemented fails here. A row implemented and
    not in §11.1 fails here. A Warn number edited in either place fails here.
    """
    documented = architecture_slo_rows()
    implemented = tuple(
        (level.row, level.objective, level.warn_cell, level.page_cell)
        for level in SERVICE_LEVELS.values()
    )

    assert set(documented) - set(implemented) == set(), (
        "these architecture.md 11.1 rows are not in SERVICE_LEVELS, or differ "
        "from it cell for cell"
    )
    assert set(implemented) - set(documented) == set(), (
        "these SERVICE_LEVELS rows are not in architecture.md 11.1, or differ "
        "from it cell for cell"
    )
    assert implemented == documented, (
        "the rows agree but their order does not. SERVICE_LEVELS is documented "
        "as being in 11.1's order and a reader compares them side by side."
    )


def test_the_document_has_the_eight_rows_this_module_was_written_against() -> None:
    """A count, so a parser that started matching one row cannot pass quietly."""
    assert len(architecture_slo_rows()) == 8
    assert len(SERVICE_LEVELS) == 8


def test_every_signal_key_is_its_own_objectives_signal() -> None:
    """The mapping key and the row's identifier cannot drift apart."""
    for key, level in SERVICE_LEVELS.items():
        assert key == level.signal


def test_the_signal_constants_cover_the_table() -> None:
    """The exported constants are the whole key set, so a typo cannot compile."""
    assert set(SERVICE_LEVELS) == {
        MARKET_DATA_FRESHNESS,
        ORDER_ACK_LATENCY,
        BROKER_CONNECTIVITY,
        SYSTEM_CPU,
        SYSTEM_RAM,
        DATA_QUALITY_GAP_RATE,
        MODEL_DRIFT_PSI,
        INTRADAY_DRAWDOWN,
    }


def test_the_unproduced_signals_are_named_with_reasons() -> None:
    """U2's stated requirement: name the rows nothing produces, and why.

    Not a count alone — the names are asserted, because a subset that silently
    changed *which* five were blocked would still satisfy a count.
    """
    blocked = unproduced_signals(SERVICE_LEVELS)

    assert [signal for signal, _ in blocked] == [
        BROKER_CONNECTIVITY,
        MARKET_DATA_FRESHNESS,
        ORDER_ACK_LATENCY,
        SYSTEM_CPU,
        SYSTEM_RAM,
    ]
    for _, reason in blocked:
        assert reason.strip()


def test_the_produced_signals_are_the_remaining_three() -> None:
    """And every one of them has a producer that needs no venue."""
    produced = sorted(
        level.signal
        for level in SERVICE_LEVELS.values()
        if level.producer is Producer.AVAILABLE
    )

    assert produced == [DATA_QUALITY_GAP_RATE, INTRADAY_DRAWDOWN, MODEL_DRIFT_PSI]


def test_the_ack_latency_reason_names_the_journal_finding() -> None:
    """The absence is a finding rather than a gap, so it says which one.

    P9.1's :class:`~qrp.execution.journal.JournalEntry` carries no timestamp
    because its digest must be reproducible. That is why this row has no
    producer, and a reason that did not say so would read as an oversight.
    """
    note = SERVICE_LEVELS[ORDER_ACK_LATENCY].producer_note

    assert "journal" in note
    assert "timestamp" in note


def test_every_threshold_carries_a_basis() -> None:
    """No level arrives unexplained, including the ones copied from §11.1."""
    for level in SERVICE_LEVELS.values():
        assert level.threshold.basis.strip()


def test_a_blank_basis_is_refused() -> None:
    """SV-2.3: the verbatim failure when a threshold arrives unexplained."""
    with pytest.raises(InvariantViolationError, match="needs a written basis"):
        Threshold(
            warn=Decimal(5),
            page=Decimal(15),
            direction=Direction.ABOVE_IS_WORSE,
            basis="   ",
        )


def test_no_threshold_field_has_a_default() -> None:
    """Every field is required; none may arrive by omission.

    Checked against the signature rather than by failing to construct one, so
    the assertion does not depend on which argument happens to raise first.
    """
    parameters = inspect.signature(Threshold).parameters

    assert set(parameters) == {"warn", "page", "direction", "basis"}
    for parameter in parameters.values():
        assert parameter.default is inspect.Parameter.empty, parameter.name


def test_no_service_level_objective_field_has_a_default() -> None:
    """Same rule, one level up."""
    for parameter in inspect.signature(ServiceLevelObjective).parameters.values():
        assert parameter.default is inspect.Parameter.empty, parameter.name


def test_every_type_in_the_package_is_frozen() -> None:
    """A verdict nobody can edit after the fact.

    Walked rather than listed, so a mutable type added later is caught without
    anybody remembering to extend this test.
    """
    from qrp import monitoring

    found = [
        value
        for value in vars(monitoring).values()
        if dataclasses.is_dataclass(value) and isinstance(value, type)
    ]

    assert len(found) >= 6, "the walk found almost nothing; it is not walking."
    for kind in found:
        assert kind.__dict__["__dataclass_params__"].frozen, kind.__name__


def test_an_unnamed_producer_note_is_refused() -> None:
    """An SLO whose producer is unrecorded reads as measured when it is not."""
    with pytest.raises(InvariantViolationError, match="needs a producer_note"):
        ServiceLevelObjective(
            signal="invented",
            row="Invented",
            unit="widgets",
            objective="< 1",
            warn_cell=">1",
            page_cell=">2",
            threshold=Threshold(
                warn=Decimal(1),
                page=Decimal(2),
                direction=Direction.ABOVE_IS_WORSE,
                basis="a test fixture.",
            ),
            producer=Producer.AVAILABLE,
            producer_note="",
        )


def test_inverted_levels_are_refused_in_both_directions() -> None:
    """A page level hidden behind its own warn level can never fire."""
    with pytest.raises(InvariantViolationError, match="no reading could ever page"):
        Threshold(
            warn=Decimal(15),
            page=Decimal(5),
            direction=Direction.ABOVE_IS_WORSE,
            basis="planted: page below warn on an above-is-worse signal.",
        )
    with pytest.raises(InvariantViolationError, match="no reading could ever page"):
        Threshold(
            warn=Decimal("0.99"),
            page=Decimal("0.999"),
            direction=Direction.BELOW_IS_WORSE,
            basis="planted: page above warn on a below-is-worse signal.",
        )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal(1), Severity.HEALTHY),
        (Decimal("4.99"), Severity.HEALTHY),
        (Decimal(5), Severity.WARN),
        (Decimal("14.99"), Severity.WARN),
        (Decimal(15), Severity.PAGE),
        (Decimal(100), Severity.PAGE),
    ],
)
def test_an_above_is_worse_signal_grades_at_its_boundaries(
    value: Decimal, expected: Severity
) -> None:
    """Both boundaries inclusive, and the page level checked first."""
    level = SERVICE_LEVELS[MARKET_DATA_FRESHNESS]

    assert level.threshold.severity(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal(1), Severity.HEALTHY),
        (Decimal("0.9995"), Severity.HEALTHY),
        (Decimal("0.999"), Severity.WARN),
        (Decimal("0.995"), Severity.WARN),
        (Decimal("0.99"), Severity.PAGE),
        (Decimal(0), Severity.PAGE),
    ],
)
def test_a_below_is_worse_signal_grades_the_other_way(
    value: Decimal, expected: Severity
) -> None:
    """Connectivity is worse when it falls, and the direction is not inferred."""
    level = SERVICE_LEVELS[BROKER_CONNECTIVITY]

    assert level.threshold.severity(value) is expected


def test_direction_is_declared_not_inferred_from_the_numbers() -> None:
    """Both directions occur in the table, so guessing would invert one of them."""
    directions = {level.threshold.direction for level in SERVICE_LEVELS.values()}

    assert directions == {Direction.ABOVE_IS_WORSE, Direction.BELOW_IS_WORSE}


def test_a_healthy_reading_produces_no_breach() -> None:
    """``None``, not a record carrying severity ``HEALTHY``."""
    assessment = assess(
        SERVICE_LEVELS[MODEL_DRIFT_PSI],
        Observation(
            signal=MODEL_DRIFT_PSI,
            value=Decimal("0.02"),
            observed_at=AT,
            source="qrp.monitoring.drift",
        ),
    )

    assert assessment.is_healthy
    assert assessment.breach is None


def test_a_breach_record_carries_what_a_transition_would_need() -> None:
    """SV-2.2, asserted against the real ``BreakerPolicy`` rather than by eye.

    ``soft_controls``, ``hard_controls`` and ``emergency_controls`` are
    ``frozenset[str]``, so the join is a set intersection over
    :attr:`~qrp.monitoring.slo.BreachRecord.control` and nothing else.
    """
    assessment = assess(
        SERVICE_LEVELS[INTRADAY_DRAWDOWN],
        Observation(
            signal=INTRADAY_DRAWDOWN,
            value=Decimal("1.0"),
            observed_at=AT,
            source="qrp.risk.limits.BookState",
        ),
    )
    record = assessment.breach
    assert record is not None

    policy = BreakerPolicy(
        soft_controls=frozenset({MODEL_DRIFT_PSI}),
        hard_controls=frozenset({INTRADAY_DRAWDOWN}),
        degross_factor=Decimal("0.5"),
        consecutive_vetoes_to_trip=3,
        emergency_controls=frozenset({INTRADAY_DRAWDOWN}),
    )

    assert record.severity is Severity.PAGE
    assert frozenset({record.control}) & policy.hard_controls == frozenset(
        {INTRADAY_DRAWDOWN}
    )
    assert record.observed == Decimal("1.0")
    assert record.threshold == Decimal(1)
    assert record.direction is Direction.ABOVE_IS_WORSE
    assert record.observed_at == AT
    assert record.source == "qrp.risk.limits.BookState"
    assert record.basis.strip()
    assert INTRADAY_DRAWDOWN in record.detail


def test_a_breach_record_shares_limit_breach_field_types() -> None:
    """The same kind of name, checked against the annotations not the prose."""
    monitoring = {field.name: field.type for field in dataclasses.fields(BreachRecord)}
    risk = {field.name: field.type for field in dataclasses.fields(LimitBreach)}

    for shared in ("control", "observed", "detail"):
        assert monitoring[shared] == risk[shared], shared


def test_nothing_in_the_package_can_advance_the_kill_switch() -> None:
    """Structural, not tested-for: the package does not import the machine.

    §11.3's transition is P10's, and a monitoring package able to make a
    live-capital state change is what `governance.md` §9 makes non-delegable.
    """
    imported: set[str] = set()
    for module in sorted(MONITORING.glob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
            elif isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)

    assert imported, "no imports were found; the walk is not walking anything."
    assert not {name for name in imported if name.startswith("qrp.risk")}


def test_a_breach_record_refuses_to_be_healthy() -> None:
    """A record that would page somebody about a number inside its objective."""
    with pytest.raises(InvariantViolationError, match="carries severity HEALTHY"):
        BreachRecord(
            control=MODEL_DRIFT_PSI,
            severity=Severity.HEALTHY,
            observed=Decimal("0.01"),
            threshold=Decimal("0.1"),
            direction=Direction.ABOVE_IS_WORSE,
            observed_at=AT,
            source="planted",
            basis="planted",
            detail="planted",
        )


def test_a_reading_of_the_wrong_signal_is_refused() -> None:
    """Latency against a drift threshold is a severity with nothing behind it."""
    with pytest.raises(InvariantViolationError, match="was compared against the"):
        assess(
            SERVICE_LEVELS[MODEL_DRIFT_PSI],
            Observation(
                signal=ORDER_ACK_LATENCY,
                value=Decimal(900),
                observed_at=AT,
                source="planted",
            ),
        )


def test_an_unnamed_observation_is_refused() -> None:
    """A reading that does not say what it read cannot be routed to a rule."""
    with pytest.raises(InvariantViolationError, match="must name its signal"):
        Observation(signal=" ", value=Decimal(0), observed_at=AT, source="planted")


def test_an_unsourced_observation_is_refused() -> None:
    """A reading nobody can attribute cannot be disbelieved either."""
    with pytest.raises(InvariantViolationError, match="no recorded source"):
        Observation(
            signal=MODEL_DRIFT_PSI, value=Decimal(0), observed_at=AT, source=" "
        )


def test_a_naive_timestamp_is_refused() -> None:
    """`skill.md` §17: every instant in this system is UTC."""
    with pytest.raises(InvariantViolationError):
        Observation(
            signal=MODEL_DRIFT_PSI,
            value=Decimal(0),
            observed_at=AT.replace(tzinfo=None),
            source="planted",
        )


def test_a_pass_over_zero_observations_is_refused() -> None:
    """Zero breaches over zero readings looks exactly like a healthy system.

    The vacuous pass this repository keeps finding, in its monitoring costume.
    """
    with pytest.raises(InvariantViolationError, match="zero observations"):
        assess_all(SERVICE_LEVELS, ())


def test_a_reading_with_no_objective_is_refused() -> None:
    """A signal nobody thresholded would be silently healthy forever."""
    with pytest.raises(InvariantViolationError, match="no objective"):
        assess_all(
            SERVICE_LEVELS,
            (
                Observation(
                    signal="invented-signal",
                    value=Decimal(1),
                    observed_at=AT,
                    source="planted",
                ),
            ),
        )


def test_a_batch_assesses_in_signal_order() -> None:
    """P8.1d's ordering rule: two passes over the same state read identically."""
    observations = (
        Observation(
            signal=MODEL_DRIFT_PSI,
            value=Decimal("0.30"),
            observed_at=AT,
            source="qrp.monitoring.drift",
        ),
        Observation(
            signal=DATA_QUALITY_GAP_RATE,
            value=Decimal(2),
            observed_at=AT,
            source="qrp.data.realtime.gaps.GapDetector",
        ),
        Observation(
            signal=INTRADAY_DRAWDOWN,
            value=Decimal("0.2"),
            observed_at=AT,
            source="qrp.risk.limits.BookState",
        ),
    )

    assessments = assess_all(SERVICE_LEVELS, observations)

    assert [item.objective.signal for item in assessments] == [
        DATA_QUALITY_GAP_RATE,
        INTRADAY_DRAWDOWN,
        MODEL_DRIFT_PSI,
    ]
    assert [record.control for record in breaches(assessments)] == [
        DATA_QUALITY_GAP_RATE,
        MODEL_DRIFT_PSI,
    ]
    assert [record.severity for record in breaches(assessments)] == [
        Severity.WARN,
        Severity.PAGE,
    ]


def test_breaches_are_empty_when_everything_is_healthy() -> None:
    """And empty is distinguishable from unread, because the pass refused zero."""
    assessments = assess_all(
        SERVICE_LEVELS,
        (
            Observation(
                signal=MODEL_DRIFT_PSI,
                value=Decimal("0.01"),
                observed_at=AT,
                source="qrp.monitoring.drift",
            ),
        ),
    )

    assert breaches(assessments) == ()
    assert all(item.is_healthy for item in assessments)


# --- architecture.md 11.4, the continuous-research table --------------------
#
# M13.1 T2. Same discipline as 11.1's above: the section is PARSED and compared
# cell for cell in both directions, so a row added to the document and not
# implemented fails here, and a row implemented and not in the document fails
# here too.

#: 11.4 runs from its own heading to the end of section 11, which the next
#: top-level heading closes. Bounded for the same reason 11.1's pattern is: a
#: greedy match would swallow whatever follows and report a mismatch about it.
_SECTION_11_4: Final = re.compile(
    r"^### 11\.4 .*?$(.*?)^#{1,3} ", re.MULTILINE | re.DOTALL
)


def architecture_research_slo_rows() -> tuple[tuple[str, str, str, str], ...]:
    """Parse 11.4's table out of ``architecture.md``.

    Returns:
        ``(metric, warn, page, notes)`` per row, in document order.
    """
    text = ARCHITECTURE.read_text(encoding="utf-8")
    section = _SECTION_11_4.search(text)
    if section is None:
        # 11.4 may be the last subsection of the file's section 11.
        tail = text.split("### 11.4 ", 1)
        assert len(tail) == 2, (
            "architecture.md 11.4 was not found. Either the section moved or "
            "the headings were renumbered; until that is resolved this "
            "comparison would pass over an empty table."
        )
        body = tail[1]
    else:
        body = section.group(1)

    rows: list[tuple[str, str, str, str]] = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) != 4:
            continue
        if cells[0] in {"Metric", ""} or set(cells[0]) <= {"-", ":"}:
            continue
        rows.append((cells[0], cells[1], cells[2], cells[3]))
    assert rows, (
        "architecture.md 11.4 was found but yielded no table rows. The table's "
        "shape changed and this comparison is no longer comparing anything."
    )
    return tuple(rows)


def test_the_research_slo_table_matches_the_document() -> None:
    """Every 11.4 row, cell for cell, in both directions.

    11.4 has no *SLO* column, so ``objective`` carries its *Notes* column. That
    substitution is the only liberty taken and it is stated on the mapping.
    """
    documented = architecture_research_slo_rows()
    implemented = tuple(
        (level.row, level.warn_cell, level.page_cell, level.objective)
        for level in RESEARCH_SERVICE_LEVELS.values()
    )

    assert set(documented) - set(implemented) == set(), (
        "these architecture.md 11.4 rows are not in RESEARCH_SERVICE_LEVELS, or "
        "differ from it cell for cell"
    )
    assert set(implemented) - set(documented) == set(), (
        "these RESEARCH_SERVICE_LEVELS rows are not in architecture.md 11.4, or "
        "differ from it cell for cell"
    )


def test_the_research_table_is_separate_from_the_system_table() -> None:
    """11.4's closing sentence, made structural rather than documented.

    *"...may transition the kill-switch (9.3) ONLY for live-trading metrics;
    research-plane breaches page the research on-call and never touch live
    capital."*

    A single merged mapping would put a research breach one ``BreakerPolicy``
    lookup away from a kill-switch transition. Two mappings mean a caller has to
    name which plane it is acting on.
    """
    assert set(SERVICE_LEVELS) & set(RESEARCH_SERVICE_LEVELS) == set()
    assert len(RESEARCH_SERVICE_LEVELS) == 9


def test_every_research_slo_declares_a_producer_and_says_why() -> None:
    """An absent signal is stated per row, never left for a reader to infer."""
    for signal, level in RESEARCH_SERVICE_LEVELS.items():
        assert level.producer_note.strip(), signal
        assert level.signal == signal


def test_the_research_plane_is_almost_entirely_unproduced() -> None:
    """The honest headline of M13.1 T2, asserted rather than asserted-in-prose.

    Eight of nine research signals have nothing that emits them. This is not a
    wiring gap: the components are absent -- no regime detector, no learning
    queue, no knowledge-graph code, no champion alias. Recording it as a number
    means a future session cannot mistake the table for a working monitor.
    """
    blocked = [
        signal
        for signal, level in RESEARCH_SERVICE_LEVELS.items()
        if level.producer is Producer.BLOCKED
    ]

    assert len(blocked) == 8, sorted(blocked)
    assert RESEARCH_SERVICE_LEVELS[CALIBRATION].producer is Producer.AVAILABLE


def test_a_research_breach_is_assessable_by_the_same_rules() -> None:
    """The thresholds are real: `assess` rules on a research SLO unchanged.

    The table is not a document fragment. Whatever produces these signals later
    gets a working comparison rather than a placeholder.
    """
    level = RESEARCH_SERVICE_LEVELS[CALIBRATION]

    healthy = assess(
        level,
        Observation(
            signal=CALIBRATION, value=Decimal("0.01"), observed_at=AT, source="test"
        ),
    )
    warn = assess(
        level,
        Observation(
            signal=CALIBRATION, value=Decimal("0.07"), observed_at=AT, source="test"
        ),
    )
    page = assess(
        level,
        Observation(
            signal=CALIBRATION, value=Decimal("0.20"), observed_at=AT, source="test"
        ),
    )

    assert healthy.severity is Severity.HEALTHY
    assert warn.severity is Severity.WARN
    assert page.severity is Severity.PAGE


def test_the_unrepresentable_page_condition_is_recorded_not_invented() -> None:
    """11.4's Page cell for model health is not a level on that signal.

    *"champion drawdown breach"* is a different condition on a different
    quantity. Page is set equal to Warn rather than to a number nobody chose,
    and the real condition survives verbatim in ``page_cell`` where a reader can
    see that it is unrepresentable here.
    """
    level = RESEARCH_SERVICE_LEVELS[MODEL_HEALTH_SHADOW_DELTA]

    assert level.page_cell == "champion drawdown breach"
    assert level.threshold.page == level.threshold.warn
    assert "NOT A LEVEL ON THIS SIGNAL" in level.threshold.basis
