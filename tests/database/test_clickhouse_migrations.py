"""The ClickHouse runner, and the guarantee it is honest about not having.

M3.0's PostgreSQL runner wraps each migration in a transaction, so a failure
leaves nothing applied. **ClickHouse DDL is not transactional and no such
guarantee exists here.** The tests below are mostly about that: the intent
record, the partial-application refusal, and the absence of any rollback.

The live tests each create their **own database** and drop it afterwards. That is
§0.3's fixture rule applied one level up: nothing here creates a domain table,
and nothing here leaves a row in the real ledger — a stuck ``started`` row in the
shared database would make the real runner refuse forever.
"""

from __future__ import annotations

import ast
import os
import sys
import uuid
from pathlib import Path
from typing import Final

import pytest
from _migrations import Migration, MigrationError, discover, verify_unchanged
from migrate_clickhouse import (
    LEDGER,
    MIGRATIONS_DIR,
    PHASE_COMPLETED,
    PHASE_STARTED,
    ClickHouseError,
    Endpoint,
    LedgerState,
    apply,
    endpoint_from_environment,
    ledger_state,
    main,
    refuse_partial,
    run,
    split_statements,
)

#: Set by the container-dependent CI stage and the cold-clone harness. Absent
#: locally unless a developer exports it, which is why these tests skip rather
#: than fail — the same posture as the Postgres, MinIO and Redpanda suites.
URL_ENVIRONMENT: Final = "QRP_CLICKHOUSE_URL"

LIVE_REASON: Final = (
    f"{URL_ENVIRONMENT} is not set; a local ClickHouse is required. Run "
    f"`docker compose up -d clickhouse` and export the URL. Skipped rather than "
    f"retried: a container-dependent test that flakes is a defect, not something "
    f"to paper over (CONTRIBUTING.md 17)."
)

live = pytest.mark.skipif(not os.environ.get(URL_ENVIRONMENT), reason=LIVE_REASON)

#: Credentials for endpoints that are never connected to. Named rather than
#: written inline so a scanner reads a constant instead of a literal secret.
UNUSED: Final = "not-a-credential"


def write(directory: Path, name: str, sql: str) -> Path:
    """Write a migration file.

    Args:
        directory: Where it goes.
        name: The filename.
        sql: Its contents.

    Returns:
        The path.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(sql, encoding="utf-8")
    return path


# --- the shared core is shared, not copied -----------------------------------


def test_both_runners_use_the_same_discovery_and_checksum_code() -> None:
    """T3's requirement, asserted by identity rather than by comment.

    A second runner with the same job and different bugs is the thing the shared
    module exists to prevent. If either runner ever grew its own copy, these
    would stop being the same object.
    """
    import _migrations
    import migrate
    import migrate_clickhouse

    for name in ("discover", "verify_unchanged", "Migration", "MigrationError"):
        assert getattr(migrate, name) is getattr(_migrations, name), name
        assert getattr(migrate_clickhouse, name) is getattr(_migrations, name), name


def test_the_clickhouse_runner_defines_no_second_discovery() -> None:
    """Walked, so a copy added later fails here rather than drifting quietly."""
    tree = ast.parse(
        (Path("scripts") / "migrate_clickhouse.py").read_text(encoding="utf-8")
    )
    defined = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.ClassDef)
    }

    assert not defined & {"discover", "verify_unchanged", "Migration"}


# --- guard: non-vacuous, gap, checksum (shared, exercised here too) ----------


def test_an_empty_clickhouse_migrations_directory_is_refused(tmp_path: Path) -> None:
    """SV-3. A runner that discovers nothing and reports success checked nothing."""
    (tmp_path / "clickhouse").mkdir()

    with pytest.raises(MigrationError, match="no migrations found"):
        discover(tmp_path / "clickhouse")


def test_a_gap_in_the_clickhouse_sequence_is_refused(tmp_path: Path) -> None:
    """SV-3. A gap means a file was lost, renamed or never committed."""
    write(tmp_path, "0001_a.sql", "SELECT 1;")
    write(tmp_path, "0003_c.sql", "SELECT 3;")

    with pytest.raises(MigrationError, match="has a gap"):
        discover(tmp_path)


def test_an_edited_applied_clickhouse_migration_is_refused(tmp_path: Path) -> None:
    """SV-3. The database no longer matches what the ledger records."""
    path = write(tmp_path, "0001_a.sql", "CREATE TABLE a (x UInt8) ENGINE = Memory;")
    original = Migration.load(path)
    path.write_text("CREATE TABLE b (x UInt8) ENGINE = Memory;", encoding="utf-8")
    edited = Migration.load(path)

    with pytest.raises(MigrationError, match="an APPLIED migration has been edited"):
        verify_unchanged([edited], {original.version: original.checksum})


def test_the_real_clickhouse_migration_set_is_not_empty() -> None:
    """The control. A refusal that fires on everything blocks every run."""
    found = discover(MIGRATIONS_DIR)

    assert found
    assert found[0].version == "0001"


# --- guard: partial application ----------------------------------------------


def test_a_started_migration_that_never_completed_is_refused(tmp_path: Path) -> None:
    """SV-3's fourth refusal, offline.

    The runner names what started, names the statements it would have run, and
    tells the operator what to decide. It does **not** roll back.
    """
    path = write(
        tmp_path,
        "0001_two_objects.sql",
        "CREATE TABLE one (x UInt8) ENGINE = Memory;\n"
        "CREATE TABLE two (x UInt8) ENGINE = Memory;\n",
    )
    migration = Migration.load(path)
    state = {
        "0001": LedgerState(
            version="0001", checksum=migration.checksum, phase=PHASE_STARTED
        )
    }

    with pytest.raises(MigrationError) as caught:
        refuse_partial([migration], state)

    message = str(caught.value)
    assert "STARTED a migration and never COMPLETED it" in message
    assert "0001_two_objects.sql" in message
    assert "[1] CREATE TABLE one" in message
    assert "[2] CREATE TABLE two" in message
    assert "it will not" in message
    assert "guess" in message


def test_a_completed_migration_is_not_a_partial_application(tmp_path: Path) -> None:
    """The control: a rule that fired on everything would block every run."""
    path = write(tmp_path, "0001_a.sql", "CREATE TABLE a (x UInt8) ENGINE = Memory;")
    migration = Migration.load(path)
    state = {
        "0001": LedgerState(
            version="0001", checksum=migration.checksum, phase=PHASE_COMPLETED
        )
    }

    refuse_partial([migration], state)


def test_a_started_migration_whose_file_vanished_is_still_refused(
    tmp_path: Path,
) -> None:
    """And says the worse thing: what it attempted cannot even be read."""
    state = {"0007": LedgerState(version="0007", checksum="abc", phase=PHASE_STARTED)}

    with pytest.raises(MigrationError, match="cannot even be read"):
        refuse_partial([], state)


def test_the_ledger_state_knows_completed_from_started() -> None:
    """The property the whole partial-application guard rests on."""
    assert not LedgerState("0001", "abc", PHASE_STARTED).completed
    assert LedgerState("0001", "abc", PHASE_COMPLETED).completed


# --- statement splitting ------------------------------------------------------


def test_statements_split_on_semicolons() -> None:
    """ClickHouse's HTTP handler takes one statement per POST."""
    assert split_statements("SELECT 1; SELECT 2;") == ["SELECT 1", "SELECT 2"]


def test_a_semicolon_inside_a_string_does_not_split() -> None:
    """A comment string in a DDL statement is the ordinary case."""
    assert split_statements("SELECT 'a;b';") == ["SELECT 'a;b'"]


def test_a_semicolon_inside_a_line_comment_does_not_split() -> None:
    """Every migration in this repository opens with a comment block."""
    assert split_statements("-- one; two\nSELECT 1;") == ["SELECT 1"]


def test_a_semicolon_inside_a_block_comment_does_not_split() -> None:
    """The other comment form."""
    assert split_statements("/* one; two */ SELECT 1;") == ["SELECT 1"]


def test_an_escaped_quote_does_not_end_a_string() -> None:
    """Otherwise the rest of the file would be read as SQL."""
    assert split_statements("SELECT 'a\\'; b';") == ["SELECT 'a\\'; b'"]


def test_a_trailing_statement_without_a_semicolon_is_kept() -> None:
    """A missing final semicolon is a style slip, not a dropped statement."""
    assert split_statements("SELECT 1") == ["SELECT 1"]


def test_empty_statements_are_dropped() -> None:
    """A stray semicolon is not an empty statement to send."""
    assert split_statements(";;\nSELECT 1;;\n") == ["SELECT 1"]


def test_the_real_migration_splits_into_exactly_one_statement() -> None:
    """T4 and the *one migration, one object* discipline, measured.

    0001 is the migration whose intent cannot be recorded before it runs. A
    single statement is what makes that asymmetry safe: it either ran or it did
    not, so the case the intent record exists to detect cannot arise.
    """
    migration = discover(MIGRATIONS_DIR)[0]

    assert len(split_statements(migration.sql)) == 1


# --- what the migration set may contain ---------------------------------------


def test_migration_0001_creates_the_ledger_and_nothing_else() -> None:
    """T4. No domain schema in this milestone."""
    sql = (MIGRATIONS_DIR / "0001_schema_migrations.sql").read_text(encoding="utf-8")
    statement = split_statements(sql)[0].upper()

    assert statement.startswith("CREATE TABLE IF NOT EXISTS SCHEMA_MIGRATIONS")
    assert "MERGETREE" in statement


def test_no_clickhouse_migration_creates_a_domain_table() -> None:
    """The four §6.4 ClickHouse tables are unratified records; none may appear."""
    forbidden = (
        "prediction_history",
        "prediction_outcomes",
        "feature_importance_history",
        "model_drift_history",
    )
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        body = path.read_text(encoding="utf-8").lower()
        for statement in split_statements(body):
            named = [name for name in forbidden if name in statement]
            assert not named, (
                f"{path.name} references {named}. Those tables are ADR-0033 to "
                f"ADR-0036, all Proposed and none ratified. M-INFRA.1 builds the "
                f"mechanism, never the schema."
            )


def test_the_runner_issues_no_mutation() -> None:
    """The ledger is append-only by shape, and this is what holds it there.

    ClickHouse cannot enforce append-only — an ``ALTER TABLE … UPDATE`` is
    permitted, merely asynchronous. So the honest guarantee is that the runner
    contains none, asserted over its source rather than claimed in a docstring.
    """
    source = (Path("scripts") / "migrate_clickhouse.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    literals = [
        node.value.upper()
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    statements = [
        text
        for text in literals
        if text.startswith(("INSERT", "SELECT", "ALTER", "UPDATE", "DELETE", "DROP"))
    ]

    assert statements, "no SQL literals found; this check is reading nothing."
    assert not [text for text in statements if text.startswith(("ALTER", "DELETE"))]


def test_the_runner_is_synchronous() -> None:
    """ADR-0012 turned on `qrp/core/ports` holding zero `async def`."""
    tree = ast.parse(
        (Path("scripts") / "migrate_clickhouse.py").read_text(encoding="utf-8")
    )
    coroutines = [
        node.name for node in ast.walk(tree) if isinstance(node, ast.AsyncFunctionDef)
    ]

    assert not coroutines, f"async definitions found: {coroutines}"


def test_the_runner_adds_no_dependency() -> None:
    """§0.4's determination, held in place.

    The transport is ``urllib.request`` from the standard library. That is not
    only cheaper than a client library — it keeps the runner inside the
    ``refuse_network`` chokepoint, whose own docstring warns that a dependency
    bringing its own transport would evade it.
    """
    tree = ast.parse(
        (Path("scripts") / "migrate_clickhouse.py").read_text(encoding="utf-8")
    )
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])

    assert "urllib" in imported
    assert not imported & {"clickhouse_connect", "clickhouse_driver", "requests"}


# --- the endpoint --------------------------------------------------------------


def test_a_non_http_endpoint_is_refused() -> None:
    """A scheme urlopen would open, applying nothing and reporting success."""
    with pytest.raises(ClickHouseError, match="not an HTTP endpoint"):
        Endpoint(url="file:///etc/passwd", user="unused", password=UNUSED, database="d")


def test_an_https_endpoint_is_accepted() -> None:
    """The control: a rule refusing everything would refuse a real deployment."""
    assert Endpoint(
        url="https://clickhouse.internal:8443",
        user="unused",
        password=UNUSED,
        database="d",
    ).url.startswith("https://")


def test_missing_environment_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """A migration applied to the wrong database is not undone by re-running it."""
    for name in ("CLICKHOUSE_USER", "CLICKHOUSE_PASSWORD", "CLICKHOUSE_DB"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(MigrationError, match="environment variables are unset"):
        endpoint_from_environment("http://localhost:8123")


def test_an_unreachable_server_is_reported_not_swallowed() -> None:
    """Exit status 2 exists so an outage is not read as a refusal."""
    endpoint = Endpoint(
        url="http://127.0.0.1:1", user="unused", password=UNUSED, database="d"
    )

    with pytest.raises(ClickHouseError, match="could not reach ClickHouse"):
        endpoint.execute("SELECT 1")


# --- the apply path, against a real container ---------------------------------


def scratch(base: Endpoint) -> Endpoint:
    """Return an endpoint on a fresh database this test owns.

    Args:
        base: An endpoint on the configured database.

    Returns:
        An endpoint on a new database, which the caller must drop.
    """
    name = f"qrp_migrate_test_{uuid.uuid4().hex[:12]}"
    base.execute(f"CREATE DATABASE {name}")
    return Endpoint(url=base.url, user=base.user, password=base.password, database=name)


@pytest.fixture
def isolated() -> object:
    """Yield an endpoint on a database created and dropped for one test.

    Returns:
        A generator yielding the endpoint.
    """
    base = endpoint_from_environment(os.environ[URL_ENVIRONMENT])
    endpoint = scratch(base)
    try:
        yield endpoint
    finally:
        base.execute(f"DROP DATABASE IF EXISTS {endpoint.database}")


@live
def test_the_runner_applies_and_is_idempotent(isolated: Endpoint) -> None:
    """SV-2 against a real server: the second run applies nothing."""
    first = run(isolated)
    rows_after_first = isolated.execute(f"SELECT count() FROM {LEDGER}")

    second = run(isolated)
    rows_after_second = isolated.execute(f"SELECT count() FROM {LEDGER}")

    assert first == 1
    assert second == 0
    assert rows_after_first == rows_after_second == "2"


@live
def test_the_ledger_records_intent_before_completion(isolated: Endpoint) -> None:
    """Two rows per migration, and the phases in order."""
    run(isolated)

    phases = isolated.execute(
        f"SELECT phase_name FROM {LEDGER} ORDER BY phase FORMAT TSV"
    )

    assert phases.split("\n") == ["started", "completed"]


@live
def test_the_ledger_read_survives_an_unmerged_table(isolated: Endpoint) -> None:
    """``max(phase)`` is an aggregation, not a merge.

    A ReplacingMergeTree would give the right answer only after a merge nobody
    scheduled. This asserts the read is correct with both rows still present,
    which is the state immediately after applying.
    """
    run(isolated)

    state = ledger_state(isolated)

    assert set(state) == {"0001"}
    assert state["0001"].completed
    assert isolated.execute(f"SELECT count() FROM {LEDGER}") == "2"


@live
def test_a_partially_applied_migration_is_refused_on_the_next_run(
    isolated: Endpoint, tmp_path: Path
) -> None:
    """SV-3's fourth refusal, against a real server.

    A fixture migration creates one object and then fails. ClickHouse leaves the
    first object behind — there is no rollback — so the next run finds a
    ``started`` with no ``completed`` and refuses, naming what it found.

    The fixture table lives in a database this test created and drops, so
    nothing here creates a domain table and nothing survives the test.
    """
    write(
        tmp_path,
        "0001_schema_migrations.sql",
        (MIGRATIONS_DIR / "0001_schema_migrations.sql").read_text(encoding="utf-8"),
    )
    write(
        tmp_path,
        "0002_fixture_then_failure.sql",
        "CREATE TABLE fixture_first (x UInt8) ENGINE = Memory;\n"
        "CREATE TABLE fixture_second (x NoSuchType) ENGINE = Memory;\n",
    )

    with pytest.raises(ClickHouseError):
        run(isolated, tmp_path)

    # ClickHouse is not transactional: the first object is still there.
    survived = isolated.execute(
        "SELECT count() FROM system.tables "
        "WHERE database = currentDatabase() AND name = 'fixture_first'"
    )
    assert survived == "1"

    with pytest.raises(MigrationError) as caught:
        run(isolated, tmp_path)

    message = str(caught.value)
    assert "0002: recorded as STARTED, never COMPLETED" in message
    assert "0002_fixture_then_failure.sql" in message
    assert "[1] CREATE TABLE fixture_first" in message
    assert "[2] CREATE TABLE fixture_second" in message
    assert "NOT transactional" in message


@live
def test_a_completed_run_leaves_no_partial_state(isolated: Endpoint) -> None:
    """The control: the refusal above must not fire on a clean database."""
    run(isolated)

    assert not [
        entry for entry in ledger_state(isolated).values() if not entry.completed
    ]


@live
def test_applying_the_real_set_creates_only_the_ledger(isolated: Endpoint) -> None:
    """T4, measured against the server rather than read from the file."""
    run(isolated)

    tables = isolated.execute(
        "SELECT name FROM system.tables WHERE database = currentDatabase() "
        "ORDER BY name FORMAT TSV"
    )

    assert tables == LEDGER


@live
def test_the_bootstrap_migration_still_records_both_phases(
    isolated: Endpoint,
) -> None:
    """0001 cannot record intent first, but it records both phases.

    The asymmetry is that the ``started`` row is written *after* the table
    exists rather than before. It is still written, so a reader of the ledger
    sees the same two rows for every migration.
    """
    apply(isolated, discover(MIGRATIONS_DIR)[0], bootstrap=True)

    phases = isolated.execute(
        f"SELECT phase_name FROM {LEDGER} ORDER BY phase FORMAT TSV"
    )

    assert phases.split("\n") == ["started", "completed"]


# --- main(), offline ----------------------------------------------------------


def test_main_refuses_when_the_environment_is_unset(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exit 1 is a guard refusing, and it names what is missing.

    Args:
        monkeypatch: Clears the environment and the argv.
        capsys: Captures the refusal.
    """
    for name in ("CLICKHOUSE_USER", "CLICKHOUSE_PASSWORD", "CLICKHOUSE_DB"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, "argv", ["migrate_clickhouse.py"])

    status = main()
    stderr = capsys.readouterr().err

    assert status == 1
    assert "REFUSED" in stderr
    assert "environment variables are unset" in stderr


def test_main_reports_an_unreachable_server_as_status_two(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exit 2 exists so an outage is not read as a refusal.

    Args:
        monkeypatch: Sets a configured but unreachable endpoint.
        capsys: Captures the message.
    """
    monkeypatch.setenv("CLICKHOUSE_USER", "unused")
    monkeypatch.setenv("CLICKHOUSE_PASSWORD", UNUSED)
    monkeypatch.setenv("CLICKHOUSE_DB", "unused")
    monkeypatch.setattr(
        sys, "argv", ["migrate_clickhouse.py", "--url", "http://127.0.0.1:1"]
    )

    status = main()

    assert status == 2
    assert "could not reach ClickHouse" in capsys.readouterr().err


def test_main_refuses_an_empty_migration_set(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """And refuses BEFORE reaching for the server, so an outage cannot mask it.

    Args:
        monkeypatch: Points the runner at an empty directory.
        capsys: Captures the refusal.
        tmp_path: The empty directory.
    """
    monkeypatch.setenv("CLICKHOUSE_USER", "unused")
    monkeypatch.setenv("CLICKHOUSE_PASSWORD", UNUSED)
    monkeypatch.setenv("CLICKHOUSE_DB", "unused")
    monkeypatch.setattr("migrate_clickhouse.MIGRATIONS_DIR", tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["migrate_clickhouse.py", "--url", "http://127.0.0.1:1"]
    )

    status = main()
    stderr = capsys.readouterr().err

    assert status == 1
    assert "no migrations found" in stderr


def test_a_dry_run_applies_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Reporting what would be applied must not reach the server at all.

    Args:
        monkeypatch: Points the runner at a fixture directory.
        tmp_path: Holds the fixture migration.
    """
    write(tmp_path, "0001_a.sql", "CREATE TABLE a (x UInt8) ENGINE = Memory;")

    class Unreachable(Endpoint):
        """An endpoint that fails if the dry run touches it."""

        def execute(self, statement: str, **params: str) -> str:
            """Refuse every call.

            Args:
                statement: Ignored.
                **params: Ignored.

            Raises:
                AssertionError: Always.
            """
            raise AssertionError(f"a dry run reached the server: {statement!r}")

    monkeypatch.setattr("migrate_clickhouse.ledger_state", lambda _: {})
    pending = run(
        Unreachable(
            url="http://127.0.0.1:1",
            user="unused",
            password=UNUSED,
            database="unused",
        ),
        tmp_path,
        dry_run=True,
    )

    assert pending == 1
