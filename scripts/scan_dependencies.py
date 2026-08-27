"""Scan the SBOM against the OSV advisory database and report what it finds.

contributing.md 20 requires dependency and vulnerability scanning; tech_stack.md
6 asks for a continuous license/CVE watch. This is that scan.

**THIS IS A REPORT, NOT A GATE, AND THE DISTINCTION IS DELIBERATE.**

A finding does not fail the build. That is not laziness, it is the honest
position given where this project actually is: there is no CI, no remote, and no
triage process, so a blocking gate would be one nobody can see fire and nobody
is on hand to triage. governance.md 8.0 exists because a discipline *believed*
mechanical but only conventional is the same failure class as an import contract
reporting ``KEPT`` while enforcing nothing — and describing this as enforcement
would be exactly that mistake, one layer over.

Promoting it to blocking is a separate decision that needs a triage owner and a
severity threshold. Both are the Founder's. Until then this prints everything it
finds, every time, and returns success.

**What DOES fail**: the scan being unable to run. A scanner that cannot reach its
advisory database returns "no findings" and a scanner that found nothing returns
"no findings", and those must never look alike. Exit status 2 means the scan did
not happen; 0 means it happened and here is the result.

**Two packages are named explicitly** in every report — ``scikit-learn`` and
``scipy``. They entered the lockfile at ADR-0023 without a CVE scan, and that gap
was reported at the time rather than quietly closed. Naming them keeps the answer
visible instead of buried in a package count.

Usage:
    uv run python scripts/scan_dependencies.py [--sbom PATH] [--json PATH]

Exit status:
    0  the scan ran. Findings, if any, are printed.
    2  the scan could not run — scanner absent, unreachable, or unparseable.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
DEFAULT_SBOM: Final = REPO_ROOT / "sbom" / "qrp.cdx.json"

#: The scanner, pinned. Recorded here and in docs/supply_chain.md with its
#: checksum. Following the gitleaks precedent (PROJECT_HANDOFF.md 11): a pinned
#: binary release, not a lockfile entry, so scanning does not perturb the
#: dependency tree it exists to scan.
SCANNER: Final = "osv-scanner"
SCANNER_VERSION: Final = "2.4.0"
SCANNER_SHA256: Final = (
    "0cdd113610126d5dfd5e12ad0e0b4f3e879291ff19bb43b0c52ed2f2c2df1a37"
)

#: Packages that entered the lockfile unscanned (ADR-0023). Named in every report
#: until someone decides they no longer need naming.
ALWAYS_NAMED: Final = ("scikit-learn", "scipy")


@dataclass(frozen=True, slots=True)
class Finding:
    """One advisory affecting one resolved package.

    Attributes:
        package: Package name.
        version: The resolved version in this project.
        advisory: The advisory identifier, e.g. ``GHSA-…`` or ``PYSEC-…``.
        severity: Reported severity, or ``"UNSPECIFIED"`` when the advisory
            carries none — recorded as unspecified rather than defaulted to low,
            because a missing severity is not a mild one.
        summary: One-line description.
        fixed_in: Versions that resolve it, or empty when none is published.
    """

    package: str
    version: str
    advisory: str
    severity: str
    summary: str
    fixed_in: tuple[str, ...]

    @property
    def has_fix(self) -> bool:
        """Report whether a fixed version exists."""
        return bool(self.fixed_in)


def _severity_of(vulnerability: dict[str, Any]) -> str:
    """Extract a severity label from an OSV vulnerability record.

    OSV carries severity in several optional shapes and often not at all.

    Args:
        vulnerability: One OSV vulnerability object.

    Returns:
        The severity, or ``"UNSPECIFIED"``.
    """
    database = vulnerability.get("database_specific") or {}
    labelled = database.get("severity")
    if isinstance(labelled, str) and labelled.strip():
        return labelled.upper()

    scores = vulnerability.get("severity") or []
    if isinstance(scores, list) and scores:
        first = scores[0]
        if isinstance(first, dict) and first.get("score"):
            return str(first["score"])
    return "UNSPECIFIED"


def _fixed_versions(vulnerability: dict[str, Any]) -> tuple[str, ...]:
    """Extract published fixed versions from an OSV record.

    Args:
        vulnerability: One OSV vulnerability object.

    Returns:
        Fixed versions, sorted and de-duplicated; empty when none is published.
    """
    fixes: set[str] = set()
    for affected in vulnerability.get("affected") or []:
        for entry in affected.get("ranges") or []:
            for event in entry.get("events") or []:
                if "fixed" in event:
                    fixes.add(str(event["fixed"]))
    return tuple(sorted(fixes))


def parse_findings(report: dict[str, Any]) -> list[Finding]:
    """Convert an osv-scanner JSON report into findings.

    Pure, so the whole report shape can be tested against committed fixtures
    offline. governance.md 8.4 forbids a network call in the default suite, and
    the parsing is the part worth testing anyway — the scanner's own correctness
    is not this repository's to assert.

    Args:
        report: The scanner's parsed JSON output.

    Returns:
        Findings, sorted by package then advisory for a stable report.
    """
    findings: list[Finding] = []
    for result in report.get("results") or []:
        for package in result.get("packages") or []:
            info = package.get("package") or {}
            name = str(info.get("name", "<unknown>"))
            version = str(info.get("version", "<unknown>"))
            for vulnerability in package.get("vulnerabilities") or []:
                findings.append(
                    Finding(
                        package=name,
                        version=version,
                        advisory=str(vulnerability.get("id", "<unknown>")),
                        severity=_severity_of(vulnerability),
                        summary=str(vulnerability.get("summary", "")).strip(),
                        fixed_in=_fixed_versions(vulnerability),
                    )
                )
    return sorted(findings, key=lambda f: (f.package, f.advisory))


def scanned_packages(report: dict[str, Any]) -> dict[str, str]:
    """Return every package the scanner actually inspected.

    Used to prove a named package was *examined* rather than merely absent from
    the findings — the difference between "clean" and "not looked at".

    Args:
        report: The scanner's parsed JSON output.

    Returns:
        Mapping of package name to resolved version.
    """
    found: dict[str, str] = {}
    for result in report.get("results") or []:
        for package in result.get("packages") or []:
            info = package.get("package") or {}
            if "name" in info:
                found[str(info["name"])] = str(info.get("version", "<unknown>"))
    return found


def _sbom_packages(sbom: Path) -> dict[str, str]:
    """Read package names and versions straight from the SBOM.

    The scanner's JSON lists only packages with findings, so a clean tree yields
    an empty result set. The SBOM is what establishes a package was in scope.

    Args:
        sbom: Path to the CycloneDX SBOM.

    Returns:
        Mapping of package name to version.
    """
    document = json.loads(sbom.read_text(encoding="utf-8"))
    return {
        str(component["name"]): str(component["version"])
        for component in document.get("components", [])
        if "name" in component and "version" in component
    }


def run_scanner(sbom: Path) -> dict[str, Any]:
    """Run the pinned scanner against an SBOM.

    Args:
        sbom: Path to the CycloneDX SBOM.

    Returns:
        The parsed JSON report.

    Raises:
        RuntimeError: If the scanner is absent, fails, or emits unparseable
            output. Never returns an empty report on failure — that would make a
            broken scan indistinguishable from a clean tree.
    """
    executable = shutil.which(SCANNER)
    if executable is None:
        raise RuntimeError(
            f"{SCANNER} is not on PATH. Install the pinned binary release "
            f"v{SCANNER_VERSION} and verify its checksum against "
            f"{SCANNER_SHA256}. See docs/supply_chain.md."
        )

    finished = subprocess.run(
        [executable, "scan", "source", "-L", str(sbom), "--format=json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    # osv-scanner exits non-zero when it FINDS something, which is a successful
    # scan. Only an unparseable stdout means the scan did not happen.
    try:
        parsed: dict[str, Any] = json.loads(finished.stdout)
    except json.JSONDecodeError as exc:
        tail = (finished.stderr or finished.stdout)[-400:]
        raise RuntimeError(
            f"{SCANNER} produced no parseable report (exit "
            f"{finished.returncode}): {exc}. Output tail: {tail!r}"
        ) from exc
    return parsed


def render(findings: list[Finding], in_scope: dict[str, str]) -> str:
    """Render the report.

    Args:
        findings: Parsed findings.
        in_scope: Every package the SBOM declared, name to version.

    Returns:
        The report text.
    """
    lines = [
        "",
        "DEPENDENCY VULNERABILITY SCAN",
        f"  scanner: {SCANNER} v{SCANNER_VERSION} (pinned)",
        f"  packages in scope: {len(in_scope)}",
        f"  findings: {len(findings)}",
        "",
        "  THIS IS A REPORT, NOT A GATE. A finding does not fail the build.",
        "  There is no CI, no remote and no triage owner, so a blocking gate",
        "  would be one nobody can see fire. Promoting it is a separate",
        "  decision. See docs/supply_chain.md.",
        "",
    ]

    lines.append("  EXPLICITLY NAMED (entered the lockfile unscanned, ADR-0023):")
    for name in ALWAYS_NAMED:
        version = in_scope.get(name)
        if version is None:
            lines.append(f"    {name}: NOT IN THE SBOM - not scanned")
            continue
        hits = [f for f in findings if f.package == name]
        verdict = f"{len(hits)} finding(s)" if hits else "scanned, no known advisories"
        lines.append(f"    {name} {version}: {verdict}")
    lines.append("")

    if not findings:
        lines += [
            "  No known advisories against the current dependency tree.",
            "  This means the scan RAN and found nothing - not that it was",
            "  skipped. A scan that cannot run exits 2.",
            "",
        ]
        return "\n".join(lines)

    lines.append(f"  {'package':<24} {'version':<12} {'advisory':<22} {'severity'}")
    lines.append(f"  {'-' * 24} {'-' * 12} {'-' * 22} {'-' * 10}")
    for finding in findings:
        lines.append(
            f"  {finding.package[:24]:<24} {finding.version[:12]:<12} "
            f"{finding.advisory[:22]:<22} {finding.severity}"
        )
        if finding.summary:
            lines.append(f"      {finding.summary[:88]}")
        fix = ", ".join(finding.fixed_in) if finding.has_fix else "NONE PUBLISHED"
        lines.append(f"      fixed in: {fix}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    """Run the scan and report.

    Returns:
        A process exit status.
    """
    parser = argparse.ArgumentParser(description="Scan dependencies against OSV.")
    parser.add_argument("--sbom", type=Path, default=DEFAULT_SBOM)
    parser.add_argument("--json", type=Path, default=None, help="write raw report")
    arguments = parser.parse_args()

    if not arguments.sbom.exists():
        sys.stderr.write(
            f"scan_dependencies: {arguments.sbom} does not exist. Run "
            f"scripts/generate_sbom.py first.\n"
        )
        return 2

    try:
        report = run_scanner(arguments.sbom)
    except RuntimeError as exc:
        sys.stderr.write(
            f"scan_dependencies: THE SCAN DID NOT RUN.\n\n  {exc}\n\n"
            "  Reported as a failure rather than as zero findings: a scan that "
            "could not\n  reach its database and a tree with no advisories must "
            "never look alike.\n"
        )
        return 2

    if arguments.json is not None:
        arguments.json.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    findings = parse_findings(report)
    sys.stdout.write(render(findings, _sbom_packages(arguments.sbom)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
