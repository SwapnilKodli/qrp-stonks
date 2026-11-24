"""The PG17 image's exact package pins must resolve against a source that keeps them.

ADR-0017 installs Apache AGE and pgvector into ``postgres:17.2-bookworm`` as PGDG
apt packages, and ADR-0022's rider pins both to the exact build the decision was
measured against. An exact pin is only as durable as the repository it resolves
against: ``apt.postgresql.org`` prunes old builds, and between the green run of
2026-09-02 and the push of 2026-11-22 it dropped
``postgresql-17-pgvector=0.8.6-1.pgdg12+1``. Every CI job that builds the image
then failed at ``apt-get install`` (run 45047809181) with no code change at all.

The fix adds PGDG's archive repository, which keeps every build ever published.
This test holds that structurally, offline, by parsing the Dockerfile:

1. every ``postgresql-17-*`` install names an ``ARG`` carrying an exact
   Debian version, never a bare package name;
2. an apt source for ``apt-archive.postgresql.org`` with the
   ``<codename>-pgdg-archive`` suite exists, for the codename of the ``FROM``
   tag, signed by the keyring the base image already trusts;
3. that source is written by an instruction *before* the one that installs.

It cannot prove the archive still serves the build -- that needs the network,
which this suite does not touch (``governance.md`` §8.4). CI's image build is
the check that does. What this test stops is the regression that produced the
outage: a pin left resolving against the pruned repository alone.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
DOCKERFILE: Final = REPO_ROOT / "docker" / "postgres" / "Dockerfile"

#: The keyring the official ``postgres`` image writes and its own PGDG source
#: uses. Read from the image's build history for ``postgres:17.2-bookworm``.
BASE_IMAGE_KEYRING: Final = "/usr/local/share/keyrings/postgres.gpg.asc"

ARCHIVE_HOST: Final = "apt-archive.postgresql.org"

_ARG = re.compile(r"^ARG\s+(\w+)=(\S+)$")
_FROM = re.compile(r"^FROM\s+\S+:[\w.]+-(\w+)$")
_PINNED_INSTALL = re.compile(r"\"?(postgresql-17-[\w-]+)=\$\{(\w+)\}\"?")
_BARE_INSTALL = re.compile(r"(?<![\w-])(postgresql-17-[\w-]+)(?![\w=-])")
_EXACT_DEBIAN_VERSION = re.compile(r"^[0-9][\w.~+]*-[\w.~+]+$")


def instructions(text: str) -> list[str]:
    """Return the Dockerfile's instructions: continuations joined, comments dropped."""
    joined: list[str] = []
    pending = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not pending and (not line or line.startswith("#")):
            continue
        if line.endswith("\\"):
            pending += line[:-1] + " "
            continue
        joined.append(" ".join((pending + line).split()))
        pending = ""
    if pending:
        joined.append(" ".join(pending.split()))
    return joined


def pin_problems(text: str) -> list[str]:
    """Return every way the Dockerfile's PGDG pins could fail to resolve."""
    steps = instructions(text)
    problems: list[str] = []

    args = {m.group(1): m.group(2) for s in steps if (m := _ARG.match(s))}
    codenames = [m.group(1) for s in steps if (m := _FROM.match(s))]
    if len(codenames) != 1:
        return [f"expected one FROM with a Debian codename tag, found {codenames}"]
    suite = f"{codenames[0]}-pgdg-archive"

    install_at = [
        i for i, s in enumerate(steps) if s.startswith("RUN") and "apt-get install" in s
    ]
    if not install_at:
        return ["no RUN instruction installs a package"]

    for index in install_at:
        step = steps[index]
        pinned = {m.group(1): m.group(2) for m in _PINNED_INSTALL.finditer(step)}
        bare = {m.group(1) for m in _BARE_INSTALL.finditer(step)} - set(pinned)
        problems.extend(
            f"{name} is installed without a version pin" for name in sorted(bare)
        )
        for name, variable in sorted(pinned.items()):
            version = args.get(variable)
            if version is None:
                problems.append(f"{name} pins ${{{variable}}}, which no ARG declares")
            elif not _EXACT_DEBIAN_VERSION.match(version):
                problems.append(
                    f"{name} pins {version!r}, which is not an exact Debian version"
                )

        sources = [
            s
            for s in steps[:index]
            if s.startswith("RUN") and ARCHIVE_HOST in s and f" {suite} " in f"{s} "
        ]
        if not sources:
            problems.append(
                f"no {ARCHIVE_HOST} source for suite {suite!r} is configured before "
                "the install, so an exact pin fails the day PGDG prunes that build"
            )
        elif not any(f"signed-by={BASE_IMAGE_KEYRING}" in s for s in sources):
            problems.append(
                f"the {ARCHIVE_HOST} source is not signed by {BASE_IMAGE_KEYRING}"
            )
    return problems


def test_the_shipped_dockerfile_pins_against_the_archive() -> None:
    """The real Dockerfile carries exact pins that resolve against PGDG's archive."""
    assert pin_problems(DOCKERFILE.read_text(encoding="utf-8")) == []


def test_the_shipped_dockerfile_installs_both_ratified_extensions() -> None:
    """AGE and pgvector are both still installed, so the check above is not vacuous."""
    installed = {
        m.group(1)
        for s in instructions(DOCKERFILE.read_text(encoding="utf-8"))
        for m in _PINNED_INSTALL.finditer(s)
    }
    assert installed == {"postgresql-17-age", "postgresql-17-pgvector"}


def _without_archive_source(text: str) -> str:
    """Return ``text`` with the instruction that adds the archive source removed."""
    kept = [s for s in instructions(text) if ARCHIVE_HOST not in s]
    return "\n".join(kept) + "\n"


def test_the_check_fires_on_the_dockerfile_that_broke_ci() -> None:
    """Without the archive source, as on 2026-11-22, the check reports it."""
    broken = _without_archive_source(DOCKERFILE.read_text(encoding="utf-8"))
    problems = pin_problems(broken)
    assert len(problems) == 1
    assert "bookworm-pgdg-archive" in problems[0]


def test_the_check_fires_on_a_codename_mismatch() -> None:
    """An archive suite for another Debian release lacks this image's builds."""
    text = DOCKERFILE.read_text(encoding="utf-8").replace(
        "postgres:17.2-bookworm", "postgres:17.2-trixie"
    )
    assert any("trixie-pgdg-archive" in p for p in pin_problems(text))


def test_the_check_fires_on_a_loose_pin() -> None:
    """A version range or a bare package name is not an exact pin."""
    text = DOCKERFILE.read_text(encoding="utf-8")
    loose = re.sub(
        r"^ARG PGVECTOR_VERSION=\S+$", "ARG PGVECTOR_VERSION=0.8.*", text, flags=re.M
    )
    assert any("not an exact Debian version" in p for p in pin_problems(loose))

    bare = text.replace('"postgresql-17-age=${AGE_VERSION}"', "postgresql-17-age")
    assert "postgresql-17-age is installed without a version pin" in pin_problems(bare)


def test_the_check_fires_on_an_unsigned_archive_source() -> None:
    """The archive must be verified by the key the base image already trusts."""
    text = DOCKERFILE.read_text(encoding="utf-8").replace(
        f"[ signed-by={BASE_IMAGE_KEYRING} ] ", ""
    )
    assert any("is not signed by" in p for p in pin_problems(text))
