"""The trial store, and what persistence does and does not buy.

ADR-0046. The ledger holds **one store and no list of its own**, so there is
nothing that could disagree with the table. These tests prove that the chain's
guarantees survive a round trip through PostgreSQL unchanged — and that the one
thing the chain never gave is **still** not given.
"""

from __future__ import annotations

import os
import uuid
from decimal import Decimal
from typing import Final

import psycopg
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.optimization.store import (
    TRIAL_COLUMNS,
    InMemoryTrialStore,
    PostgresTrialStore,
)
from qrp.optimization.trials import (
    GENESIS_DIGEST,
    TrialLedger,
    TrialRecord,
    TrialUniverse,
    trial_digest,
)

DSN: Final = os.environ.get("QRP_POSTGRES_DSN", "")

live: Final = pytest.mark.skipif(
    not DSN,
    reason=(
        "QRP_POSTGRES_DSN is not set; a local Postgres is required. Run "
        "`docker compose up -d postgres` and export the DSN. Skipped rather "
        "than retried: a container-dependent test that flakes is a defect, not "
        "something to paper over (contributing.md 17)."
    ),
)


def a_record(sequence: int, configuration: str, previous: str) -> TrialRecord:
    """Build one correctly chained record.

    Args:
        sequence: Position in the chain.
        configuration: The configuration name.
        previous: The predecessor's digest.

    Returns:
        The record.
    """
    sharpe = Decimal("0.5") + Decimal(sequence)
    return TrialRecord(
        sequence=sequence,
        configuration=configuration,
        sharpe=sharpe,
        observations=23,
        events_delivered=23,
        digest=trial_digest(
            sequence=sequence,
            configuration=configuration,
            sharpe=sharpe,
            observations=23,
            events_delivered=23,
            previous_digest=previous,
        ),
    )


def a_chain(length: int) -> tuple[TrialRecord, ...]:
    """Build a valid chain of the given length.

    Args:
        length: How many records.

    Returns:
        The chain.
    """
    records: list[TrialRecord] = []
    previous = GENESIS_DIGEST
    for index in range(length):
        record = a_record(index, f"config-{index}", previous)
        records.append(record)
        previous = record.digest
    return tuple(records)


# --- the ledger keeps no state of its own -----------------------------------


def test_the_ledger_holds_a_store_and_no_list() -> None:
    """U2.1. One counting path: there is nothing to disagree with the table.

    Asserted against ``__slots__`` rather than by reading the source, so a
    reinstated list fails here whatever it is called.
    """
    assert TrialLedger.__slots__ == ("_store",)


def test_an_in_memory_ledger_is_the_same_ledger_over_a_different_store() -> None:
    """Not "the unpersisted case" — the same class over a different backing."""
    ledger = TrialLedger(InMemoryTrialStore())

    assert ledger.head_digest == GENESIS_DIGEST
    assert ledger.records == ()


def test_a_store_with_a_blank_dsn_is_refused() -> None:
    """Guessing a default would write a trial count to a database nobody chose."""
    with pytest.raises(InvariantViolationError, match="connection string"):
        PostgresTrialStore("   ", uuid.uuid4())


def test_the_column_tuple_matches_what_the_reader_selects() -> None:
    """The tuple is documentation, and this is what keeps it honest.

    ``load`` writes its SELECT literally rather than interpolating this tuple —
    an f-string into SQL is what S608 flags, and the fix is to write the
    statement out, not to silence the rule. So the two are compared here.
    """
    import inspect

    source = inspect.getsource(PostgresTrialStore.load)

    for column in TRIAL_COLUMNS:
        assert column in source, f"{column} is not in the SELECT"


# --- the round trip ---------------------------------------------------------


@live
def test_a_study_survives_a_round_trip_through_the_database() -> None:
    """Written, read back, identical — including the exact Sharpe.

    ``sharpe`` is ``numeric`` and not ``double precision`` precisely so this
    holds: a float column would round the value the digest covers, and the
    chain would then fail to verify while looking like tampering.
    """
    store = PostgresTrialStore(DSN, uuid.uuid4())
    written = a_chain(4)
    for record in written:
        store.append(record)

    assert store.load() == written


@live
def test_the_chain_verifies_after_a_round_trip() -> None:
    """The guarantee is a property of the rows, not of the process."""
    store = PostgresTrialStore(DSN, uuid.uuid4())
    for record in a_chain(5):
        store.append(record)

    TrialUniverse(trials=store.load()).verify()


@live
def test_the_ledger_counts_from_the_table_not_from_memory() -> None:
    """The count comes from the table, so a second ledger continues the chain.

    ``sequence`` is derived from what the store holds rather than from a
    counter, so a fresh ledger over the same study picks up where the last one
    left off instead of restarting at zero.
    """
    study = uuid.uuid4()
    first = TrialLedger(PostgresTrialStore(DSN, study))
    for record in a_chain(3):
        first._store.append(record)

    second = TrialLedger(PostgresTrialStore(DSN, study))

    assert len(second) == 3
    assert second.head_digest == first.head_digest


# --- U2.2: amended, reordered, spliced — all still detected -----------------


@live
def test_an_amended_ledger_is_refused() -> None:
    """An amended trial is refused by the chain, not only by the table.

    The row cannot be amended in the database, so the amendment is applied on
    the way out — which is the harder case, and the one that matters: it proves
    ``verify`` catches it even if a superuser had disabled the trigger, which
    ADR-0046 names as the honest bound on the database guard.
    """
    store = PostgresTrialStore(DSN, uuid.uuid4())
    for record in a_chain(4):
        store.append(record)
    loaded = list(store.load())
    loaded[2] = TrialRecord(
        sequence=loaded[2].sequence,
        configuration=loaded[2].configuration,
        sharpe=Decimal("99.9"),
        observations=loaded[2].observations,
        events_delivered=loaded[2].events_delivered,
        digest=loaded[2].digest,
    )

    with pytest.raises(InvariantViolationError) as caught:
        TrialUniverse(trials=tuple(loaded)).verify()

    assert "digest" in str(caught.value).lower()


@live
def test_a_reordered_ledger_is_refused() -> None:
    """Order is part of the chain: each digest covers its predecessor's."""
    store = PostgresTrialStore(DSN, uuid.uuid4())
    for record in a_chain(4):
        store.append(record)
    loaded = list(store.load())
    loaded[1], loaded[2] = loaded[2], loaded[1]

    with pytest.raises(InvariantViolationError):
        TrialUniverse(trials=tuple(loaded)).verify()


@live
def test_a_spliced_ledger_is_refused() -> None:
    """Two studies joined together. Each is internally valid; the join is not."""
    left = PostgresTrialStore(DSN, uuid.uuid4())
    right = PostgresTrialStore(DSN, uuid.uuid4())
    for record in a_chain(3):
        left.append(record)
        right.append(record)

    spliced = (*left.load()[:2], *right.load()[2:], *left.load()[2:])

    with pytest.raises(InvariantViolationError):
        TrialUniverse(trials=spliced).verify()


# --- U2.3: what persistence does NOT add ------------------------------------


@live
def test_tail_truncation_is_still_undetectable_and_this_records_it() -> None:
    """Persistence did not fix this, and must not be read as fixing it.

    A prefix of a valid chain is a valid chain, and no hash tells you five
    hundred were run. Writing the rows to a database makes the SURVIVING rows
    durable, not the MISSING ones visible.

    Asserted rather than only written down, so that a future change claiming to
    detect truncation has to delete this test and explain why.
    """
    store = PostgresTrialStore(DSN, uuid.uuid4())
    for record in a_chain(10):
        store.append(record)

    prefix = store.load()[:4]

    TrialUniverse(trials=prefix).verify()

    assert len(prefix) == 4
    assert len(store.load()) == 10


def test_the_module_states_the_truncation_limit() -> None:
    """The statement travels with the code, not only with the docs."""
    from qrp.optimization import store as store_module

    assert store_module.__doc__ is not None
    text = store_module.__doc__.lower()

    assert "tail truncation stays undetectable" in text
    assert "surviving" in text
    assert "missing" in text


# --- the table refuses what the record says it refuses ----------------------


@live
def test_the_database_refuses_an_update_to_a_recorded_trial() -> None:
    """Immutability is a property of the database, not of this module."""
    study = uuid.uuid4()
    store = PostgresTrialStore(DSN, study)
    store.append(a_chain(1)[0])

    with (
        pytest.raises(psycopg.errors.RestrictViolation, match="append-only"),
        psycopg.connect(DSN) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "UPDATE trial_ledger SET sharpe = 99 WHERE study_id = %s", (str(study),)
        )


@live
def test_the_database_refuses_a_trial_that_could_not_have_been_computed() -> None:
    """A Sharpe over one observation divides by ``T - 1 = 0``.

    The in-memory ``NetReturnSeries`` already refuses it; the table refuses it
    too, so a row cannot record a ratio nothing could have produced.
    """
    study = uuid.uuid4()

    with (
        pytest.raises(psycopg.errors.CheckViolation, match="observations"),
        psycopg.connect(DSN) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "INSERT INTO trial_ledger (study_id, sequence, configuration, sharpe, "
            "observations, events_delivered, digest) VALUES (%s, 0, 'x', 1, 1, 1, %s)",
            (str(study), "a" * 64),
        )
