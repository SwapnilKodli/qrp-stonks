"""The order FSM matches `architecture.md` §10.1, compared by parsing.

**ADR-0010 exists because this exact diagram was transcribed with two edges
missing.** So the comparison reads the Mermaid block out of the document rather
than transcribing it a second time: a second transcription can drift in the same
way the first one did, and then the check proves only that two copies agree.

The same technique was used at P7.1b for the kill-switch diagram, for the same
reason, and this module reuses the shape rather than inventing a second one.

Both directions, and the extra edge is the dangerous one
----------------------------------------------------------

A one-directional check catches only the defect ADR-0010 found — an edge the
diagram draws that the code does not implement, which strands an order. The
reverse is worse: an edge the code implements that the diagram does not draw is a
path nobody authorised, and on an order FSM that means a way to reach
``SUBMITTED`` that the Risk Engine never saw.

Two absences are asserted by name
----------------------------------

* **No** ``PARTIALLY_FILLED → PARTIALLY_FILLED`` **self-loop.** ADR-0010 Gap 2
  was ratified as Option 2B on 2026-08-04: what changes across successive partial
  fills is accumulated quantity, *data, not state*. The ADR asked for a test that
  asserts the self-loop is illegal **and says why**, so a future session changing
  it does so deliberately rather than by accident. This is that test.
* **No** ``VALIDATED → REJECTED`` **or** ``RISK_APPROVED → REJECTED``. A veto is
  ours and a rejection is the venue's, and ADR-0010 refused to conflate them
  because doing so *"would permanently destroy the ability to measure veto rate
  as a query over order state rather than a join against ``risk_events``"*.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.core.exceptions import InvalidOrderStateTransitionError
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.core.order import (
    LEGAL_TRANSITIONS,
    TERMINAL_STATES,
    ClientOrderId,
    Order,
    OrderSide,
    OrderState,
    OrderType,
    TimeInForce,
    transition,
)

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
ARCHITECTURE: Final = REPO_ROOT / "architecture.md"

#: The Mermaid markers that are not transitions between states.
_INITIAL_AND_TERMINAL: Final = "[*]"


def documented_edges() -> set[tuple[str, str]]:
    """Parse §10.1's Mermaid block out of ``architecture.md``.

    Read from the document, never transcribed. See this module's docstring.

    Returns:
        ``(from_state, to_state)`` for every real transition. The ``[*]`` initial
        and terminal markers are excluded: they mark where the lifecycle begins
        and ends, not edges between states.
    """
    text = ARCHITECTURE.read_text(encoding="utf-8")
    block = re.search(
        r"### 10\.1 Order lifecycle FSM\s*```mermaid\n(.*?)```",
        text,
        flags=re.DOTALL,
    )
    assert block is not None, (
        "the architecture.md 10.1 Mermaid block is no longer findable. This "
        "check parses the diagram rather than transcribing it, so a heading or "
        "fence that moved makes the comparison silently empty -- which would "
        "report agreement between the code and nothing."
    )
    edges: set[tuple[str, str]] = set()
    for line in block.group(1).splitlines():
        match = re.match(r"\s*(\S+)\s*-->\s*(\S+)\s*$", line)
        if match is None:
            continue
        source, target = match.groups()
        if _INITIAL_AND_TERMINAL in (source, target):
            continue
        edges.add((source, target))
    return edges


def implemented_edges() -> set[tuple[str, str]]:
    """Return the implemented transition relation in the same shape.

    Returns:
        ``(from_state, to_state)`` for every implemented edge.
    """
    return {
        (source.value, target.value)
        for source, targets in LEGAL_TRANSITIONS.items()
        for target in targets
    }


def test_the_diagram_parses_to_something() -> None:
    """The non-vacuity check, before any comparison is trusted.

    An empty parse compares equal to an empty implementation, and the two
    assertions below would both pass having checked nothing. That is the shape
    of vacuous pass this repository has shipped before.
    """
    documented = documented_edges()

    assert len(documented) == 12, sorted(documented)
    assert len(implemented_edges()) == 12
    assert ("CREATED", "VALIDATED") in documented
    assert ("VALIDATED", "VETOED") in documented
    assert ("RISK_APPROVED", "VETOED") in documented


def test_every_documented_edge_is_implemented() -> None:
    """Direction one: the defect ADR-0010 found. A missing edge strands an order."""
    missing = documented_edges() - implemented_edges()

    assert not missing, (
        f"architecture.md 10.1 draws these edges and qrp.core.order does not "
        f"implement them: {sorted(missing)}. ADR-0010 was raised because two "
        f"edges were transcribed away, and an order in a state with no legal "
        f"exit is stranded -- there is no workaround short of some other module "
        f"inventing a local transition, which defeats the single source of truth "
        f"the FSM exists to be."
    )


def test_every_implemented_edge_is_documented() -> None:
    """Direction two, and the more dangerous one on an order FSM."""
    extra = implemented_edges() - documented_edges()

    assert not extra, (
        f"qrp.core.order implements these edges and architecture.md 10.1 does "
        f"not draw them: {sorted(extra)}. An unauthorised edge on this FSM is a "
        f"way to reach a state nobody approved -- and the states between "
        f"VALIDATED and SUBMITTED are exactly where the Risk Engine's veto sits "
        f"(architecture.md 9.1)."
    )


def test_the_partial_fill_self_loop_is_illegal_and_here_is_why() -> None:
    """ADR-0010 Gap 2, ratified as Option 2B on 2026-08-04.

    The ADR asked for this test in those words: *"A test asserts the self-loop is
    currently illegal and says why, so a future session changing it does so
    deliberately rather than by accident."*

    **Why:** a self-loop is a transition that changes no state. What changes
    across successive partial fills is the accumulated filled quantity — data,
    not state — and encoding it as a transition invites the FSM to be treated as
    an event log, which it is not. The event log is
    :mod:`qrp.execution.journal`, and it records every fill including the ones
    that move no state.

    **The escape hatch, also from ADR-0010:** if the execution runtime naturally
    reached for ``transition(order, PARTIALLY_FILLED)`` on each fill, Option 2A
    would be a one-line change and should be taken. P9.1 built the runtime and it
    does not — see
    :meth:`~qrp.execution.lifecycle.ManagedOrder.apply_fill`, which adds to a
    total and asks the state question once.
    """
    assert (
        OrderState.PARTIALLY_FILLED
        not in LEGAL_TRANSITIONS[OrderState.PARTIALLY_FILLED]
    )
    assert ("PARTIALLY_FILLED", "PARTIALLY_FILLED") not in documented_edges()


def test_a_veto_is_never_routed_to_rejected() -> None:
    """ADR-0010: a rejection is the venue's, a veto is ours.

    Conflating them would *"permanently destroy the ability to measure veto rate
    as a query over order state rather than a join against ``risk_events``"*.
    """
    assert OrderState.REJECTED not in LEGAL_TRANSITIONS[OrderState.VALIDATED]
    assert OrderState.REJECTED not in LEGAL_TRANSITIONS[OrderState.RISK_APPROVED]
    assert OrderState.VETOED in LEGAL_TRANSITIONS[OrderState.VALIDATED]
    assert OrderState.VETOED in LEGAL_TRANSITIONS[OrderState.RISK_APPROVED]
    assert LEGAL_TRANSITIONS[OrderState.SUBMITTED] == frozenset(
        {OrderState.ACKED, OrderState.REJECTED}
    )


def test_rejected_is_reachable_only_from_submitted() -> None:
    """The venue can only decline what it was sent."""
    sources = {
        source.value
        for source, targets in LEGAL_TRANSITIONS.items()
        if OrderState.REJECTED in targets
    }

    assert sources == {"SUBMITTED"}


def test_vetoed_is_reachable_only_before_submission() -> None:
    """Once an order is at the venue our refusal is no longer the operative fact."""
    sources = {
        source.value
        for source, targets in LEGAL_TRANSITIONS.items()
        if OrderState.VETOED in targets
    }

    assert sources == {"VALIDATED", "RISK_APPROVED"}


def test_the_diagram_marks_exactly_the_implemented_terminals() -> None:
    """``X --> [*]`` in §10.1 is the terminal marker, and there are four."""
    text = ARCHITECTURE.read_text(encoding="utf-8")
    block = re.search(
        r"### 10\.1 Order lifecycle FSM\s*```mermaid\n(.*?)```", text, flags=re.DOTALL
    )
    assert block is not None
    marked = {
        line.split("-->")[0].strip()
        for line in block.group(1).splitlines()
        if "-->" in line and line.split("-->")[1].strip() == _INITIAL_AND_TERMINAL
    }

    assert marked == {state.value for state in TERMINAL_STATES}
    assert len(marked) == 4


def an_order(state: OrderState) -> Order:
    """Build an order in a chosen state, bypassing the FSM deliberately.

    Constructing directly rather than transitioning into the state is the point:
    the terminals below must refuse an exit however the order arrived there.

    Args:
        state: The state to construct in.

    Returns:
        The order.
    """
    return Order(
        client_order_id=ClientOrderId("f" * 64),
        instrument=Instrument(
            figi=InstrumentId("BBG000B9XRY4"),
            symbol="AAPL",
            asset_class=AssetClass.EQUITY,
            currency=Currency.USD,
            tick_size=Decimal("0.01"),
            lot_size=Decimal(1),
        ),
        side=OrderSide.BUY,
        quantity=Decimal(100),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
        state=state,
    )


@pytest.mark.parametrize("terminal", sorted(TERMINAL_STATES, key=str))
def test_no_terminal_admits_any_exit(terminal: OrderState) -> None:
    """Every terminal refuses **every** state, not merely the plausible ones.

    Args:
        terminal: The terminal under test.
    """
    stuck = an_order(terminal)

    assert LEGAL_TRANSITIONS[terminal] == frozenset()
    for target in OrderState:
        with pytest.raises(InvalidOrderStateTransitionError, match="terminal: none"):
            transition(stuck, target)
