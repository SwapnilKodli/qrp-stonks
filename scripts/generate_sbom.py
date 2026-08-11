"""Generate a CycloneDX SBOM from the Python and Rust lockfiles.

CONTRIBUTING.md 20 requires an SBOM; TECH_STACK.md 6 requires the watch be
*continuous*, via "automated SBOM diff + advisory feeds". A diff is the whole
mechanism, so **the SBOM must be byte-identical when the lockfiles have not
changed.** A generator that stamped a timestamp or a random serial number would
produce a diff on every run and the signal would be gone by the second week.

Determinism is therefore designed in rather than hoped for:

* **No timestamp.** CycloneDX's ``metadata.timestamp`` is optional and is
  omitted. When the SBOM was generated is recorded by git, which is a better
  witness than a self-reported field.
* **No random serial.** The document's serial number is derived from a hash of
  the component set, so identical inputs give an identical serial and a changed
  dependency gives a visibly changed one.
* **Total ordering.** Components are sorted by ``(ecosystem, name, version)``,
  never by dict or filesystem order. `CLAUDE.md` records that a dict ordering
  leaking into a hash is exactly the class of defect that hides until it does
  not.

**Why this is written rather than shelled out to Syft or cyclonedx-py.** Both
would work. Neither is in the lockfile, and TECH_STACK.md 10 makes adding one a
decision rather than a convenience. The lockfiles are already the authoritative
resolved-dependency record -- `TECH_STACK.md` 7 has their digests feeding
``config_hash`` -- so reading them directly is shorter than the argument for
adding a tool to read them for us.

**What this does NOT do.** It records what the lockfiles declare. It does not
verify that the installed environment matches them, does not resolve transitive
system libraries, and does not attest provenance -- SLSA is unbuilt and remains
open (CONTRIBUTING.md 20).

Usage:
    uv run python scripts/generate_sbom.py [--check]

``--check`` regenerates and compares against the committed SBOM without writing,
exiting non-zero on drift. That is the form CI and pre-commit use.

Exit status:
    0  written, or (with --check) the committed SBOM is current.
    1  (with --check) the committed SBOM is stale.
    2  a lockfile could not be read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
PYTHON_LOCK: Final = REPO_ROOT / "uv.lock"
RUST_LOCK: Final = REPO_ROOT / "rust" / "Cargo.lock"
SBOM_DIR: Final = REPO_ROOT / "sbom"
SBOM_PATH: Final = SBOM_DIR / "qrp.cdx.json"

#: CycloneDX specification version targeted. Pinned rather than floating: a spec
#: bump changes the document shape and therefore every diff.
SPEC_VERSION: Final = "1.5"

#: Namespace for the derived serial number. A UUID URN is required by the spec,
#: so the content hash is formatted as one -- deterministic, and still unique per
#: distinct component set.
_SERIAL_PREFIX: Final = "urn:uuid:"


@dataclass(frozen=True, slots=True, order=True)
class Component:
    """One resolved dependency.

    Ordered by its fields so a sort is total and reproducible.

    Attributes:
        ecosystem: ``pypi`` or ``cargo`` — the purl type.
        name: Package name as the lockfile records it.
        version: Exact resolved version.
    """

    ecosystem: str
    name: str
    version: str

    @property
    def purl(self) -> str:
        """Return the package URL identifying this component.

        Returns:
            A purl string, the identifier scanners key on.
        """
        return f"pkg:{self.ecosystem}/{self.name}@{self.version}"

    def as_cyclonedx(self) -> dict[str, str]:
        """Render as a CycloneDX component entry.

        Returns:
            The component object, with keys in a fixed order.
        """
        return {
            "type": "library",
            "name": self.name,
            "version": self.version,
            "purl": self.purl,
        }


def _named(path: Path) -> str:
    """Render a path for a message, tolerating one outside the repository.

    ``relative_to`` RAISES for a path outside the base rather than falling back,
    and a check that crashes while REPORTING a finding replaces the finding with
    a traceback. Same fallback as ``check_doc_integrity._named``; M-GATE.6
    mechanised the class after its fourth occurrence.

    Args:
        path: The file.

    Returns:
        A repository-relative path where possible, else the bare name.
    """
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


def _read_lock(path: Path) -> dict[str, Any]:
    """Parse a TOML lockfile.

    Args:
        path: The lockfile.

    Returns:
        The parsed document.

    Raises:
        FileNotFoundError: If the lockfile is absent — reported, never treated
            as an empty dependency set. An SBOM missing a whole ecosystem is
            worse than no SBOM, because it looks complete.
    """
    if not path.exists():
        raise FileNotFoundError(
            f"{_named(path)} is missing. Refusing to "
            f"emit an SBOM that silently omits an entire dependency tree."
        )
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        # A lockfile that exists but will not parse is the same failure as a
        # missing one -- there is no dependency set -- and must reach main()'s
        # handler rather than escaping as a traceback.
        raise FileNotFoundError(
            f"{_named(path)} exists but is not readable TOML "
            f"({type(error).__name__}: {error}). Refusing to emit an SBOM "
            f"that silently omits an entire dependency tree."
        ) from error


def python_components() -> list[Component]:
    """Read the resolved Python dependency set from ``uv.lock``.

    Returns:
        One component per locked package, unsorted.
    """
    document = _read_lock(PYTHON_LOCK)
    packages = document.get("package", [])
    return [
        Component("pypi", str(entry["name"]), str(entry["version"]))
        for entry in packages
        if "name" in entry and "version" in entry
    ]


def rust_components() -> list[Component]:
    """Read the resolved Rust dependency set from ``Cargo.lock``.

    Returns:
        One component per locked crate, unsorted.
    """
    document = _read_lock(RUST_LOCK)
    packages = document.get("package", [])
    return [
        Component("cargo", str(entry["name"]), str(entry["version"]))
        for entry in packages
        if "name" in entry and "version" in entry
    ]


def components() -> list[Component]:
    """Collect every component from both trees, totally ordered.

    Returns:
        Components sorted by ecosystem, then name, then version.
    """
    return sorted({*python_components(), *rust_components()})


def _serial_number(entries: list[Component]) -> str:
    """Derive a stable serial number from the component set.

    The spec wants a UUID. A random one would change on every run and destroy
    the diff, so this is a content hash shaped as a UUID: identical inputs give
    an identical serial, and a changed dependency gives a visibly changed one.

    Args:
        entries: The ordered components.

    Returns:
        A ``urn:uuid:`` serial.
    """
    digest = hashlib.sha256("\n".join(e.purl for e in entries).encode()).hexdigest()
    grouped = (
        digest[:8],
        digest[8:12],
        digest[12:16],
        digest[16:20],
        digest[20:32],
    )
    return _SERIAL_PREFIX + "-".join(grouped)


def build_sbom() -> dict[str, Any]:
    """Build the CycloneDX document.

    Returns:
        The SBOM as a plain dictionary, deterministic for fixed lockfiles.
    """
    entries = components()
    return {
        "bomFormat": "CycloneDX",
        "specVersion": SPEC_VERSION,
        "serialNumber": _serial_number(entries),
        "version": 1,
        "metadata": {
            # No `timestamp` key, deliberately. See the module docstring: a
            # timestamp makes every regeneration a diff and destroys the signal
            # TECH_STACK.md 6 asks for.
            "component": {
                "type": "application",
                "name": "qrp",
                "description": "Quantitative Research Platform",
            }
        },
        "components": [entry.as_cyclonedx() for entry in entries],
    }


def render(document: dict[str, Any]) -> str:
    """Serialise the SBOM to its committed form.

    Args:
        document: The SBOM.

    Returns:
        Canonical JSON: sorted keys are NOT used, because the component order is
        already total and the top-level key order is meaningful to a reader.
        Two-space indent and a trailing newline match the repository's other
        committed JSON.
    """
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    """Generate or verify the SBOM.

    Returns:
        A process exit status.
    """
    parser = argparse.ArgumentParser(description="Generate the CycloneDX SBOM.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the committed SBOM is current without writing",
    )
    arguments = parser.parse_args()

    try:
        rendered = render(build_sbom())
    except FileNotFoundError as exc:
        sys.stderr.write(f"generate_sbom: {exc}\n")
        return 2

    if arguments.check:
        if not SBOM_PATH.exists():
            sys.stderr.write(
                f"generate_sbom: {_named(SBOM_PATH)} "
                f"does not exist. Run without --check to create it.\n"
            )
            return 1
        committed = SBOM_PATH.read_text(encoding="utf-8")
        if committed != rendered:
            sys.stderr.write(
                "generate_sbom: THE COMMITTED SBOM IS STALE.\n\n"
                "  A lockfile changed without the SBOM being regenerated, so the "
                "dependency\n  record no longer describes what the project "
                "resolves. TECH_STACK.md 6 asks\n  for a continuous watch, and a "
                "stale SBOM watches the wrong thing.\n\n"
                "  Run: uv run python scripts/generate_sbom.py\n"
            )
            return 1
        sys.stdout.write("generate_sbom: committed SBOM is current. OK\n")
        return 0

    SBOM_DIR.mkdir(exist_ok=True)
    SBOM_PATH.write_text(rendered, encoding="utf-8")
    total = len(build_sbom()["components"])
    sys.stdout.write(
        f"generate_sbom: wrote {_named(SBOM_PATH)} with {total} components\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
