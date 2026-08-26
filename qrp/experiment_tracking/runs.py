"""A run as this platform defines it, before MLflow is involved at all.

:class:`TrackedRun` is a value: parameters, metrics and lineage, with an identity
derived from its content. Nothing here talks to a server, which is what lets the
whole shape be tested without one and what keeps the network-dependent surface
down to :mod:`qrp.experiment_tracking.client`.

Ordering is canonical, not insertion order
------------------------------------------

Parameters and metrics are sorted by name on construction. Two runs that carry
the same pairs in a different order are the same run, and an identity that
disagreed with that would report a repeat as new -- which is the one question a
tracking store exists to answer. This is the same canonical-ordering discipline
the HRP defect in ``CLAUDE.md``'s gotchas made a standing rule.

Metrics are ``Decimal``
-----------------------

``CLAUDE.md`` makes Decimal arithmetic the house rule, and a metric is exactly
where binary floating point does damage quietly: a Sharpe that round-trips
through ``float`` and back differs in the last places, so a run recorded twice
compares unequal for a reason that has nothing to do with the research.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.provenance import RunProvenance, run_identity


def _canonical_pairs(values: Mapping[str, str]) -> tuple[tuple[str, str], ...]:
    """Sort a mapping into stable pairs, refusing a blank name.

    Args:
        values: The mapping.

    Returns:
        Pairs ordered by name.

    Raises:
        InvariantViolationError: If any name is blank.
    """
    for name in values:
        if not name.strip():
            raise InvariantViolationError(
                "a parameter or metric name is blank. An unnamed value cannot be "
                "compared across runs, and it occupies a slot that reads as "
                "though something were recorded there."
            )
    return tuple(sorted(values.items()))


@dataclass(frozen=True, slots=True)
class TrackedRun:
    """One recordable run and everything required to reproduce it.

    Attributes:
        name: What the run is called.
        provenance: Its lineage, per ``skill.md`` 15.
        parameters: The run's inputs, canonically ordered.
        metrics: The run's measured outputs, canonically ordered.
    """

    name: str
    provenance: RunProvenance
    parameters: tuple[tuple[str, str], ...] = field(default=())
    metrics: tuple[tuple[str, Decimal], ...] = field(default=())

    def __post_init__(self) -> None:
        """Refuse an unnamed run.

        Raises:
            InvariantViolationError: If the name is blank.
        """
        if not self.name.strip():
            raise InvariantViolationError(
                "a tracked run has a blank name. Every run in a store is read "
                "back by somebody looking for a particular one, and an unnamed "
                "row is found by nobody while still counting toward the total."
            )

    @classmethod
    def build(
        cls,
        name: str,
        provenance: RunProvenance,
        parameters: Mapping[str, str],
        metrics: Mapping[str, Decimal],
    ) -> TrackedRun:
        """Construct a run with canonically ordered parameters and metrics.

        Args:
            name: What the run is called.
            provenance: Its lineage.
            parameters: The run's inputs.
            metrics: The run's measured outputs.

        Returns:
            The run.

        Raises:
            InvariantViolationError: If a name is blank.
        """
        for metric_name in metrics:
            if not metric_name.strip():
                raise InvariantViolationError(
                    "a metric name is blank. An unnamed measurement cannot be "
                    "compared across runs."
                )
        return cls(
            name=name,
            provenance=provenance,
            parameters=_canonical_pairs(parameters),
            metrics=tuple(sorted(metrics.items())),
        )

    @property
    def canonical_parameters(self) -> str:
        """Return the parameters as ordered ``key=value`` lines.

        Returns:
            One pair per line, sorted by name.
        """
        return "\n".join(f"{key}={value}" for key, value in self.parameters)

    @property
    def identity(self) -> str:
        """Return this run's content-derived identity.

        Returns:
            A SHA-256 hexdigest over the name, lineage and parameters.
        """
        return run_identity(self.name, self.provenance, self.canonical_parameters)
