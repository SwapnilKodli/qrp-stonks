"""Lineage encoding and decoding, exercised without a server.

These are the rules that matter — what survives a round trip and what is refused
rather than filled in — and none of them needs MLflow running. That is why they
live in :mod:`qrp.experiment_tracking.tags` rather than inside the client.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.provenance import RunProvenance
from qrp.experiment_tracking.tags import (
    METRIC_TAG_PREFIX,
    PROVENANCE_TAGS,
    TAG_PREFIX,
    metric_tags,
    metrics_from_tags,
    provenance_from_tags,
    provenance_tags,
)

PROVENANCE = RunProvenance(
    config_hash="a" * 64,
    data_hash="b" * 64,
    code_commit="7a58c3e",
    trial_count=42,
    trial_digest="c" * 64,
)


def test_lineage_round_trips_through_tags() -> None:
    """The control, and the property the live round-trip test depends on."""
    tags = provenance_tags(PROVENANCE)

    assert provenance_from_tags(tags, "run-1") == PROVENANCE


def test_every_declared_field_is_emitted() -> None:
    """A field added to the type but not to the tag set would vanish silently."""
    tags = provenance_tags(PROVENANCE)

    assert set(tags) == {f"{TAG_PREFIX}.{field}" for field in PROVENANCE_TAGS}


@pytest.mark.parametrize("dropped", PROVENANCE_TAGS)
def test_a_missing_lineage_tag_is_refused_rather_than_filled_in(dropped: str) -> None:
    """A reconstruction that supplies missing provenance is a fabrication.

    Parameterised over every field: a refusal that fired only on the first
    missing tag would let the other four through, and the gap would be invisible
    because the reconstructed run reads exactly like a genuine one.
    """
    tags = provenance_tags(PROVENANCE)
    del tags[f"{TAG_PREFIX}.{dropped}"]

    with pytest.raises(InvariantViolationError, match="carries no"):
        provenance_from_tags(tags, "run-1")


def test_a_run_with_no_platform_tags_at_all_is_refused() -> None:
    """The foreign-run case, which is what this refusal exists for."""
    with pytest.raises(InvariantViolationError, match="not written by this platform"):
        provenance_from_tags({"mlflow.source.name": "somewhere"}, "run-1")


def test_an_unreadable_trial_count_is_refused() -> None:
    """A Deflated Sharpe deflated by a number nobody can read is worse than none."""
    tags = provenance_tags(PROVENANCE)
    tags[f"{TAG_PREFIX}.trial_count"] = "several"

    with pytest.raises(InvariantViolationError, match="not an integer"):
        provenance_from_tags(tags, "run-1")


def test_metrics_survive_a_precision_a_double_cannot_hold() -> None:
    """Twenty significant figures do not fit in an IEEE 754 double."""
    exact = Decimal("0.12345678901234567890123")

    read = metrics_from_tags(metric_tags((("ratio", exact),)))

    assert read["ratio"] == exact
    assert Decimal(float(exact)) != exact


def test_foreign_tags_are_ignored_rather_than_parsed_as_metrics() -> None:
    """MLflow sets its own tags; none of them is a measurement."""
    tags = {
        "mlflow.runName": "something",
        f"{TAG_PREFIX}.config_hash": "a" * 64,
        f"{METRIC_TAG_PREFIX}.sharpe": "1.5",
    }

    assert metrics_from_tags(tags) == {"sharpe": Decimal("1.5")}


def test_an_unparseable_metric_is_refused_rather_than_dropped() -> None:
    """A run missing one metric reads exactly like one that never measured it."""
    with pytest.raises(InvariantViolationError, match="not a decimal"):
        metrics_from_tags({f"{METRIC_TAG_PREFIX}.sharpe": "quite good"})
