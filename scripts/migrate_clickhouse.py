"""Apply versioned ClickHouse migrations, honestly about what ClickHouse cannot do.

M3.0 built :mod:`scripts.migrate` for PostgreSQL under ADR-0012's ratified
pattern — *versioned SQL scripts plus a version table, applied by a small
deterministic runner, no toolkit*. This applies that same pattern to the second
store, sharing :mod:`scripts._migrations` rather than reimplementing it.

**No driver, and that is a decision rather than an accident.** ClickHouse's HTTP
interface takes a statement as a POST body, and ``urllib.request`` is in the
standard library — so the runner adds no dependency at all. It also keeps the
runner *inside* the guard the suite already has: ``tests/conftest.py``'s
``refuse_network`` intercepts ``urllib.request.urlopen`` and permits loopback by
name, and its own docstring warns that *"a future dependency bringing its own
transport would not be caught here"*. A ClickHouse client library would be
exactly that blind spot. The stdlib is not.

What ClickHouse cannot offer, and what this does instead
-----------------------------------------------------------

**ClickHouse DDL is not transactional.** :mod:`scripts.migrate` wraps each
migration in ``BEGIN … COMMIT``, so a failure leaves nothing applied. There is no
equivalent here. A migration that creates two objects and fails on the second
leaves the first behind, and re-running it fails differently — on the object that
already exists.

Three consequences, all deliberate:

1. **Intent is recorded before the work starts.** Every migration writes a
   ``started`` row, applies its statements, then writes a ``completed`` row. A
   crash between them leaves a ``started`` with no ``completed``, which is
   distinguishable from a migration that never began.
2. **The next run refuses a partial application** and says what it found. It does
   **not** roll back. ClickHouse cannot offer a rollback, and a runner that
   pretended to would be worse than one that stops — this is P9.1's
   reconciliation rule at a different boundary: *neither side is silently
   trusted, and the report says why*.
3. **One migration, one object.** Not a style preference — it is the only
   discipline under which a partial application cannot happen, because a
   single-statement migration either ran or did not.

The ledger is append-only without an append-only mechanism
-------------------------------------------------------------

`architecture.md` §6.3 makes audit tables append-only. PostgreSQL enforces that
by convention plus a runner that issues no ``UPDATE``; ClickHouse cannot enforce
it either, and its ``ALTER TABLE … UPDATE`` mutations are asynchronous rewrites
rather than row edits.

So the ledger is append-only **by shape**: state is carried in a ``phase``
column, and the current state of a version is ``max(phase)`` over its rows. Two
inserts, never an update, and the read is a pure aggregation that does not depend
on background merges having run — which is why the table is a plain ``MergeTree``
and not a ``ReplacingMergeTree``.

Whether that can be *enforced* rather than merely observed is answered in
``docs/clickhouse_migrations.md``: it cannot, on this engine, and the honest
statement is that the runner issues no mutation and a test asserts it contains
none.

The bootstrap asymmetry, stated rather than hidden
-----------------------------------------------------

Migration ``0001`` creates the ledger. Its intent therefore **cannot** be
recorded before it runs, because there is nowhere to record it. That asymmetry is
unavoidable, and it is the second reason 0001 creates the ledger and nothing
else: a lone ``CREATE TABLE IF NOT EXISTS`` cannot be partially applied.

Usage:
    uv run python scripts/migrate_clickhouse.py [--url http://...] [--dry-run]

Exit status:
    0  every migration is applied, or was already.
    1  a guard refused — gap, checksum mismatch, empty set, or a partial
       application.
    2  the server could not be reached.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from _migrations import (
    REPO_ROOT,
    Migration,
    MigrationError,
    discover,
    verify_unchanged,
)

MIGRATIONS_DIR: Final = REPO_ROOT / "migrations" / "clickhouse"

#: The ledger. Created by 0001 itself, which is why the runner tolerates its
#: absence on the very first run and never afterwards.
LEDGER: Final = "schema_migrations"

#: Phase values. Ordered, so ``max(phase)`` per version is the current state and
#: no timestamp comparison is needed — two rows written inside the same
#: millisecond still order correctly.
PHASE_STARTED: Final = 0
PHASE_COMPLETED: Final = 1

#: How long a single statement may take before the runner gives up. DDL on an
#: empty table is instant; a value this large exists so a busy server is not
#: mistaken for an unreachable one.
TIMEOUT_SECONDS: Final = 30

logger: Final = logging.getLogger("qrp.migrate_clickhouse")


class ClickHouseError(RuntimeError):
    """The server could not be reached, or rejected a statement."""


@dataclass(frozen=True, slots=True)
class Endpoint:
    """Where and as whom to talk to ClickHouse.

    Attributes:
        url: The HTTP base, e.g. ``http://localhost:8123``.
        user: The user.
        password: Its password.
        database: The database statements run against.
    """

    url: str
    user: str
    password: str
    database: str

    def __post_init__(self) -> None:
        """Refuse a URL that is not an HTTP one.

        The scheme is checked rather than assumed: ``urllib.request.urlopen``
        will happily open ``file:`` and any registered custom scheme, and a
        migration runner that read a local file instead of reaching a server
        would report success having applied nothing.

        Raises:
            ClickHouseError: If the scheme is not ``http`` or ``https``.
        """
        scheme = urllib.parse.urlsplit(self.url).scheme
        if scheme not in {"http", "https"}:
            raise ClickHouseError(
                f"{self.url!r} is not an HTTP endpoint (scheme {scheme!r}). "
                f"urlopen accepts file: and custom schemes, and a runner that "
                f"opened one would report success having applied nothing."
            )

    def execute(self, statement: str, **params: str) -> str:
        """Run one statement and return the response body.

        **One statement per request.** ClickHouse's HTTP handler executes a
        single statement per POST, which is why :func:`split_statements` exists
        and why the *one migration, one object* discipline is the transport's
        preference as well as this runner's.

        Args:
            statement: The SQL. May reference ``{name:Type}`` placeholders.
            **params: Values for those placeholders, bound by the server rather
                than interpolated here. The ledger writes runner-controlled
                values only, but binding them is still the right shape: a
                checksum is a hex string today and an interpolated value is one
                refactor from being something else.

        Returns:
            The response body, stripped.

        Raises:
            ClickHouseError: If the server is unreachable or rejects it.
        """
        query = urllib.parse.urlencode(
            {
                "user": self.user,
                "password": self.password,
                "database": self.database,
                **{f"param_{name}": value for name, value in params.items()},
            }
        )
        request = urllib.request.Request(
            f"{self.url}/?{query}",
            data=statement.encode("utf-8"),
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                body: str = response.read().decode("utf-8")
                return body.strip()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace").strip()
            raise ClickHouseError(
                f"ClickHouse rejected a statement (HTTP {exc.code}):\n{detail}"
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ClickHouseError(
                f"could not reach ClickHouse at {self.url}: {exc}"
            ) from exc


def split_statements(sql: str) -> list[str]:
    """Split a migration into the statements the HTTP interface takes one at a time.

    Respects single-quoted strings, ``--`` line comments and ``/* */`` block
    comments, so a semicolon inside any of them does not split a statement.

    **What it does not handle**, stated rather than discovered: nested block
    comments, and backtick- or double-quoted identifiers containing a semicolon.
    Neither appears in this repository's migrations, and a migration needing one
    should be split into two files — which the *one migration, one object*
    discipline asks for anyway.

    Args:
        sql: A migration's contents.

    Returns:
        The statements, comments stripped, in order, with empties dropped.
    """
    statements: list[str] = []
    current: list[str] = []
    index = 0
    in_string = False
    while index < len(sql):
        char = sql[index]
        if in_string:
            current.append(char)
            if char == "\\" and index + 1 < len(sql):
                current.append(sql[index + 1])
                index += 2
                continue
            if char == "'":
                in_string = False
            index += 1
            continue
        if char == "'":
            in_string = True
            current.append(char)
            index += 1
            continue
        if sql.startswith("--", index):
            end = sql.find("\n", index)
            index = len(sql) if end == -1 else end
            continue
        if sql.startswith("/*", index):
            end = sql.find("*/", index + 2)
            index = len(sql) if end == -1 else end + 2
            continue
        if char == ";":
            statements.append("".join(current).strip())
            current = []
            index += 1
            continue
        current.append(char)
        index += 1
    statements.append("".join(current).strip())
    return [statement for statement in statements if statement]


@dataclass(frozen=True, slots=True)
class LedgerState:
    """What the ledger says about one version.

    Attributes:
        version: The four-digit version.
        checksum: The checksum recorded when it started.
        phase: :data:`PHASE_STARTED` or :data:`PHASE_COMPLETED` — the highest
            phase any row for this version carries.
    """

    version: str
    checksum: str
    phase: int

    @property
    def completed(self) -> bool:
        """Return whether the migration finished.

        Returns:
            ``True`` only when a ``completed`` row exists.
        """
        return self.phase >= PHASE_COMPLETED


def ledger_state(endpoint: Endpoint) -> dict[str, LedgerState]:
    """Read the ledger, one entry per version.

    The read is ``max(phase)`` grouped by version — a pure aggregation, so it
    does not depend on background merges and does not need a timestamp
    comparison to order two rows written in the same millisecond.

    Args:
        endpoint: Where to ask.

    Returns:
        Mapping of version to its state. Empty when the ledger does not exist
        yet, which is only true before 0001.

    Raises:
        ClickHouseError: If the server is unreachable.
    """
    exists = endpoint.execute(
        "SELECT count() FROM system.tables "
        "WHERE database = currentDatabase() AND name = {ledger:String}",
        ledger=LEDGER,
    )
    if exists == "0":
        return {}
    rows = endpoint.execute(
        f"SELECT version, argMax(checksum, phase), max(phase) FROM {LEDGER} "
        f"GROUP BY version FORMAT JSONCompact"
    )
    payload = json.loads(rows)
    return {
        str(version): LedgerState(
            version=str(version), checksum=str(checksum), phase=int(phase)
        )
        for version, checksum, phase in payload["data"]
    }


def refuse_partial(migrations: list[Migration], state: dict[str, LedgerState]) -> None:
    """Refuse when a previous run started a migration and never finished it.

    **No rollback is attempted, and none is offered.** ClickHouse DDL is not
    transactional, so the runner cannot know which of a migration's statements
    took effect, and a runner that guessed would be worse than one that stops.
    The message therefore does what P9.1's reconciliation report does: names what
    each side claims, says why neither is authoritative, and tells the operator
    what to decide.

    Args:
        migrations: Every discovered migration.
        state: The ledger.

    Raises:
        MigrationError: If any version started and did not complete.
    """
    partial = [
        entry
        for entry in sorted(state.values(), key=lambda item: item.version)
        if not entry.completed
    ]
    if not partial:
        return

    by_version = {migration.version: migration for migration in migrations}
    report: list[str] = []
    for entry in partial:
        migration = by_version.get(entry.version)
        report.append(f"  {entry.version}: recorded as STARTED, never COMPLETED")
        if migration is None:
            report.append(
                "    and no file with that version is on disk, so what it "
                "attempted cannot even be read"
            )
            continue
        report.append(f"    file: {migration.path.name}")
        for position, statement in enumerate(split_statements(migration.sql), start=1):
            head = " ".join(statement.split())[:96]
            report.append(f"      [{position}] {head}")

    raise MigrationError(
        "a previous run STARTED a migration and never COMPLETED it:\n\n"
        + "\n".join(report)
        + "\n\nClickHouse DDL is NOT transactional, so some of those statements "
        "may have\ntaken effect and some may not. The runner cannot tell which, "
        "and it will not\nguess: an automatic rollback on a store that cannot "
        "offer one would leave a\nstate nobody could reason about.\n\n"
        "Neither side is authoritative here. The ledger records an intention, "
        "not an\noutcome; the database holds an outcome nobody recorded.\n\n"
        "What to do:\n"
        "  1. Inspect the objects each statement above would create:\n"
        "       SELECT name FROM system.tables WHERE database = currentDatabase()\n"
        "  2. Decide, and make the two agree:\n"
        "       - to RETRY: drop whatever the migration created, then delete "
        "nothing\n"
        "         from the ledger -- write a new migration instead, because an "
        "applied\n"
        "         version number never comes back.\n"
        "       - to ACCEPT: finish the remaining statements by hand, then "
        "record the\n"
        "         completion with the SAME checksum this run computed.\n"
        "  3. Re-run. The refusal clears only when no version is left STARTED."
    )


def record(endpoint: Endpoint, migration: Migration, phase: int) -> None:
    """Write one ledger row.

    Two inserts per migration and never an update: the ledger is append-only by
    shape, because ClickHouse offers no cheap row edit and
    `architecture.md` §6.3 would forbid one anyway.

    Args:
        endpoint: Where to write.
        migration: The migration.
        phase: :data:`PHASE_STARTED` or :data:`PHASE_COMPLETED`.
    """
    name = "started" if phase == PHASE_STARTED else "completed"
    endpoint.execute(
        f"INSERT INTO {LEDGER} (version, checksum, phase, phase_name, recorded_at) "
        f"VALUES ({{version:String}}, {{checksum:String}}, {{phase:UInt8}}, "
        f"{{phase_name:String}}, now64(3))",
        version=migration.version,
        checksum=migration.checksum,
        phase=str(phase),
        phase_name=name,
    )


def apply(endpoint: Endpoint, migration: Migration, *, bootstrap: bool) -> None:
    """Apply one migration, recording intent before the work where possible.

    Args:
        endpoint: Where to apply.
        migration: The migration.
        bootstrap: ``True`` for the migration that creates the ledger, whose
            intent cannot be recorded before it runs because there is nowhere to
            record it. See this module's docstring.

    Raises:
        ClickHouseError: If a statement is rejected.
    """
    statements = split_statements(migration.sql)
    if not bootstrap:
        record(endpoint, migration, PHASE_STARTED)
    for statement in statements:
        endpoint.execute(statement)
    if bootstrap:
        record(endpoint, migration, PHASE_STARTED)
    record(endpoint, migration, PHASE_COMPLETED)
    logger.info("applied", extra={"version": migration.version})


def run(
    endpoint: Endpoint,
    directory: Path | None = None,
    dry_run: bool = False,
) -> int:
    """Discover, verify and apply.

    Args:
        endpoint: Where to apply.
        directory: Where the migrations live. ``None`` resolves to
            :data:`MIGRATIONS_DIR` **at call time**, not at import — see
            :func:`scripts.migrate.run` on why a default argument would not.
        dry_run: Report what would be applied without applying it.

    Returns:
        The number of migrations applied.

    Raises:
        MigrationError: If any guard refuses.
        ClickHouseError: If the server is unreachable or rejects a statement.
    """
    migrations = discover(MIGRATIONS_DIR if directory is None else directory)
    state = ledger_state(endpoint)
    verify_unchanged(
        migrations, {version: entry.checksum for version, entry in state.items()}
    )
    refuse_partial(migrations, state)

    pending = [m for m in migrations if m.version not in state]
    if dry_run:
        logger.info("dry run", extra={"pending": [m.version for m in pending]})
        return len(pending)

    # The ledger does not exist until 0001 creates it, so only the first
    # migration of a run against an empty database bootstraps. Computed once,
    # before the loop, because `state` stops being empty as soon as it applies.
    ledger_absent = not state
    for index, migration in enumerate(pending):
        apply(endpoint, migration, bootstrap=ledger_absent and index == 0)
    return len(pending)


def endpoint_from_environment(url: str) -> Endpoint:
    """Build an endpoint from the environment the compose file already defines.

    Args:
        url: The HTTP base.

    Returns:
        The endpoint.

    Raises:
        MigrationError: If a required variable is unset. Refusing beats guessing:
            a migration applied to the wrong database is not undone by re-running
            it.
    """
    missing = [
        name
        for name in ("CLICKHOUSE_USER", "CLICKHOUSE_PASSWORD", "CLICKHOUSE_DB")
        if not os.environ.get(name)
    ]
    if missing:
        raise MigrationError(
            f"these environment variables are unset: {missing}. They are the "
            f"same ones docker-compose.yml requires; copy .env.example to .env. "
            f"Refusing to guess a connection -- a migration applied to the wrong "
            f"database is not recoverable by re-running it."
        )
    return Endpoint(
        url=url.rstrip("/"),
        user=os.environ["CLICKHOUSE_USER"],
        password=os.environ["CLICKHOUSE_PASSWORD"],
        database=os.environ["CLICKHOUSE_DB"],
    )


def main() -> int:
    """Run the migrations.

    Returns:
        A process exit status.
    """
    logging.basicConfig(level=logging.INFO, format="migrate-clickhouse: %(message)s")
    parser = argparse.ArgumentParser(
        description="Apply versioned ClickHouse migrations."
    )
    parser.add_argument(
        "--url",
        default=os.environ.get(
            "QRP_CLICKHOUSE_URL",
            f"http://localhost:{os.environ.get('CLICKHOUSE_HTTP_PORT', '8123')}",
        ),
        help="ClickHouse HTTP base; defaults to $QRP_CLICKHOUSE_URL",
    )
    parser.add_argument("--dry-run", action="store_true")
    arguments = parser.parse_args()

    try:
        endpoint = endpoint_from_environment(arguments.url)
        applied = run(endpoint, dry_run=arguments.dry_run)
    except MigrationError as exc:
        sys.stderr.write(f"migrate-clickhouse: REFUSED.\n\n{exc}\n")
        return 1
    except ClickHouseError as exc:
        sys.stderr.write(f"migrate-clickhouse: {exc}\n")
        return 2

    sys.stdout.write(f"migrate-clickhouse: {applied} migration(s) applied. OK\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
