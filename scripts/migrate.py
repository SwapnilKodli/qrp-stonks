"""Apply versioned SQL migrations, deterministically and once each.

ADR-0012 ratified **versioned SQL scripts plus a ``schema_version`` table**, and
rejected a SQL toolkit. So this is deliberately small: discover
``migrations/NNNN_*.sql`` in lexical order, apply the unapplied ones one
transaction each, record each in the ledger. No framework, no DSL, no ORM. If a
future need seems to call for one, that contradicts a ratified decision — report
it (`governance.md` §8.6) rather than adopting one.

Synchronous, because ``qrp/core/ports`` contains zero ``async def`` and ADR-0012
turned on exactly that. This script does not create the first.

Four guards, each observed to fire
----------------------------------

**Non-vacuous.** Zero discovered migrations is a *loud refusal*, not "nothing to
apply". M-GATE.2 found both dormant guards scanning real files and examining zero
candidates — passing green having checked nothing. A runner that discovers no
migrations and reports success is the identical shape, and the same refusal
applies.

**Idempotent.** A second run applies nothing. Anything else means a migration
could run twice.

**Gap-refusing.** ``0003`` with no ``0002`` is an error, not a warning. A gap
means a file was lost, renamed or never committed, and applying the rest would
produce a schema no version number describes.

**Immutable once applied.** Every applied file is re-hashed on every run. If one
changed, the runner fails loudly — the database is no longer in the state the
ledger claims, and a silently edited applied migration is the same defect class
as a contract reporting ``KEPT`` while enforcing nothing.

Usage:
    uv run python scripts/migrate.py [--dsn postgresql://...] [--dry-run]

Exit status:
    0  every migration is applied, or was already.
    1  a guard refused — gap, checksum mismatch, or an empty migration set.
    2  the database could not be reached.
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import psycopg

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR: Final = REPO_ROOT / "migrations"

#: ``NNNN_name.sql``. The number is the version and the ordering; the name is for
#: a reader. Anything else in the directory is not a migration.
MIGRATION_NAME: Final = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")

#: The ledger. Created by 0001 itself, which is why the runner tolerates its
#: absence on the very first run and never afterwards.
LEDGER: Final = "schema_version"

logger: Final = logging.getLogger("qrp.migrate")


class MigrationError(RuntimeError):
    """A migration set or an applied migration is not in a usable state."""


@dataclass(frozen=True, slots=True)
class Migration:
    """One versioned SQL file.

    Attributes:
        version: The four-digit version, e.g. ``"0001"``.
        path: The file.
        sql: Its contents.
        checksum: SHA-256 of the contents, as applied.
    """

    version: str
    path: Path
    sql: str
    checksum: str

    @classmethod
    def load(cls, path: Path) -> Migration:
        """Read a migration from disk.

        Args:
            path: The ``.sql`` file.

        Returns:
            The migration.

        Raises:
            MigrationError: If the filename does not carry a version.
        """
        match = MIGRATION_NAME.match(path.name)
        if match is None:
            raise MigrationError(
                f"{path.name} is not a migration filename. Expected "
                f"NNNN_lower_snake.sql; the number is the version and the "
                f"ordering, so a file without one has no place in the sequence."
            )
        sql = path.read_text(encoding="utf-8")
        return cls(
            version=match.group(1),
            path=path,
            sql=sql,
            checksum=hashlib.sha256(sql.encode("utf-8")).hexdigest(),
        )


def discover(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    """Find every migration, in version order, refusing a gap or an empty set.

    Args:
        directory: Where the migrations live.

    Returns:
        Migrations sorted by version.

    Raises:
        MigrationError: If the directory holds no migrations, or the versions
            are not a gapless sequence from 0001.
    """
    if not directory.exists():
        raise MigrationError(
            f"{directory} does not exist. Refusing to report a successful "
            f"migration run against a directory that is not there."
        )

    found = sorted(
        (Migration.load(path) for path in directory.glob("*.sql")),
        key=lambda migration: migration.version,
    )

    # Non-vacuous. M-GATE.2's lesson: a scan over an empty scope that reports
    # success is indistinguishable from one that did real work, which is why the
    # failure mode survives. An empty migration set is a refusal.
    if not found:
        raise MigrationError(
            f"no migrations found in {directory}. A runner that discovers "
            f"nothing and reports 'nothing to apply' has checked nothing, and "
            f"reads exactly like a successful run. Refusing rather than passing "
            f"vacuously."
        )

    expected = [f"{index:04d}" for index in range(1, len(found) + 1)]
    actual = [migration.version for migration in found]
    if actual != expected:
        missing = sorted(set(expected) - set(actual))
        raise MigrationError(
            f"the migration sequence has a gap: found {actual}, expected "
            f"{expected} (missing {missing}). A gap means a file was lost, "
            f"renamed or never committed. Applying the rest would leave a schema "
            f"that no version number describes."
        )
    return found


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


def verify_unchanged(migrations: list[Migration], applied: dict[str, str]) -> None:
    """Refuse if an already-applied migration's contents changed.

    Args:
        migrations: Every discovered migration.
        applied: Version to checksum, from the ledger.

    Raises:
        MigrationError: If any applied file no longer hashes to what was
            recorded. The database is then in a state the ledger misdescribes,
            and every later reasoning about the schema rests on a false record.
    """
    changed = [
        f"  {m.path.name}: ledger {applied[m.version][:12]}…, file {m.checksum[:12]}…"
        for m in migrations
        if m.version in applied and applied[m.version] != m.checksum
    ]
    if changed:
        raise MigrationError(
            "an APPLIED migration has been edited:\n"
            + "\n".join(changed)
            + "\n\nThe database no longer matches what the ledger records, so "
            "every later\nstatement about the schema rests on a false record. "
            "Applied migrations are\nimmutable: write a NEW migration that "
            "makes the change forward."
        )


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


def run(dsn: str, directory: Path = MIGRATIONS_DIR, dry_run: bool = False) -> int:
    """Discover, verify and apply.

    Args:
        dsn: PostgreSQL connection string.
        directory: Where the migrations live.
        dry_run: Report what would be applied without applying it.

    Returns:
        The number of migrations applied.

    Raises:
        MigrationError: If any guard refuses.
    """
    migrations = discover(directory)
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
