"""The ratified PostgreSQL schemas, asserted against a real database.

Every guarantee here is a property of the DATABASE, not of the code that talks to
it -- the distinction ``architecture.md`` 18 draws when it calls a *row*
immutable rather than a repository method. So these tests issue SQL directly: a
repository that refused an ``UPDATE`` would prove something about the repository.

``edgelog.kg_edge_events`` cannot be cleaned up after -- that is the guarantee
working -- so its fixtures use node ids far outside any real range.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from typing import Final

import psycopg
import pytest

DSN_ENVIRONMENT: Final = "QRP_POSTGRES_DSN"

LIVE_REASON: Final = (
    f"{DSN_ENVIRONMENT} is not set; a local Postgres is required. Run "
    f"`docker compose up -d postgres` and export the DSN. Skipped rather than "
    f"retried: a container-dependent test that flakes is a defect, not something "
    f"to paper over (contributing.md 17)."
)

live = pytest.mark.skipif(not os.environ.get(DSN_ENVIRONMENT), reason=LIVE_REASON)

#: Node ids for edge-log fixtures. Far outside any real range, because the log is
#: append-only and these rows are permanent.
FIXTURE_SRC: Final = 999_000_001
FIXTURE_DST: Final = 999_000_002

Connection = psycopg.Connection[tuple[object, ...]]


@pytest.fixture
def connection() -> Iterator[Connection]:
    """Open a connection to the live database.

    Yields:
        The connection.
    """
    with psycopg.connect(os.environ[DSN_ENVIRONMENT]) as conn:
        yield conn


def insert_edge(connection: Connection) -> int:
    """Append one edge event and return its id.

    Args:
        connection: An open connection.

    Returns:
        The new ``event_id``.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO edgelog.kg_edge_events "
            "(src_node_id, dst_node_id, edge_type, op, weight, source, "
            " event_ts, available_ts, tx_ts) "
            "VALUES (%s, %s, 'supplier', 'assert', 0.5, 'edgar', "
            "        '2026-01-01', '2026-02-15', '2026-02-15') "
            "RETURNING event_id",
            (FIXTURE_SRC, FIXTURE_DST),
        )
        row = cursor.fetchone()
    assert row is not None
    event_id = row[0]
    assert isinstance(event_id, int)
    connection.commit()
    return event_id


def new_hypothesis(cursor: psycopg.Cursor[tuple[object, ...]]) -> object:
    """Insert a research-memory row usable as a queue foreign key.

    Args:
        cursor: An open cursor.

    Returns:
        Its ``memory_id``.
    """
    cursor.execute(
        "INSERT INTO research_memory (kind, statement, valid_from, tx_from) "
        "VALUES ('pattern', '{}'::jsonb, now(), now()) RETURNING memory_id"
    )
    row = cursor.fetchone()
    assert row is not None
    return row[0]


# --- the tables exist, with the shape their records specify ------------------


@live
@pytest.mark.parametrize(
    ("schema", "table", "columns"),
    [
        ("public", "research_memory", 12),
        ("public", "research_queue", 8),
        ("public", "event_impact_database", 7),
        ("public", "knowledge_graph_nodes", 10),
        ("edgelog", "kg_edge_events", 10),
    ],
)
def test_each_ratified_table_exists_with_its_column_count(
    connection: Connection, schema: str, table: str, columns: int
) -> None:
    """Read back from the live database, not from the migration text."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s",
            (schema, table),
        )
        row = cursor.fetchone()

    assert row is not None
    assert row[0] == columns, f"{schema}.{table}: {row[0]} columns, expected {columns}"


# --- ADR-0041: append-only, and the TRUNCATE hole 0007 closed ----------------


@live
def test_an_edge_event_cannot_be_updated(connection: Connection) -> None:
    """A log whose rows were edited cannot answer what the graph once looked like."""
    event_id = insert_edge(connection)

    with (
        pytest.raises(psycopg.errors.RestrictViolation, match="append-only"),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "UPDATE edgelog.kg_edge_events SET weight = 0.9 WHERE event_id = %s",
            (event_id,),
        )
    connection.rollback()


@live
def test_an_edge_event_cannot_be_deleted(connection: Connection) -> None:
    """Edges are asserted and retracted, never deleted."""
    event_id = insert_edge(connection)

    with (
        pytest.raises(psycopg.errors.RestrictViolation, match="append-only"),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "DELETE FROM edgelog.kg_edge_events WHERE event_id = %s", (event_id,)
        )
    connection.rollback()


@live
def test_the_edge_log_cannot_be_truncated(connection: Connection) -> None:
    """The hole migration 0006 shipped, and 0007 closed.

    A row-level trigger does **not** fire on ``TRUNCATE``, so 0006's BEFORE
    UPDATE OR DELETE trigger let the entire log be wiped while reporting the
    table was protected -- the project's most-repeated defect shape
    (``governance.md`` 8.1) arriving in the schema layer. Measured against the
    live database at P12.C U1, not anticipated.
    """
    insert_edge(connection)

    with (
        pytest.raises(psycopg.errors.RestrictViolation, match="TRUNCATE refused"),
        connection.cursor() as cursor,
    ):
        cursor.execute("TRUNCATE edgelog.kg_edge_events")
    connection.rollback()

    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM edgelog.kg_edge_events")
        row = cursor.fetchone()
    assert row is not None
    surviving = row[0]
    assert isinstance(surviving, int)
    assert surviving > 0, "the log was emptied despite the TRUNCATE guard"


@live
def test_an_edge_event_can_still_be_inserted(connection: Connection) -> None:
    """The negative control. A guard that refused every write would be useless."""
    assert insert_edge(connection) > 0


# --- ADR-0041 / architecture.md 20: the look-ahead surface -------------------


@live
def test_available_ts_is_mandatory_and_has_no_default(connection: Connection) -> None:
    """Section 20's surface, closed at the database.

    A default of ``now()`` would make every backfilled row claim it was knowable
    at load time; a default of ``event_ts`` would erase the distinction the
    column exists to carry. Both are silent in every backtest reading the
    projection, which is why the column has no default at all.
    """
    with (
        pytest.raises(psycopg.errors.NotNullViolation, match="available_ts"),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "INSERT INTO edgelog.kg_edge_events "
            "(src_node_id, dst_node_id, edge_type, op, source, "
            " event_ts, tx_ts) "
            "VALUES (%s, %s, 'customer', 'assert', 'edgar', "
            "        '2026-01-01', '2026-01-01')",
            (FIXTURE_SRC, FIXTURE_DST),
        )
    connection.rollback()

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT column_default, is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'edgelog' AND table_name = 'kg_edge_events' "
            "  AND column_name = 'available_ts'"
        )
        row = cursor.fetchone()
    assert row is not None
    assert row[0] is None, f"available_ts has a default ({row[0]!r}); 20 forbids one"
    assert row[1] == "NO"


@live
def test_available_ts_may_precede_event_ts(connection: Connection) -> None:
    """No ordering CHECK, and that is deliberate.

    A scheduled index reconstitution is knowable before it takes effect, so a
    constraint asserting ``available_ts >= event_ts`` would refuse correct data
    while proving nothing about the incorrect kind.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO edgelog.kg_edge_events "
            "(src_node_id, dst_node_id, edge_type, op, source, "
            " event_ts, available_ts, tx_ts) "
            "VALUES (%s, %s, 'indexed_in', 'assert', 'derived', "
            "        '2026-06-01', '2026-05-01', '2026-05-01') "
            "RETURNING event_id",
            (FIXTURE_SRC, FIXTURE_DST),
        )
        row = cursor.fetchone()
    connection.commit()

    assert row is not None


# --- ADR-0037: negative results are first-class ------------------------------


@live
def test_a_retired_strategy_without_a_reason_is_refused(
    connection: Connection,
) -> None:
    """skill.md 22: a retirement with no recorded reason is worse than none.

    It forecloses a line of research while saying nothing about why -- the one
    row that makes the memory actively harmful rather than merely empty.
    """
    with (
        pytest.raises(psycopg.errors.CheckViolation, match="carries_its_reason"),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "INSERT INTO research_memory (kind, statement, valid_from, tx_from) "
            "VALUES ('retired_strategy', '{}'::jsonb, now(), now())"
        )
    connection.rollback()


@live
def test_a_blank_retirement_reason_is_also_refused(connection: Connection) -> None:
    """Whitespace is not a reason. The CHECK trims before testing."""
    with (
        pytest.raises(psycopg.errors.CheckViolation, match="carries_its_reason"),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "INSERT INTO research_memory "
            "(kind, statement, valid_from, tx_from, retired_reason) "
            "VALUES ('retired_strategy', '{}'::jsonb, now(), now(), '   ')"
        )
    connection.rollback()


@live
def test_a_pattern_needs_no_retirement_reason(connection: Connection) -> None:
    """The negative control: the CHECK applies only to the two kinds 22 names."""
    with connection.cursor() as cursor:
        memory_id = new_hypothesis(cursor)
    connection.rollback()

    assert memory_id is not None


@live
def test_an_unknown_kind_is_refused(connection: Connection) -> None:
    """The five kinds are a CHECK, not a comment."""
    with (
        pytest.raises(psycopg.errors.CheckViolation, match="kind_is_known"),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "INSERT INTO research_memory (kind, statement, valid_from, tx_from) "
            "VALUES ('speculation', '{}'::jsonb, now(), now())"
        )
    connection.rollback()


# --- ADR-0038: the anti-forgetting invariant ---------------------------------


@live
def test_a_duplicate_dedup_key_is_refused(connection: Connection) -> None:
    """A hypothesis already falsified cannot re-enter the queue (skill.md 22)."""
    key = f"test-{uuid.uuid4().hex}"

    with connection.cursor() as cursor:
        hypothesis = new_hypothesis(cursor)
        cursor.execute(
            "INSERT INTO research_queue (hypothesis_id, state, priority, "
            " dedup_key, trial_count_budget, created_ts, updated_ts) "
            "VALUES (%s, 'queued', 1, %s, 10, now(), now())",
            (hypothesis, key),
        )

        with pytest.raises(psycopg.errors.UniqueViolation, match="dedup_key"):
            cursor.execute(
                "INSERT INTO research_queue (hypothesis_id, state, priority, "
                " dedup_key, trial_count_budget, created_ts, updated_ts) "
                "VALUES (%s, 'queued', 1, %s, 10, now(), now())",
                (hypothesis, key),
            )
    connection.rollback()


@live
def test_a_distinct_dedup_key_is_accepted(connection: Connection) -> None:
    """The negative control for the test above."""
    with connection.cursor() as cursor:
        hypothesis = new_hypothesis(cursor)
        cursor.execute(
            "INSERT INTO research_queue (hypothesis_id, state, priority, "
            " dedup_key, trial_count_budget, created_ts, updated_ts) "
            "VALUES (%s, 'queued', 1, %s, 10, now(), now()) RETURNING job_id",
            (hypothesis, f"test-{uuid.uuid4().hex}"),
        )
        row = cursor.fetchone()
    connection.rollback()

    assert row is not None


@live
def test_a_trial_budget_of_zero_is_refused(connection: Connection) -> None:
    """A study that may evaluate nothing has no maximum to deflate against."""
    with connection.cursor() as cursor:
        hypothesis = new_hypothesis(cursor)

        with pytest.raises(psycopg.errors.CheckViolation, match="budget_is_positive"):
            cursor.execute(
                "INSERT INTO research_queue (hypothesis_id, state, priority, "
                " dedup_key, trial_count_budget, created_ts, updated_ts) "
                "VALUES (%s, 'queued', 1, %s, 0, now(), now())",
                (hypothesis, f"test-{uuid.uuid4().hex}"),
            )
    connection.rollback()


@live
def test_a_queue_row_needs_a_real_hypothesis(connection: Connection) -> None:
    """ADR-0038's one unambiguous foreign key, asserted at the database."""
    with (
        pytest.raises(psycopg.errors.ForeignKeyViolation, match="hypothesis_id"),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "INSERT INTO research_queue (hypothesis_id, state, priority, "
            " dedup_key, trial_count_budget, created_ts, updated_ts) "
            "VALUES (-1, 'queued', 1, %s, 10, now(), now())",
            (f"test-{uuid.uuid4().hex}",),
        )
    connection.rollback()
