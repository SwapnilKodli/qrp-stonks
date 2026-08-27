"""What the platform has learned, as a value — including what did not work.

``skill.md`` 22 and ``architecture.md`` 22 name the failure this package exists to
prevent by its name: **catastrophic forgetting**. The store's job is not to hold
successes; it is to hold *everything*, so a falsified hypothesis is not re-run
years later by somebody who never saw it fail.

:class:`ResearchFinding` is the concrete type ``qrp.core.ports._payloads``
reserves as ``MemoryRecord`` with the note *"Concrete type: roadmap.md P12.3"*.
That reservation is an empty ``Protocol``, so this satisfies it structurally
without ``qrp/core`` — a boundary path — being touched at all.

Bitemporal, and why both intervals are needed
---------------------------------------------

``valid_from``/``valid_to`` is when the claim was true **in the world**.
``tx_from``/``tx_to`` is when the platform **recorded** it. Two intervals, not
one, because the questions differ:

* *Was this true in March?* reads valid-time.
* *Did we believe it in March?* reads transaction-time.

Only the second can be used to audit a decision. A backtest that read valid-time
would be judging a March decision against knowledge acquired in June, which is
look-ahead wearing a different hat.

Corrections **append and close**, never overwrite — a memory whose rows were
edited cannot answer either question.

The reason a retirement carries is not optional
------------------------------------------------

A ``retired_strategy`` or ``negative_result`` without its reason is the one row
that makes this store **actively harmful** rather than merely empty: it
forecloses a line of research while saying nothing about why. Refused here and
refused again by a CHECK constraint in ``migrations/0002_research_memory.sql`` —
the database is the authority, and this is the earlier, better error message.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Final

from qrp.core.event import Timestamp
from qrp.core.exceptions import InvariantViolationError


class MemoryKind(StrEnum):
    """What sort of claim a finding is.

    The five ``architecture.md`` 6.4 specifies, spelled identically to the
    database CHECK constraint so the two cannot drift.

    Attributes:
        RELATIONSHIP: An asserted link between entities.
        PATTERN: A regularity observed in data.
        MACRO_EVENT: A macro-level occurrence and its effect.
        NEGATIVE_RESULT: A hypothesis that was tested and failed.
        RETIRED_STRATEGY: A strategy withdrawn from consideration.
    """

    RELATIONSHIP = "relationship"
    PATTERN = "pattern"
    MACRO_EVENT = "macro_event"
    NEGATIVE_RESULT = "negative_result"
    RETIRED_STRATEGY = "retired_strategy"


#: The two kinds ``skill.md`` 22 exists for. Both must carry a reason.
KINDS_REQUIRING_A_REASON: Final = frozenset(
    {MemoryKind.NEGATIVE_RESULT, MemoryKind.RETIRED_STRATEGY}
)


@dataclass(frozen=True, slots=True)
class ResearchFinding:
    """One claim the platform holds, with its evidence and its validity.

    Attributes:
        kind: What sort of claim this is.
        subject: The entity or hypothesis the claim is about.
        statement: The symbolic payload. A mapping rather than prose, so a later
            reader can query it rather than parse it.
        confidence: Posterior confidence, or ``None`` where none was computed.
        evidence_refs: Experiment or validation ids supporting the claim.
        valid_from: When the claim became true in the world.
        valid_to: When it stopped being true, or ``None`` if it still holds.
        tx_from: When the platform recorded it.
        tx_to: When this version was superseded, or ``None`` if current.
        retired_reason: Why, for a negative result or a retired strategy.
    """

    kind: MemoryKind
    subject: str
    statement: Mapping[str, object]
    valid_from: Timestamp
    tx_from: Timestamp
    confidence: Decimal | None = None
    evidence_refs: tuple[int, ...] = field(default=())
    valid_to: Timestamp | None = None
    tx_to: Timestamp | None = None
    retired_reason: str | None = None

    def __post_init__(self) -> None:
        """Refuse a finding that cannot be read back usefully.

        Raises:
            InvariantViolationError: If the subject is blank, an interval closes
                before it opens, or a negative result carries no reason.
        """
        if not self.subject.strip():
            raise InvariantViolationError(
                "a research finding has a blank subject. Recall is by subject, so "
                "an unnamed claim is found by nobody while still occupying a row "
                "that reads as though something were remembered."
            )
        if (
            self.kind in KINDS_REQUIRING_A_REASON
            and not (self.retired_reason or "").strip()
        ):
            raise InvariantViolationError(
                f"a {self.kind} carries no retired_reason. skill.md 22 makes "
                f"negative results first-class, and a retirement with no recorded "
                f"reason is worse than none at all: it forecloses a line of "
                f"research while saying nothing about why, so the next person "
                f"cannot tell a dead end from an untried one."
            )
        for name, start, end in (
            ("valid", self.valid_from, self.valid_to),
            ("tx", self.tx_from, self.tx_to),
        ):
            if end is not None and end < start:
                raise InvariantViolationError(
                    f"the {name} interval closes at {end} before it opens at "
                    f"{start}. Every as-of read after it would be wrong, and "
                    f"silently."
                )

    @property
    def requires_a_reason(self) -> bool:
        """Whether this finding's kind makes ``retired_reason`` mandatory.

        Returns:
            ``True`` for a negative result or a retired strategy.
        """
        return self.kind in KINDS_REQUIRING_A_REASON
