"""Structured validation results.

Validation returns **every** violation it found, not a bare boolean and not an
exception on the first failure. Two reasons, both practical:

- A caller decides what to do. Storage may reject the batch; a cleaning pipeline
  may annotate and continue; an operator may want the full picture before
  touching anything. A function that raises on the first problem forecloses all
  of that.
- Fixing data one error per run is how a day disappears. Enumerating them makes
  a bad feed diagnosable in one pass.

Severity separates *this frame is unusable* from *a human should look at this*.
The distinction matters because of `skill.md` §3: financial returns are genuinely
fat-tailed, so an extreme value is very often a real event rather than a fault.
Flagging it ``REVIEW`` preserves it; calling it ``ERROR`` invites deletion.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum


class Severity(StrEnum):
    """How much a violation should alarm the caller."""

    #: The frame breaks a structural contract and cannot be trusted as-is.
    ERROR = "error"

    #: Worth a human's attention, but possibly a genuine market event.
    REVIEW = "review"


@dataclass(frozen=True, slots=True, kw_only=True)
class Violation:
    """One problem found in one frame.

    Attributes:
        check: Identifier of the check that fired, e.g. ``schema.missing_column``.
        severity: Whether this invalidates the frame or merely warrants review.
        message: Human-readable description naming the offending values.
        column: Column the violation concerns, where applicable.
        row_count: How many rows are affected.
    """

    check: str
    severity: Severity
    message: str
    column: str | None = None
    row_count: int = 0


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Every violation found in one validation pass.

    Satisfies the ``ValidationReport`` payload marker declared in
    :mod:`qrp.core.ports._payloads`.

    Attributes:
        violations: All violations, in the order the checks ran.
    """

    violations: tuple[Violation, ...] = field(default=())

    @property
    def is_valid(self) -> bool:
        """Whether the frame is free of ``ERROR``-severity violations.

        ``REVIEW`` violations do not invalidate a frame: an extreme return is
        usually a real event, and treating it as a fault is how genuine tail
        observations get scrubbed out of a dataset (`skill.md` §3).
        """
        return not self.errors

    @property
    def errors(self) -> tuple[Violation, ...]:
        """Violations that make the frame unusable as-is."""
        return tuple(v for v in self.violations if v.severity is Severity.ERROR)

    @property
    def reviews(self) -> tuple[Violation, ...]:
        """Violations flagged for human attention."""
        return tuple(v for v in self.violations if v.severity is Severity.REVIEW)

    def checks_fired(self) -> tuple[str, ...]:
        """Return the identifiers of every check that produced a violation."""
        return tuple(v.check for v in self.violations)

    @classmethod
    def of(cls, violations: Sequence[Violation]) -> ValidationResult:
        """Build a result from a sequence of violations.

        Args:
            violations: The violations found.

        Returns:
            The assembled result.
        """
        return cls(violations=tuple(violations))
