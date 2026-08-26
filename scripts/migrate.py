"""Apply versioned SQL migrations, deterministically and once each.

ADR-0012 ratified **versioned SQL scripts plus a ``schema_version`` table**, and
rejected a SQL toolkit. So this is deliberately small: discover
``migrations/NNNN_*.sql`` in lexical order, apply the unapplied ones one
transaction each, record each in the ledger. No framework, no DSL, no ORM. If a
future need seems to call for one, that contradicts a ratified decision — report
it (`governance.md` §8.6) rather than adopting one.

Synchronous, because ``qrp/core/ports`` contains zero ``async def`` and ADR-0012
turned on exactly that. This script does not create the first.

The four guards live in :mod:`scripts._migrations`
------------------------------------------------

Discovery, the vacuity refusal, the gap check and the checksum rule are the same
for every store, so M-INFRA.1 moved them into ``scripts/_migrations.py`` and this
runner imports them. A second runner with the same job and different bugs is the
thing that move avoids; see :mod:`scripts.migrate_clickhouse`, which shares that
core and differs only where the stores genuinely differ.

What stays here is what knows it is talking to PostgreSQL: the ledger read, and
the apply step — **one transaction each**, which is the guarantee ClickHouse
cannot offer and the reason the second runner needs a different apply path.

Usage:
    uv run python scripts/migrate.py [--dsn postgresql://...] [--dry-run]

Exit status:
    0  every migration is applied, or was already.
    1  a guard refused — gap, checksum mismatch, or an empty migration set.
    2  the database could not be reached.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path
from typing import Final

import psycopg
from _migrations import (
    REPO_ROOT,
    Migration,
    MigrationError,
    discover,
    verify_unchanged,
)

MIGRATIONS_DIR: Final = REPO_ROOT / "migrations"

#: The ledger. Created by 0001 itself, which is why the runner tolerates its
#: absence on the very first run and never afterwards.
LEDGER: Final = "schema_version"

logger: Final = logging.getLogger("qrp.migrate")


def applied_versions(
    connection: psycopg.Connection[tuple[object, ...]],
) -> dict[str, str]:
    """Read the ledger.

    Args:
        connection: An open connection.

    Returns:
        Mapping of applied version to the checksum recorded at apply time. Empty
        when the ledger does not exist yet, which is only true before 0001.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT to_regclass(%s) IS NOT NULL",
            (LEDGER,),
        )
        row = cursor.fetchone()
        if row is None or not row[0]:
            return {}
        cursor.execute(f"SELECT version, checksum FROM {LEDGER}")
        return {str(version): str(checksum) for version, checksum in cursor.fetchall()}


def apply(
    connection: psycopg.Connection[tuple[object, ...]], migration: Migration
) -> None:
    """Apply one migration and record it, in a single transaction.

    Args:
        connection: An open connection.
        migration: The migration to apply.
    """
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(migration.sql)
        cursor.execute(
            f"INSERT INTO {LEDGER} (version, checksum) VALUES (%s, %s)",
            (migration.version, migration.checksum),
        )
    logger.info("applied", extra={"version": migration.version})


def run(dsn: str, directory: Path | None = None, dry_run: bool = False) -> int:
    """Discover, verify and apply.

    Args:
        dsn: PostgreSQL connection string.
        directory: Where the migrations live. ``None`` resolves to
            :data:`MIGRATIONS_DIR` **at call time**, not at import: a default
            argument binds once when the module loads, so a caller replacing the
            constant would silently have got the real directory anyway. That is
            a small trap and it is removed rather than documented.
        dry_run: Report what would be applied without applying it.

    Returns:
        The number of migrations applied.

    Raises:
        MigrationError: If any guard refuses.
    """
    migrations = discover(MIGRATIONS_DIR if directory is None else directory)
    with psycopg.connect(dsn) as connection:
        already = applied_versions(connection)
        verify_unchanged(migrations, already)

        pending = [m for m in migrations if m.version not in already]
        if dry_run:
            logger.info("dry run", extra={"pending": [m.version for m in pending]})
            return len(pending)

        for migration in pending:
            apply(connection, migration)
        return len(pending)


def main() -> int:
    """Run the migrations.

    Returns:
        A process exit status.
    """
    logging.basicConfig(level=logging.INFO, format="migrate: %(message)s")
    parser = argparse.ArgumentParser(description="Apply versioned SQL migrations.")
    parser.add_argument(
        "--dsn",
        default=os.environ.get("QRP_POSTGRES_DSN", ""),
        help="PostgreSQL DSN; defaults to $QRP_POSTGRES_DSN",
    )
    parser.add_argument("--dry-run", action="store_true")
    arguments = parser.parse_args()

    if not arguments.dsn:
        sys.stderr.write(
            "migrate: no DSN. Pass --dsn or set QRP_POSTGRES_DSN. Refusing to "
            "guess a connection string -- a migration run against the wrong "
            "database is not recoverable by re-running it.\n"
        )
        return 2

    try:
        applied = run(arguments.dsn, dry_run=arguments.dry_run)
    except MigrationError as exc:
        sys.stderr.write(f"migrate: REFUSED.\n\n{exc}\n")
        return 1
    except psycopg.Error as exc:
        sys.stderr.write(f"migrate: could not reach the database: {exc}\n")
        return 2

    sys.stdout.write(f"migrate: {applied} migration(s) applied. OK\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
