"""Model training, CPCV validation, inference, registry client, and drift wiring.

`architecture.md` §3.1. Two halves of the training pipeline exist so far, and
they are two halves of **one** correction:

* :mod:`qrp.ml.labelling` — triple-barrier labels (`roadmap.md` P12.4 T2),
  carrying **which** barrier was touched and an ``available_ts`` no earlier than
  the touch.
* :mod:`qrp.ml.validation` — purged and embargoed splitters, CPCV, the block
  bootstrap (P8.2), and uniqueness weighting with the sequential bootstrap
  (M12.A).

The fact underneath both: **overlapping triple-barrier labels are not IID.**
Purging removes the leak *across* the train/test boundary; uniqueness weighting
removes the double-counting *within* the training set. A pipeline with one and
not the other is half-corrected, and the half that is done makes it look careful.

**Nothing here fits a model yet.** Training, the registry client and drift
wiring are P12.4's, and the registry half is behind the Governance Gate
(`architecture.md` §18.2) rather than behind an import.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

from qrp.ml.labelling import (
    MIN_VERTICAL_BARS,
    Barriers,
    BarrierTouched,
    LabelEvent,
    LabelSpan,
    TripleBarrierLabel,
    label_frame,
    spans,
    triple_barrier_labels,
)

__all__ = [
    "MIN_VERTICAL_BARS",
    "BarrierTouched",
    "Barriers",
    "LabelEvent",
    "LabelSpan",
    "TripleBarrierLabel",
    "label_frame",
    "spans",
    "triple_barrier_labels",
]
