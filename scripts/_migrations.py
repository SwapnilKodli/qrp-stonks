"""The parts of a migration runner that are the same for every store.

M3.0 built :mod:`scripts.migrate` for PostgreSQL under ADR-0012. M-INFRA.1 needed
the same discovery, the same checksum rule, the same gap check and the same
vacuity refusal for ClickHouse — and **a second runner with the same job and
different bugs is the thing to avoid**, so the store-agnostic half lives here and
both runners import it.

What is here is everything that does not know what a database is: reading a
directory, hashing a file, refusing a gap, refusing an empty set, and refusing an
edited applied migration. What is *not* here is anything with a dialect or a
transaction, because that is exactly where the two stores differ — see
:mod:`scripts.migrate_clickhouse` on why ClickHouse cannot offer what
:mod:`scripts.migrate` relies on.

The four refusals, and why each exists
----------------------------------------

**Non-vacuous.** Zero discovered migrations is a *loud refusal*, not "nothing to
apply". M-GATE.2 found both dormant guards scanning real files and examining zero
candidates — passing green having checked nothing. A runner that discovers no
migrations and reports success is the identical shape.

**Gap-refusing.** ``0003`` with no ``0002`` is an error, not a warning. A gap
means a file was lost, renamed or never committed, and applying the rest would
produce a schema no version number describes.

**Immutable once applied.** Every applied file is re-hashed on every run. If one
changed, the runner fails loudly — the database is no longer in the state the
ledger claims, and a silently edited applied migration is the same defect class
as a contract reporting ``KEPT`` while enforcing nothing.

**Named by its version.** A file whose name carries no version has no place in a
sequence, so it is refused rather than skipped: skipping is how a migration comes
to exist on disk and never run.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[1]

#: ``NNNN_name.sql``. The number is the version and the ordering; the name is for
#: a reader. Anything else in the directory is not a migration.
MIGRATION_NAME: Final = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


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


def discover(directory: Path) -> list[Migration]:
    """Find every migration, in version order, refusing a gap or an empty set.

    Args:
        directory: Where the migrations live.

    Returns:
        Migrations sorted by version.

    Raises:
        MigrationError: If the directory is absent, holds no migrations, or the
            versions are not a gapless sequence from 0001.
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
