"""Deterministic append-only cleaning: dedup, outlier flags, timezone norms.

Cleaning **annotates; it never mutates**. Raw data is immutable (`skill.md` §15),
corrections are new rows (architecture.md §6.3), and every decision is a
versioned, timestamped annotation applied at read time — exactly as corporate
actions are in P2.1.

Every rule is causal: it uses only data knowable at the point of application, and
its causality argument is stated in its docstring. Rules **flag** rather than
assert error, because financial returns are fat-tailed and an extreme value is
usually a real event rather than a fault (`skill.md` §3).
"""

from __future__ import annotations

from qrp.data.cleaning.annotations import (
    ANNOTATION_COLUMNS,
    FLAG_COLUMN,
    CleaningAnnotation,
    annotations_to_frame,
    apply_annotations,
)
from qrp.data.cleaning.pipeline import CleaningPipeline
from qrp.data.cleaning.rules import (
    CleaningRule,
    DuplicateEventRule,
    TrailingDeviationRule,
)

__all__ = [
    "ANNOTATION_COLUMNS",
    "FLAG_COLUMN",
    "CleaningAnnotation",
    "CleaningPipeline",
    "CleaningRule",
    "DuplicateEventRule",
    "TrailingDeviationRule",
    "annotations_to_frame",
    "apply_annotations",
]
