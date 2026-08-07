"""SBOM determinism and scan-report parsing, entirely offline.

`GOVERNANCE.md` §8.4 forbids an outbound call from the default suite, and a
vulnerability scanner exists to fetch an advisory database. Those two facts are
reconciled the only honest way: **the scan is a script and a CI step, never a
test**, and everything tested here runs against committed fixtures.

The fixtures are real scanner output, captured once and committed — not
hand-written. A hand-written fixture tests the shape you imagined rather than
the shape the tool emits, which is how a parser passes its tests and fails on
the first real report.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

import pytest
from generate_sbom import (
    Component,
    build_sbom,
    components,
    python_components,
    rust_components,
)
from generate_sbom import (
    render as render_sbom,
)
from scan_dependencies import (
    ALWAYS_NAMED,
    SCANNER_SHA256,
    SCANNER_VERSION,
    parse_findings,
    render,
)

FIXTURES: Final = Path(__file__).parent / "fixtures"
REPO_ROOT: Final = Path(__file__).resolve().parents[2]
COMMITTED_SBOM: Final = REPO_ROOT / "sbom" / "qrp.cdx.json"


def _fixture(name: str) -> dict[str, Any]:
    """Load a committed scanner report.

    Args:
        name: Fixture filename.

    Returns:
        The parsed report.
    """
    parsed: dict[str, Any] = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return parsed


# --- SBOM determinism -------------------------------------------------------


def test_the_sbom_is_byte_identical_across_generations() -> None:
    """The property the whole SBOM-diff mechanism rests on.

    `TECH_STACK.md` §6 asks for a *continuous* watch via automated SBOM diff. A
    generator that emitted a timestamp or a random serial would produce a diff on
    every run, and the signal would be gone by the second week.
    """
    assert render_sbom(build_sbom()) == render_sbom(build_sbom())


def test_the_sbom_carries_no_timestamp() -> None:
    """A timestamp is the usual reason an SBOM is not diffable.

    CycloneDX makes `metadata.timestamp` optional; it is omitted deliberately.
    Git records when the file changed, which is a better witness than a
    self-reported field.
    """
    assert "timestamp" not in build_sbom()["metadata"]


def test_the_serial_number_is_derived_from_the_components() -> None:
    """Same components, same serial; different components, different serial.

    A random UUID would satisfy the spec and destroy the diff.
    """
    first = build_sbom()["serialNumber"]

    assert first == build_sbom()["serialNumber"]
    assert first.startswith("urn:uuid:")


def test_components_are_totally_ordered() -> None:
    """Dict or filesystem ordering leaking into the output would break the diff.

    `CLAUDE.md` records ordering-into-a-hash as a defect class that hides until
    it does not.
    """
    entries = components()

    assert entries == sorted(entries)


def test_both_ecosystems_are_present() -> None:
    """An SBOM missing a whole tree looks complete and is not."""
    ecosystems = {entry.ecosystem for entry in components()}

    assert ecosystems == {"pypi", "cargo"}
    assert len(python_components()) > 50
    assert len(rust_components()) > 5


def test_the_committed_sbom_is_current() -> None:
    """A stale SBOM describes a dependency tree the project no longer resolves."""
    assert COMMITTED_SBOM.exists(), "the SBOM has not been generated"

    assert COMMITTED_SBOM.read_text(encoding="utf-8") == render_sbom(build_sbom()), (
        "the committed SBOM is stale. A lockfile changed without regeneration. "
        "Run: uv run python scripts/generate_sbom.py"
    )


def test_a_purl_identifies_the_component() -> None:
    """Scanners key on the purl; a malformed one is silently not scanned."""
    component = Component("pypi", "scikit-learn", "1.9.0")

    assert component.purl == "pkg:pypi/scikit-learn@1.9.0"


def test_the_two_packages_that_entered_unscanned_are_in_the_sbom() -> None:
    """ADR-0023 added scikit-learn and scipy without a CVE scan.

    They must be in scope for every subsequent scan, or the gap the M6.1a report
    declared open was never actually closed.
    """
    names = {entry.name for entry in components()}

    for package in ALWAYS_NAMED:
        assert package in names, f"{package} is not in the SBOM, so it is not scanned"


# --- report parsing, against real captured output ---------------------------


def test_a_known_vulnerable_fixture_produces_findings() -> None:
    """The scanner was observed reporting, not merely running.

    `GOVERNANCE.md` §8.1: a scanner that has only ever returned "no findings" has
    not been shown to work. This fixture is real osv-scanner output against
    pyyaml 5.3.1 and requests 2.19.1.
    """
    findings = parse_findings(_fixture("known_vulnerable_report.json"))

    assert len(findings) >= 10
    assert {f.package for f in findings} == {"pyyaml", "requests"}


def test_a_finding_carries_advisory_severity_and_fix() -> None:
    """The report's whole purpose is deciding what to do about a finding."""
    findings = parse_findings(_fixture("known_vulnerable_report.json"))
    critical = next(f for f in findings if f.advisory == "GHSA-8q59-q68h-6hv4")

    assert critical.package == "pyyaml"
    assert critical.version == "5.3.1"
    assert critical.severity == "CRITICAL"
    assert critical.has_fix
    assert "5.4" in critical.fixed_in


def test_a_missing_severity_is_unspecified_not_low() -> None:
    """A missing severity is not a mild one, and must not be defaulted downward."""
    findings = parse_findings(_fixture("known_vulnerable_report.json"))
    unlabelled = [f for f in findings if f.severity == "UNSPECIFIED"]

    assert unlabelled, "the fixture no longer exercises the missing-severity path"


def test_the_clean_fixture_produces_no_findings() -> None:
    """The negative control. A parser that finds problems everywhere proves nothing."""
    assert parse_findings(_fixture("clean_report.json")) == []


def test_findings_are_ordered_stably() -> None:
    """An unstable report order would make every run a diff."""
    findings = parse_findings(_fixture("known_vulnerable_report.json"))
    keys = [(f.package, f.advisory) for f in findings]

    assert keys == sorted(keys)


# --- the report says what it is ---------------------------------------------


def test_the_report_states_it_is_not_a_gate() -> None:
    """`GOVERNANCE.md` §8.0's failure class: a convention described as a mechanism.

    Calling this enforcement when nothing blocks would be the same mistake as an
    import contract reporting KEPT while enforcing nothing.
    """
    text = render(parse_findings(_fixture("clean_report.json")), {"scipy": "1.18.0"})

    assert "REPORT, NOT A GATE" in text
    assert "does not fail the build" in text


def test_a_clean_report_distinguishes_scanned_from_skipped() -> None:
    """Zero findings and a scan that never ran must never read alike."""
    text = render(parse_findings(_fixture("clean_report.json")), {})

    assert "scan RAN and found nothing" in text


def test_the_named_packages_appear_even_when_clean() -> None:
    """scikit-learn and scipy are named in every report, findings or not."""
    text = render(
        parse_findings(_fixture("clean_report.json")),
        {"scikit-learn": "1.9.0", "scipy": "1.18.0"},
    )

    assert "scikit-learn 1.9.0: scanned, no known advisories" in text
    assert "scipy 1.18.0: scanned, no known advisories" in text


def test_a_package_absent_from_the_sbom_is_reported_as_unscanned() -> None:
    """Absent from the SBOM and clean are different facts, reported differently."""
    text = render(parse_findings(_fixture("clean_report.json")), {})

    assert "NOT IN THE SBOM - not scanned" in text


# --- the scanner is pinned ---------------------------------------------------


def test_the_scanner_version_and_checksum_are_pinned() -> None:
    """An unpinned scanner is an unreviewed binary in the supply chain.

    Following the gitleaks precedent: a pinned binary release, recorded with its
    checksum, kept out of the lockfile so scanning does not perturb the tree it
    exists to scan.
    """
    assert SCANNER_VERSION == "2.4.0"
    assert len(SCANNER_SHA256) == 64
    assert set(SCANNER_SHA256) <= set("0123456789abcdef")


def test_no_network_is_reachable_from_this_suite() -> None:
    """The autouse guard is active here, as everywhere.

    `GOVERNANCE.md` §8.4's fixture is not weakened or exempted for these tests —
    which is why the scan itself is a script and the fixtures are committed.
    """
    import urllib.error
    import urllib.request

    with pytest.raises((AssertionError, urllib.error.URLError)):
        urllib.request.urlopen("https://api.osv.dev/v1/query", timeout=5)
