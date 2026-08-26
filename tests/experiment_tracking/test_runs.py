"""Canonical ordering, and why a run's identity must not depend on insertion order."""

from __future__ import annotations

from decimal import Decimal

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.provenance import RunProvenance
from qrp.experiment_tracking.runs import TrackedRun

PROVENANCE = RunProvenance(
    config_hash="a" * 64,
    data_hash="b" * 64,
    code_commit="7a58c3e",
    trial_count=42,
    trial_digest="c" * 64,
)


def test_parameters_are_sorted_regardless_of_insertion_order() -> None:
    """Two runs carrying the same pairs are the same run.

    ``CLAUDE.md``'s gotchas make canonical ordering a standing rule after the HRP
    defect: an order-dependent algorithm is correct alone and wrong in aggregate.
    """
    first = TrackedRun.build("s", PROVENANCE, {"z": "1", "a": "2"}, {})
    second = TrackedRun.build("s", PROVENANCE, {"a": "2", "z": "1"}, {})

    assert first.parameters == (("a", "2"), ("z", "1"))
    assert first.identity == second.identity


def test_a_different_parameter_value_is_a_different_run() -> None:
    """The control: identity is not constant across parameter changes."""
    first = TrackedRun.build("s", PROVENANCE, {"lookback": "20"}, {})
    second = TrackedRun.build("s", PROVENANCE, {"lookback": "21"}, {})

    assert first.identity != second.identity


def test_metrics_keep_full_decimal_precision() -> None:
    """A metric is where binary floating point does damage quietly."""
    exact = Decimal("1.2345678901234567890")
    run = TrackedRun.build("s", PROVENANCE, {}, {"sharpe": exact})

    assert dict(run.metrics)["sharpe"] == exact


def test_an_unnamed_run_is_refused() -> None:
    """An unnamed row is found by nobody while still counting toward the total."""
    with pytest.raises(InvariantViolationError, match="blank name"):
        TrackedRun(name="   ", provenance=PROVENANCE)


def test_a_blank_parameter_name_is_refused() -> None:
    """An unnamed value occupies a slot that reads as though something were there."""
    with pytest.raises(InvariantViolationError, match="blank"):
        TrackedRun.build("s", PROVENANCE, {" ": "1"}, {})


def test_a_blank_metric_name_is_refused() -> None:
    """The same rule on the measurement side."""
    with pytest.raises(InvariantViolationError, match="blank"):
        TrackedRun.build("s", PROVENANCE, {}, {"": Decimal(1)})
