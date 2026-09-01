"""Where a trial ledger keeps its trials — in memory, or in `trial_ledger`.

ADR-0046, ratified 2026-08-31. The table is append-only at the database:
``UPDATE``, ``DELETE`` and ``TRUNCATE`` all refuse for every role including the
owner, with the honest bound that a superuser can ``ALTER TABLE … DISABLE
TRIGGER`` first.

One counting path, not two
--------------------------

:class:`~qrp.optimization.trials.TrialLedger` holds **exactly one store and no
list of its own.** Persistence *replaces* its state rather than shadowing it, so
there is nothing that could disagree with the table — no cache to invalidate and
no write-through to get wrong. ``records`` and ``head_digest`` read from the
store on every call; an in-memory ledger is not "the unpersisted case", it is
the same ledger over :class:`InMemoryTrialStore`.

That is why this module exists rather than a ``persist=True`` flag. A flag would
have left the list in place and put a second source of truth beside it.

Why the DSN is injected
-----------------------

``.importlinter``'s contracts keep ``qrp.optimization`` from reaching
``qrp.config``, and this module takes the DSN as a constructor argument for the
same reason `qrp.research_memory.store.postgres` does — which is what a
hexagonal adapter should take anyway. The store knows how to talk to a database;
it does not know how the platform is configured, and it cannot find out.

What persistence does not add
-----------------------------

**Tail truncation stays undetectable.** A prefix of a valid chain is a valid
chain, and no hash can tell that five hundred trials were run. Writing the rows
to a database makes the **surviving** rows durable, not the **missing** ones
visible. ADR-0046 says so and this module does not claim otherwise: what defends
against under-counting is that recording happens on the *evaluation* path, so
under-counting requires not evaluating.
"""

from __future__ import annotations

import uuid
from typing import Final, Protocol

import psycopg

from qrp.core.exceptions import InvariantViolationError
from qrp.optimization.trials import TrialRecord

#: The columns read back, in the order :class:`TrialRecord` declares them.
#:
#: Asserted against the SELECT by ``tests/optimization/test_store.py`` rather
#: than interpolated into it. Building the statement from this tuple would have
#: been an f-string into SQL -- flagged by S608, and the fix is to write the
#: statement literally, not to silence the rule.
TRIAL_COLUMNS: Final = (
    "sequence",
    "configuration",
    "sharpe",
    "observations",
    "events_delivered",
    "digest",
)


class TrialStore(Protocol):
    """Where one study's trials live.

    A Protocol **in the consumer**, the idiom this repository uses for every
    port-like seam. ``qrp.optimization`` depends on the behaviour, never on
    whether the rows are in a list or in PostgreSQL.
    """

    def append(self, record: TrialRecord) -> None:
        """Record one trial.

        Args:
            record: The trial, already chained by the ledger.
        """
        ...

    def load(self) -> tuple[TrialRecord, ...]:
        """Return every trial in this study, oldest first.

        Returns:
            The chain, in ``sequence`` order.
        """
        ...


class InMemoryTrialStore:
    """A study that lives only as long as its process.

    Not a stub and not a mock: it is the store a caller gets when durability is
    not wanted, and it goes through the same interface as the persistent one, so
    the two cannot drift.

    **A study kept here does not survive its process** — the condition
    `docs/v0_state.md` recorded as v0's failing clause before
    :class:`PostgresTrialStore` existed.
    """

    __slots__ = ("_records",)

    def __init__(self) -> None:
        """Start an empty study."""
        self._records: list[TrialRecord] = []

    def append(self, record: TrialRecord) -> None:
        """Record one trial.

        Args:
            record: The trial.
        """
        self._records.append(record)

    def load(self) -> tuple[TrialRecord, ...]:
        """Return every trial, oldest first.

        Returns:
            The chain.
        """
        return tuple(self._records)


class PostgresTrialStore:
    """One study's trials in `trial_ledger`. ADR-0046.

    Scoped to a single ``study_id`` at construction, so a ledger cannot reach
    another study's rows and two studies cannot report each other's trials —
    the same constraint :class:`~qrp.optimization.trials.TrialLedger` already
    states about itself.

    Attributes:
        dsn: The connection string. **Injected**, never read from configuration.
        study_id: Which study these rows belong to.
    """

    __slots__ = ("dsn", "study_id")

    def __init__(self, dsn: str, study_id: uuid.UUID) -> None:
        """Bind a store to one study.

        Args:
            dsn: The PostgreSQL connection string.
            study_id: The study's identifier.

        Raises:
            InvariantViolationError: If the DSN is blank. Refusing beats
                connecting to a default nobody chose.
        """
        if not dsn.strip():
            raise InvariantViolationError(
                "a trial store needs a connection string. It is injected rather "
                "than read from configuration, so a blank one means the caller "
                "has none -- and guessing a default would write a study's trial "
                "count to a database nobody chose."
            )
        self.dsn = dsn
        self.study_id = study_id

    def append(self, record: TrialRecord) -> None:
        """Insert one trial.

        The table's own constraints do the refusing: a blank configuration, a
        sample too short to have a second moment, a run that delivered no
        events, or a malformed digest are all rejected at insert rather than
        discovered at read.

        Args:
            record: The trial, already chained by the ledger.
        """
        with psycopg.connect(self.dsn) as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO trial_ledger (study_id, sequence, configuration, "
                "sharpe, observations, events_delivered, digest) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    str(self.study_id),
                    record.sequence,
                    record.configuration,
                    record.sharpe,
                    record.observations,
                    record.events_delivered,
                    record.digest,
                ),
            )
            connection.commit()

    def load(self) -> tuple[TrialRecord, ...]:
        """Read this study's trials back, oldest first.

        Ordered by ``sequence`` and not by ``recorded_at``: the chain's order is
        the sequence, and a clock could tie or drift.

        Returns:
            The chain.
        """
        with psycopg.connect(self.dsn) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT sequence, configuration, sharpe, observations, "
                "events_delivered, digest FROM trial_ledger "
                "WHERE study_id = %s ORDER BY sequence",
                (str(self.study_id),),
            )
            rows = cursor.fetchall()
        return tuple(
            TrialRecord(
                sequence=int(row[0]),
                configuration=str(row[1]),
                sharpe=row[2],
                observations=int(row[3]),
                events_delivered=int(row[4]),
                digest=str(row[5]).strip(),
            )
            for row in rows
        )
