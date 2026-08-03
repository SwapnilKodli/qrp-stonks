"""The reusable ``ExecutionPort`` conformance suite.

Import :class:`ExecutionPortConformance` and subclass it to prove an
implementation is substitutable for every other. ROADMAP.md P8.1 (simulated
broker), P10.1 (paper) and P11.1 (live) each consume it; see
:mod:`tests.execution_contract.conformance` for the pattern.

It lives under ``tests/`` rather than in ``qrp/`` deliberately: it is a testing
artifact, not production code, and putting a pytest dependency inside a shipped
package to serve three future milestones would be an abstraction built for later.
"""

from __future__ import annotations

from tests.execution_contract.conformance import (
    PORT_METHODS,
    ExecutionPortConformance,
    build_order,
    public_methods,
    resolved_hints,
)
from tests.execution_contract.reference import (
    InMemoryExecutionRecorder,
    RecordedAck,
)

__all__ = [
    "PORT_METHODS",
    "ExecutionPortConformance",
    "InMemoryExecutionRecorder",
    "RecordedAck",
    "build_order",
    "public_methods",
    "resolved_hints",
]
