"""Encoding lineage as MLflow tags, and decoding it back without inventing any.

Split out of :mod:`qrp.experiment_tracking.client` for the same reason
:mod:`scripts._migrations` was split out of the two migration runners: everything
here is a pure function of a mapping, so the rules that matter can be exercised
without a server. What is left in the client is the part that genuinely needs
one.

The asymmetry is deliberate
---------------------------

Encoding is total -- every provenance produces tags. Decoding is **partial**, and
:func:`provenance_from_tags` refuses rather than filling a gap. A run written by
something other than this platform carries no lineage, and reconstructing it with
plausible values would manufacture provenance the store never held. ``skill.md``
15 requires config, data hash, code commit and trial count; a reconstruction that
supplies them is a fabrication, not a read.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.provenance import RunProvenance

#: Tag namespace for everything this platform records beyond MLflow's own fields.
#: Prefixed so a reader can tell platform lineage from MLflow's ``mlflow.*`` tags
#: and from whatever a user sets by hand.
TAG_PREFIX: Final = "qrp"

#: The run's content-derived identity, tagged so a repeat is findable.
IDENTITY_TAG: Final = f"{TAG_PREFIX}.run_identity"

#: Exact decimal metric values, one tag per metric, under this prefix.
METRIC_TAG_PREFIX: Final = f"{TAG_PREFIX}.metric"

#: Lineage fields, one tag each. The order is the order they are reported in.
PROVENANCE_TAGS: Final = (
    "config_hash",
    "data_hash",
    "code_commit",
    "trial_count",
    "trial_digest",
)


def provenance_tags(provenance: RunProvenance) -> dict[str, str]:
    """Render lineage as namespaced tags.

    Args:
        provenance: The lineage.

    Returns:
        One tag per field, namespaced under :data:`TAG_PREFIX`.
    """
    return {
        f"{TAG_PREFIX}.{field}": str(getattr(provenance, field))
        for field in PROVENANCE_TAGS
    }


def metric_tags(metrics: tuple[tuple[str, Decimal], ...]) -> dict[str, str]:
    """Render metrics as exact decimal strings.

    MLflow's metric column is a double. These tags are what survives it, and
    what :func:`metrics_from_tags` reads back.

    Args:
        metrics: Name and value pairs.

    Returns:
        One tag per metric.
    """
    return {f"{METRIC_TAG_PREFIX}.{name}": str(value) for name, value in metrics}


def provenance_from_tags(tags: Mapping[str, str], run_id: str) -> RunProvenance:
    """Reconstruct lineage from tags, refusing to invent any.

    Args:
        tags: The run's tags.
        run_id: Named in the refusal so an operator can go and look at it.

    Returns:
        The lineage as recorded.

    Raises:
        InvariantViolationError: If any lineage tag is absent, or the trial count
            is not an integer.
    """
    missing = [
        field for field in PROVENANCE_TAGS if f"{TAG_PREFIX}.{field}" not in tags
    ]
    if missing:
        raise InvariantViolationError(
            f"run {run_id} carries no {missing} lineage tag(s), so it was not "
            f"written by this platform. Returning it as a TrackedRun would "
            f"manufacture provenance the store never held -- skill.md 15 "
            f"requires config, data hash, code commit and trial count, and a "
            f"reconstruction that supplies them is a fabrication, not a read."
        )

    raw_count = tags[f"{TAG_PREFIX}.trial_count"]
    try:
        trial_count = int(raw_count)
    except ValueError as exc:
        raise InvariantViolationError(
            f"run {run_id} carries a trial count of {raw_count!r}, which is not "
            f"an integer. A Deflated Sharpe computed against it would be "
            f"deflated by a number nobody can read."
        ) from exc

    return RunProvenance(
        config_hash=tags[f"{TAG_PREFIX}.config_hash"],
        data_hash=tags[f"{TAG_PREFIX}.data_hash"],
        code_commit=tags[f"{TAG_PREFIX}.code_commit"],
        trial_count=trial_count,
        trial_digest=tags[f"{TAG_PREFIX}.trial_digest"],
    )


def metrics_from_tags(tags: Mapping[str, str]) -> dict[str, Decimal]:
    """Read metrics back at full decimal precision.

    Args:
        tags: The run's tags.

    Returns:
        Metric name to exact value.

    Raises:
        InvariantViolationError: If a metric tag does not parse as a decimal.
            Skipping it would silently drop a measurement, and a run missing one
            metric reads exactly like a run that never had it.
    """
    metrics: dict[str, Decimal] = {}
    for key, value in tags.items():
        if not key.startswith(f"{METRIC_TAG_PREFIX}."):
            continue
        name = key[len(METRIC_TAG_PREFIX) + 1 :]
        try:
            metrics[name] = Decimal(value)
        except InvalidOperation as exc:
            raise InvariantViolationError(
                f"metric {name!r} is tagged {value!r}, which is not a decimal. "
                f"Dropping it would leave a run that reads exactly like one that "
                f"never measured it."
            ) from exc
    return metrics
