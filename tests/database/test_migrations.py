"""The migration runner's four guards, each observed to fire.

ADR-0012 ratified versioned SQL scripts plus a ``schema_version`` ledger and
rejected a SQL toolkit. The runner is correspondingly small, which means its
correctness rests entirely on four refusals — and `governance.md` §8.1 says a
guard that has never been observed to fail is not a guard.

**Discovery, sequencing and checksum logic is tested offline** against scratch
directories: it is pure and needs no database. Only the apply path needs
Postgres, and those tests **skip loudly** when Docker is down, matching the three
existing container-dependent suites rather than flaking.

Assertions inspect structure, never source text. `CLAUDE.md` records why: a test
whose assertion string contains the token it asserts absent cannot pass, and this
project has made that mistake three times.
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

import psycopg
import pytest
from _migrations import Migration, MigrationError, discover, verify_unchanged
from check_tier_gating import parse_status
from migrate import LEDGER, MIGRATIONS_DIR, applied_versions, main, run

#: Set by the container-dependent CI stage and the cold-clone harness. Absent
#: locally unless a developer exports it, which is why these tests skip rather
#: than fail — the same posture as the MinIO and Redpanda suites.
DSN_ENVIRONMENT = "QRP_POSTGRES_DSN"

#: Where ratifying records live.
ADR_DIR = Path(__file__).resolve().parents[2] / "docs" / "adr"


def _write(directory: Path, name: str, body: str = "SELECT 1;\n") -> Path:
    """Write a scratch migration.

    Args:
        directory: Scratch migrations directory.
        name: Filename.
        body: SQL contents.

    Returns:
        The written path.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(body, encoding="utf-8")
    return path


# --- guard 1: non-vacuous ---------------------------------------------------


def test_an_empty_migrations_directory_is_refused(tmp_path: Path) -> None:
    """A runner that discovers nothing must not report success.

    M-GATE.2 found both dormant guards scanning real files and examining zero
    candidates — green having checked nothing. A runner reporting "nothing to
    apply" over an empty directory is the identical shape, and reads exactly like
    a successful run.

    Args:
        tmp_path: Scratch tree.
    """
    empty = tmp_path / "migrations"
    empty.mkdir()

    with pytest.raises(MigrationError, match="vacuously"):
        discover(empty)


def test_a_missing_migrations_directory_is_refused(tmp_path: Path) -> None:
    """Absent and empty are different failures and both are failures.

    Args:
        tmp_path: Scratch tree.
    """
    with pytest.raises(MigrationError, match="does not exist"):
        discover(tmp_path / "nowhere")


def test_the_real_migration_set_is_not_empty() -> None:
    """The control. A refusal that fires on everything blocks every run.

    ``discover`` takes its directory explicitly since M-INFRA.1 moved it into
    ``scripts/_migrations.py``: the shared core serves two stores, and a default
    pointing at either one's directory would be wrong for the other.
    """
    found = discover(MIGRATIONS_DIR)

    assert found
    assert found[0].version == "0001"


# --- guard 2: gap-refusing ---------------------------------------------------


def test_a_gap_in_the_sequence_is_refused(tmp_path: Path) -> None:
    """0003 with no 0002 means a file was lost, renamed or never committed.

    Args:
        tmp_path: Scratch tree.
    """
    directory = tmp_path / "migrations"
    _write(directory, "0001_first.sql")
    _write(directory, "0003_third.sql")

    with pytest.raises(MigrationError, match="gap"):
        discover(directory)


def test_a_sequence_not_starting_at_one_is_refused(tmp_path: Path) -> None:
    """Starting at 0002 is a gap at the front, which is still a gap.

    Args:
        tmp_path: Scratch tree.
    """
    directory = tmp_path / "migrations"
    _write(directory, "0002_second.sql")

    with pytest.raises(MigrationError, match="gap"):
        discover(directory)


def test_a_gapless_sequence_is_accepted(tmp_path: Path) -> None:
    """The control.

    Args:
        tmp_path: Scratch tree.
    """
    directory = tmp_path / "migrations"
    for index, name in enumerate(("first", "second", "third"), start=1):
        _write(directory, f"{index:04d}_{name}.sql")

    assert [m.version for m in discover(directory)] == ["0001", "0002", "0003"]


def test_a_file_without_a_version_is_refused(tmp_path: Path) -> None:
    """A file with no number has no place in an ordered sequence.

    Args:
        tmp_path: Scratch tree.
    """
    directory = tmp_path / "migrations"
    _write(directory, "0001_first.sql")
    _write(directory, "rollback.sql")

    with pytest.raises(MigrationError, match="not a migration filename"):
        discover(directory)


# --- guard 3: immutable once applied ----------------------------------------


def test_an_edited_applied_migration_is_refused(tmp_path: Path) -> None:
    """The database no longer matches what the ledger records.

    Args:
        tmp_path: Scratch tree.
    """
    directory = tmp_path / "migrations"
    _write(directory, "0001_first.sql", "SELECT 1;\n")
    migrations = discover(directory)

    stale = {"0001": hashlib.sha256(b"something else").hexdigest()}

    with pytest.raises(MigrationError, match="APPLIED migration has been edited"):
        verify_unchanged(migrations, stale)


def test_an_unchanged_applied_migration_passes(tmp_path: Path) -> None:
    """The control. A checksum check that fails on everything blocks every run.

    Args:
        tmp_path: Scratch tree.
    """
    directory = tmp_path / "migrations"
    _write(directory, "0001_first.sql", "SELECT 1;\n")
    migrations = discover(directory)

    verify_unchanged(migrations, {"0001": migrations[0].checksum})


def test_an_unapplied_migration_is_not_checksum_checked(tmp_path: Path) -> None:
    """A migration absent from the ledger has no recorded checksum to differ from.

    Args:
        tmp_path: Scratch tree.
    """
    directory = tmp_path / "migrations"
    _write(directory, "0001_first.sql")

    verify_unchanged(discover(directory), {})


def test_the_checksum_is_of_the_file_as_applied(tmp_path: Path) -> None:
    """One byte changes the hash, which is what makes the guard sharp.

    Args:
        tmp_path: Scratch tree.
    """
    directory = tmp_path / "migrations"
    first = Migration.load(_write(directory, "0001_first.sql", "SELECT 1;\n"))
    second = Migration.load(_write(directory, "0001_first.sql", "SELECT 1;\n\n"))

    assert first.checksum != second.checksum


# --- structural properties of the migration set ------------------------------


def test_migration_0001_creates_the_ledger_and_both_extensions() -> None:
    """ADR-0012's ledger and ADR-0017's two extensions, and nothing else.

    Checked by parsing the statements rather than grepping prose, so a mention in
    a comment neither satisfies nor trips this.
    """
    sql = (MIGRATIONS_DIR / "0001_schema_version_and_extensions.sql").read_text(
        encoding="utf-8"
    )
    creates = [
        " ".join(line.split()).upper()
        for line in sql.splitlines()
        if not line.strip().startswith("--")
        and line.strip().upper().startswith(("CREATE TABLE", "CREATE EXTENSION"))
    ]

    assert len(creates) == 3, f"expected the ledger and two extensions, got {creates}"

    assert any("SCHEMA_VERSION" in s for s in creates)
    assert any("VECTOR" in s for s in creates)
    assert any("AGE" in s for s in creates)


#: Every table any migration may create, mapped to the ADR that ratifies it.
#: ``schema_version`` is Tier-3-safe because ADR-0012 named it; the six added at
#: P12.C U1 are safe because ADR-0042 recorded the Founder ratifying them;
#: ``trial_ledger`` is safe because ADR-0046 was ratified 2026-08-31, AFTER
#: this guard refused it while that record still read ``Proposed``. The map
#: entry was added only once ``parse_status`` returned ``accepted`` -- the
#: order the assertion message below demands, and the reason M-LEDGER.1
#: stopped at U1 rather than landing the table beside an unratified record.
#:
#: This map is the whole guard. A migration creating a table absent from it fails,
#: and so does one whose ADR is not actually `Accepted` -- read from the record's
#: header by the SAME parser scripts/check_tier_gating.py uses, so the two cannot
#: disagree about what ratified means.
RATIFYING_ADRS = {
    "SCHEMA_VERSION": "0012-postgres-driver-and-migrations.md",
    "RESEARCH_MEMORY": "0037-research-memory-schema.md",
    "RESEARCH_QUEUE": "0038-research-queue-schema.md",
    "EVENT_IMPACT_DATABASE": "0039-event-impact-database-schema.md",
    "KNOWLEDGE_GRAPH_NODES": "0040-knowledge-graph-nodes-schema.md",
    "EDGELOG.KG_EDGE_EVENTS": "0041-knowledge-graph-edge-log-schema.md",
    "TRIAL_LEDGER": "0046-trial-ledger-schema.md",
}

#: The four ClickHouse schemas of the M12.B U3 batch. Filed, NOT ratified -- the
#: P12.C sitting decided the PostgreSQL half only. Named here so a migration
#: creating one fails on the name rather than on the map lookup, with a message
#: that says which record is still open.
UNRATIFIED_TABLES = (
    "PREDICTION_HISTORY",
    "PREDICTION_OUTCOMES",
    "FEATURE_IMPORTANCE_HISTORY",
    "MODEL_DRIFT_HISTORY",
)


def created_tables() -> list[str]:
    """Return every table name the migration set creates, upper-cased.

    Returns:
        Names in file order, schema-qualified where the SQL qualifies them.
    """
    names: list[str] = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = " ".join(line.strip().upper().split())
            if not stripped.startswith("CREATE TABLE"):
                continue
            remainder = stripped[len("CREATE TABLE") :].strip()
            for prefix in ("IF NOT EXISTS",):
                if remainder.startswith(prefix):
                    remainder = remainder[len(prefix) :].strip()
            names.append(remainder.split("(")[0].strip())
    return names


def test_every_table_a_migration_creates_is_named_in_a_ratified_adr() -> None:
    """`governance.md` §4.2: any stored-data schema is Tier 3, regardless of LOC.

    Until P12.C this asserted that NO domain table existed, because none was
    named in a ratified record. Six now are — ADR-0042 records the Founder
    ratifying 0032 and 0037 to 0041 on 2026-08-27 — so the guard is not that no
    table exists but that **no table exists without a signature**.

    That is strictly more than the old assertion checked: it now verifies the
    ratifying record is present AND its header actually reads ``Accepted``, so a
    table cannot be added beside a `Proposed` record, and a record that regressed
    to `Proposed` would fail here rather than pass silently.
    """
    created = created_tables()

    assert created, (
        "no CREATE TABLE found in any migration. A guard over an empty scope "
        "passes vacuously — it reports green having checked nothing."
    )

    unmapped = [name for name in created if name not in RATIFYING_ADRS]
    assert not unmapped, (
        f"these migrations create tables named in no ratified ADR: {unmapped}. "
        f"governance.md 4.2 makes any stored-data schema Tier 3 regardless of "
        f"line count, because durable data is the one-way door. Add the record, "
        f"get it ratified, then add it to RATIFYING_ADRS — in that order."
    )

    unratified = []
    for name in created:
        record = ADR_DIR / RATIFYING_ADRS[name]
        if not record.exists():
            unratified.append(f"{name}: {record.name} is not on disk")
            continue
        status = parse_status(record.read_text(encoding="utf-8"))
        if status != "accepted":
            unratified.append(f"{name}: {record.name} reads {status!r}, not 'accepted'")

    assert not unratified, (
        f"a migration creates a table whose record is not ratified: {unratified}. "
        f"governance.md 7.2: a Tier 3-4 record requires Founder ratification "
        f"BEFORE code depends on it. Landing the table beside a Proposed record "
        f"would make the ratification retroactive."
    )


def test_no_migration_creates_an_unratified_clickhouse_table() -> None:
    """The four schemas the P12.C sitting did NOT decide.

    ADRs 0033 to 0036 remain `Proposed`. This is the negative half of the guard
    above: it names them explicitly, so a migration that created one fails with
    the record number rather than with a generic map miss.
    """
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        upper = path.read_text(encoding="utf-8").upper()
        for table in UNRATIFIED_TABLES:
            assert f"CREATE TABLE IF NOT EXISTS {table}" not in upper, (
                f"{path.name} creates {table}, whose record (one of ADR-0033 to "
                f"ADR-0036) is still Proposed."
            )


def test_the_guard_rejects_a_table_with_no_ratified_record() -> None:
    """Observe it firing, rather than trusting that it would.

    The check is the set difference in
    :func:`test_every_table_a_migration_creates_is_named_in_a_ratified_adr`;
    this exercises that same expression against a planted name.
    """
    planted = [*created_tables(), "SOME_UNRATIFIED_TABLE"]

    assert [name for name in planted if name not in RATIFYING_ADRS] == [
        "SOME_UNRATIFIED_TABLE"
    ]


def test_the_runner_uses_no_sql_toolkit() -> None:
    """ADR-0012 rejected one. Verified by imports, not by source text.

    Inspecting the module's actual imports rather than grepping for a name is the
    `CLAUDE.md` lesson: a test whose assertion string contains the token it
    asserts absent cannot pass.
    """
    import ast

    tree = ast.parse((Path("scripts") / "migrate.py").read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])

    toolkits = {"sqlalchemy", "alembic", "yoyo", "django", "peewee", "asyncpg"}

    assert not (imported & toolkits), (
        f"the runner imports {sorted(imported & toolkits)}. ADR-0012 rejected a "
        f"SQL toolkit; reintroducing one under another name contradicts a "
        f"ratified decision."
    )
    assert "psycopg" in imported


def test_the_runner_is_synchronous() -> None:
    """ADR-0012 turned on there being zero ``async def`` in the port surface.

    This script must not create the first. Checked over the AST.
    """
    import ast

    tree = ast.parse((Path("scripts") / "migrate.py").read_text(encoding="utf-8"))
    coroutines = [
        node.name for node in ast.walk(tree) if isinstance(node, ast.AsyncFunctionDef)
    ]

    assert not coroutines, f"async definitions found: {coroutines}"


# --- the apply path, against a real container --------------------------------

pytestmark_reason = (
    f"{DSN_ENVIRONMENT} is not set; a local Postgres is required. Run "
    f"`docker compose up -d postgres` and export the DSN. Skipped rather than "
    f"retried: a container-dependent test that flakes is a defect, not something "
    f"to paper over (contributing.md 17)."
)


@pytest.mark.skipif(not os.environ.get(DSN_ENVIRONMENT), reason=pytestmark_reason)
def test_the_runner_is_idempotent_against_a_real_database() -> None:
    """A second run applies nothing, and the ledger gains no row."""
    dsn = os.environ[DSN_ENVIRONMENT]

    first = run(dsn)
    with psycopg.connect(dsn) as connection:
        after_first = len(applied_versions(connection))

    second = run(dsn)
    with psycopg.connect(dsn) as connection:
        after_second = len(applied_versions(connection))

    assert second == 0, "a second run applied something; the runner is not idempotent"
    assert after_first == after_second
    assert first >= 0


@pytest.mark.skipif(not os.environ.get(DSN_ENVIRONMENT), reason=pytestmark_reason)
def test_both_extensions_are_installed() -> None:
    """ADR-0017's image, verified through the driver rather than by `docker exec`."""
    dsn = os.environ[DSN_ENVIRONMENT]

    run(dsn)
    with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT extname, extversion FROM pg_extension "
            "WHERE extname IN ('age', 'vector') ORDER BY extname"
        )
        installed = {str(name): str(version) for name, version in cursor.fetchall()}

    assert set(installed) == {"age", "vector"}


@pytest.mark.skipif(not os.environ.get(DSN_ENVIRONMENT), reason=pytestmark_reason)
def test_the_ledger_records_a_checksum_and_a_timestamp() -> None:
    """Append-only in spirit: applying inserts, and the row carries its evidence."""
    dsn = os.environ[DSN_ENVIRONMENT]

    run(dsn)
    with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
        cursor.execute(
            f"SELECT version, checksum, applied_at FROM {LEDGER} ORDER BY version"
        )
        rows = cursor.fetchall()

    assert rows
    for version, checksum, applied_at in rows:
        assert len(str(checksum)) == 64
        assert applied_at is not None
        assert str(version).isdigit()


# --- main(), offline ----------------------------------------------------------
#
# M-INFRA.1 moved discovery, the gap check, the vacuity refusal and the checksum
# rule into scripts/_migrations.py, so this module is now the PostgreSQL half
# only: the ledger read, the apply step and main(). These cover main()'s refusal
# paths, which need no container -- the floor must not depend on whether a
# daemon happened to be running.


def test_main_refuses_without_a_dsn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A migration run against the wrong database is not undone by re-running it.

    Args:
        monkeypatch: Clears the environment and the argv.
        capsys: Captures the refusal.
    """
    monkeypatch.delenv(DSN_ENVIRONMENT, raising=False)
    monkeypatch.setattr(sys, "argv", ["migrate.py"])

    status = main()

    assert status == 2
    assert "Refusing to guess a connection string" in capsys.readouterr().err


def test_main_reports_an_unreachable_database_as_status_two(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exit 2 exists so an outage is not read as a refusal.

    Args:
        monkeypatch: Sets the argv.
        capsys: Captures the message.
    """
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "migrate.py",
            "--dsn",
            # connect_timeout is not decoration: without it a black-holed port
            # makes this test take minutes, and a slow test gets skipped.
            "postgresql://nobody@127.0.0.1:1/nothing?connect_timeout=1",
        ],
    )

    status = main()

    assert status == 2
    assert "could not reach the database" in capsys.readouterr().err


def test_main_reports_a_refused_guard_as_status_one(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Exit 1 is a guard refusing, which is a different thing from an outage.

    Args:
        monkeypatch: Points the runner at an empty directory.
        capsys: Captures the refusal.
        tmp_path: The empty directory.
    """
    monkeypatch.setattr("migrate.MIGRATIONS_DIR", tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        ["migrate.py", "--dsn", "postgresql://nobody@127.0.0.1:1/nothing"],
    )

    status = main()

    # One read: capsys drains its buffer, so a second call returns nothing and
    # a second assertion against it would pass vacuously.
    stderr = capsys.readouterr().err

    assert status == 1
    assert "REFUSED" in stderr
    assert "no migrations found" in stderr
