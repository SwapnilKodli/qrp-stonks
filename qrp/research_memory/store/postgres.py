"""The research memory, backed by PostgreSQL. ADR-0037, ratified 2026-08-27.

Implements :class:`~qrp.core.ports.learning.ResearchMemoryPort`, which
``qrp/core/ports/learning.py`` already declares as *"Implemented by
``qrp.research_memory.store`` at ROADMAP.md P12.3"*.

Why the connection string is injected
--------------------------------------

``.importlinter`` contract 9 forbids ``qrp.research_memory`` from importing
``qrp.config``. That is not an obstacle worked around here — it is the reason the
DSN is a constructor argument, which is what a hexagonal adapter should take
anyway. The store knows how to talk to a database; it does not know how the
platform is configured, and it cannot find out.

**There is no "latest" read, and that is the whole design**

``CLAUDE.md``'s standing invariant: *no "latest" read exists. Every historical,
intelligence and knowledge-graph read takes an ``asof``, and ``asof`` is
identical to ``decision_ts``.*

So :meth:`PostgresResearchMemory.recall` takes ``asof`` **without a default**,
and no other read method exists on this class. Not "exists but is discouraged" —
absent. A caller who wants the current state must pass the current instant and
say so, which makes the look-ahead question visible at every call site instead of
resolvable by omission.

The ``asof`` resolves against **transaction time**, not valid time. The question
an audit asks is *what did we believe when the decision was made*, and only
``tx_from``/``tx_to`` answers that. Reading valid-time would judge a March
decision against knowledge acquired in June.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Final

import psycopg

from qrp.core.event import Timestamp
from qrp.core.exceptions import InvariantViolationError
from qrp.core.ports._payloads import MemoryId
from qrp.research_memory.records import MemoryKind, ResearchFinding

#: Columns read back by :meth:`PostgresResearchMemory.recall`, in order.
_RECALL_COLUMNS: Final = (
    "kind",
    "statement",
    "confidence",
    "evidence_refs",
    "valid_from",
    "valid_to",
    "tx_from",
    "tx_to",
    "retired_reason",
)


class PostgresResearchMemory:
    """Appends and recalls research findings, always at an instant.

    Attributes:
        dsn: The PostgreSQL connection string.
    """

    def __init__(self, dsn: str) -> None:
        """Bind the store to a database.

        Args:
            dsn: The connection string. Injected rather than read from
                configuration: contract 9 puts ``qrp.config`` out of reach, and
                an adapter that discovered its own database would be one nobody
                could point at a test fixture.

        Raises:
            InvariantViolationError: If the DSN is blank.
        """
        if not dsn.strip():
            raise InvariantViolationError(
                "the research memory was given a blank DSN. Refusing beats "
                "guessing: a store that silently connected to a default would "
                "record findings somewhere nobody reads them."
            )
        self.dsn = dsn

    def record(self, claim: ResearchFinding) -> MemoryId:
        """Append a claim, including a negative result.

        Corrections append a new row and close the prior transaction interval;
        nothing is ever overwritten. This method issues no ``UPDATE`` and no
        ``DELETE``, and a test asserts the module contains neither.

        Args:
            claim: The claim to record.

        Returns:
            The identifier of the recorded claim.

        Raises:
            InvariantViolationError: If the database accepted no row.
        """
        with psycopg.connect(self.dsn) as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO research_memory "
                "(kind, subject_entity, statement, confidence, evidence_refs, "
                " valid_from, valid_to, tx_from, tx_to, retired_reason) "
                "VALUES (%s, NULL, %s::jsonb, %s, %s, %s, %s, %s, %s, %s) "
                "RETURNING memory_id",
                (
                    str(claim.kind),
                    json.dumps({"subject": claim.subject, **dict(claim.statement)}),
                    claim.confidence,
                    list(claim.evidence_refs),
                    claim.valid_from,
                    claim.valid_to,
                    claim.tx_from,
                    claim.tx_to,
                    claim.retired_reason,
                ),
            )
            row = cursor.fetchone()
            if row is None:
                raise InvariantViolationError(
                    "the research memory accepted no row for a finding it was "
                    "asked to record. Reporting success here would leave the "
                    "platform believing a negative result was preserved when it "
                    "was not, which is the forgetting this store exists to stop."
                )
            connection.commit()
            return MemoryId(int(row[0]))

    def recall(self, subject: str, asof: Timestamp) -> tuple[ResearchFinding, ...]:
        """Recall what was believed about a subject at a decision instant.

        Args:
            subject: The entity or hypothesis to recall.
            asof: Decision instant. **Mandatory and without a default** — this is
                ``CLAUDE.md``'s no-latest-read invariant, and the absence of a
                default is what enforces it.

        Returns:
            The claims held at ``asof``, oldest transaction first.

        Raises:
            InvariantViolationError: If the subject is blank.
        """
        if not subject.strip():
            raise InvariantViolationError(
                "recall was asked for a blank subject. An empty result would be "
                "indistinguishable from 'nothing was ever believed about this', "
                "which is the answer that causes an experiment to be re-run."
            )

        with psycopg.connect(self.dsn) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {', '.join(_RECALL_COLUMNS)} "
                "FROM research_memory "
                "WHERE statement ->> 'subject' = %s "
                # Transaction time, not valid time. The question is what we
                # BELIEVED at asof, not what was true at asof.
                "  AND tx_from <= %s "
                "  AND (tx_to IS NULL OR tx_to > %s) "
                "ORDER BY tx_from, memory_id",
                (subject, asof, asof),
            )
            rows = cursor.fetchall()

        return tuple(self._to_finding(subject, row) for row in rows)

    @staticmethod
    def _to_finding(subject: str, row: tuple[object, ...]) -> ResearchFinding:
        """Rebuild a finding from one recalled row.

        Args:
            subject: The subject that was recalled.
            row: The row, in :data:`_RECALL_COLUMNS` order.

        Returns:
            The finding.
        """
        statement = row[1] if isinstance(row[1], dict) else {}
        confidence = row[2]
        return ResearchFinding(
            kind=MemoryKind(str(row[0])),
            subject=subject,
            statement={k: v for k, v in statement.items() if k != "subject"},
            confidence=Decimal(str(confidence)) if confidence is not None else None,
            evidence_refs=tuple(row[3]) if isinstance(row[3], list) else (),
            valid_from=_as_timestamp(row[4]),
            valid_to=_as_optional_timestamp(row[5]),
            tx_from=_as_timestamp(row[6]),
            tx_to=_as_optional_timestamp(row[7]),
            retired_reason=str(row[8]) if row[8] is not None else None,
        )


def _as_timestamp(value: object) -> Timestamp:
    """Narrow a driver value to a timestamp.

    Args:
        value: The column value.

    Returns:
        The timestamp.

    Raises:
        InvariantViolationError: If the column did not hold one.
    """
    if not isinstance(value, Timestamp):
        raise InvariantViolationError(
            f"expected a timestamp column, got {type(value).__name__}. A finding "
            f"whose interval cannot be read cannot be placed in time, and an "
            f"as-of read over it would silently include or exclude it."
        )
    return value


def _as_optional_timestamp(value: object) -> Timestamp | None:
    """Narrow a nullable driver value to a timestamp.

    Args:
        value: The column value.

    Returns:
        The timestamp, or ``None`` for an open interval.
    """
    return None if value is None else _as_timestamp(value)
