"""The suite's own helpers, including the paths only a misuse reaches.

A conformance suite is infrastructure three future milestones will depend on, so
its failure modes matter as much as its assertions. Two in particular:

- a subclass that forgets to supply an implementation must say so, not fail
  somewhere confusing;
- an annotation the suite cannot resolve must be treated as *not passing*, never
  as absent-and-therefore-fine.
"""

from __future__ import annotations

from typing import Any

import pytest

from qrp.core.order import Order
from qrp.core.ports.trading import ExecutionPort, OrderAck
from tests.execution_contract.conformance import (
    PORT_METHODS,
    ExecutionPortConformance,
    build_order,
    public_methods,
    resolved_hints,
)
from tests.execution_contract.reference import InMemoryExecutionRecorder


def test_the_port_surface_is_exactly_submit_and_cancel() -> None:
    """The suite checks against the port as declared, not a hardcoded list.

    If ``ExecutionPort`` gains a method, this fails and forces the conformance
    expectations to be revisited deliberately — rather than the suite silently
    continuing to check yesterday's surface.
    """
    assert {"submit", "cancel"} == PORT_METHODS


def test_the_base_fixture_refuses_to_be_used_directly() -> None:
    """A subclass that forgets the implementation gets a usable message.

    Reached through ``__wrapped__`` because pytest intercepts direct calls to a
    fixture with its own error. That error is the right one for a *caller* and
    the wrong one for this test, which is checking that the body underneath says
    what a P8/P10/P11 author needs to hear.
    """
    unwrapped = ExecutionPortConformance.execution_port.__wrapped__

    with pytest.raises(NotImplementedError, match="execution_port"):
        unwrapped(ExecutionPortConformance())


def test_unresolvable_annotations_are_reported_as_absent() -> None:
    """An annotation that cannot be resolved fails the signature assertions.

    Returning an empty mapping is the fail-closed choice: the assertions that
    consume it compare against ``Order`` and ``OrderAck``, so an unresolvable
    annotation is a failure rather than a pass. Treating it as "no constraint"
    would let an adapter escape the check by annotating with a name the suite
    cannot import.
    """

    def probe(order: str) -> None:
        """Stand in for an adapter method.

        Args:
            order: Placeholder, re-annotated below.
        """

    # Assigned rather than written as a literal annotation: a source-level
    # forward reference to a non-existent type is a lint error, and silencing it
    # inline is forbidden (CONTRIBUTING.md 13). This produces the same
    # unresolvable annotation `get_type_hints` would meet in the wild.
    probe.__annotations__ = {"order": "NotAReticulatedType", "return": "None"}

    assert resolved_hints(probe) == {}


def test_resolved_hints_reads_a_real_signature() -> None:
    """The happy path resolves string annotations to objects."""
    hints = resolved_hints(InMemoryExecutionRecorder().submit)

    assert hints["order"] is Order
    assert hints["return"] is OrderAck


def test_public_methods_ignores_state() -> None:
    """Fields are not surface; an implementation may hold what it needs."""
    recorder = InMemoryExecutionRecorder()

    surface = public_methods(recorder)

    assert surface == {"submit", "cancel"}
    assert recorder.accepted == {}


def test_build_order_defaults_to_risk_approved() -> None:
    """The only state from which submission is legal."""
    assert build_order().state.value == "RISK_APPROVED"


def test_build_order_varies_the_identity() -> None:
    """Distinct ids are how the ordering and duplicate assertions stay honest."""
    assert build_order(client_order_id="z" * 64).client_order_id == "z" * 64


def test_the_reference_is_usable_where_the_port_is_expected() -> None:
    """A last structural check with no fixtures involved."""

    def domain_call(port: ExecutionPort) -> Any:
        return port.submit(build_order())

    assert domain_call(InMemoryExecutionRecorder()).is_duplicate is False
