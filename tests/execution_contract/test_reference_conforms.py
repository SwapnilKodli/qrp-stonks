"""The reference implementation passes the conformance suite.

Half of the milestone's demonstration. A suite that has never been shown to pass
anything is as untrustworthy as one that has never been shown to fail anything;
``test_suite_rejects_non_conforming.py`` supplies the other half.

This file is also the worked example P8/P10/P11 copy: four lines, no assertions of
its own, every guarantee inherited.
"""

from __future__ import annotations

import pytest

from qrp.core.ports.trading import ExecutionPort
from tests.execution_contract.conformance import ExecutionPortConformance
from tests.execution_contract.reference import InMemoryExecutionRecorder


class TestInMemoryRecorderConforms(ExecutionPortConformance):
    """The in-memory recorder satisfies the whole execution contract."""

    @pytest.fixture
    def execution_port(self) -> ExecutionPort:
        """The implementation under test."""
        return InMemoryExecutionRecorder()
