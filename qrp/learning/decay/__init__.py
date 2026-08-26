"""Alpha-decay vs drawdown (Chow/CUSUM/Bai-Perron/SPRT).

`architecture.md` §3.1 and §21.2. M12.B U2 implements the **pre-commitment**
half: a threshold fixed before deployment, and a detector that notices a
crossing and says so.

§21.2: *"when a pre-committed threshold is crossed, launch research
automatically. It never deploys."* **This launches nothing either.** Enqueuing a
research experiment is P12.6's ``ResearchSchedulerPort``, it needs the
``research_queue`` schema, and that schema is an unratified record — so the
output is a proposal a person acts on.

The threshold cannot be loosened
--------------------------------

:class:`~qrp.learning.decay.threshold.DecayThreshold` is frozen and
tighten-only, the M5.1 idiom: there is no ``relax``, no ``widen`` and no setter,
because `skill.md` §14's point is that the moment a human wants to move a
threshold is the moment it is about to trigger.

The sample floor is **not tightenable in either direction**, which is a decision
rather than an omission: `skill.md` §19.5 makes answering too early and
answering too late both failures, so neither direction is unambiguously
stricter.

Undecided is not healthy
------------------------

Below the committed floor the verdict is ``UNDECIDED`` and **no comparison is
made**. A detector that reported "within criteria" on four events would be
trusted for a claim it never made.

What is not here
----------------

ADWIN, DDM/EDDM, Page-Hinkley, KSWIN and BOCPD are §21.2's detector suite and
P12.5's. Every one of them carries streaming state between calls, and state that
survives a call is the persistence this milestone may not add.
"""

from __future__ import annotations

from qrp.learning.decay.detector import (
    ASSESSMENT_VERSION,
    DecayAssessment,
    DecayVerdict,
    assess_decay,
    canonical,
    digest,
    longest_miss_run,
)
from qrp.learning.decay.threshold import MINIMUM_SAMPLE_FLOOR, DecayThreshold

__all__ = [
    "ASSESSMENT_VERSION",
    "MINIMUM_SAMPLE_FLOOR",
    "DecayAssessment",
    "DecayThreshold",
    "DecayVerdict",
    "assess_decay",
    "canonical",
    "digest",
    "longest_miss_run",
]
