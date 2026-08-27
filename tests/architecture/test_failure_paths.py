"""A gate's reporting path is its least-exercised code. This exercises it.

A failure branch runs only when something is already wrong, so a defect there
survives every green run — and does maximum damage, because **a gate that
crashes is indistinguishable from a tooling error**. In CI that gets retried, or
dismissed as flakiness, or read as *"the check is broken"* rather than *"the
check is telling you something"*.

M-GATE.6 drove every gate's failure path with hostile input: a path outside the
repository, bytes cp1252 cannot decode, a missing file, an empty file, and a
long Windows path. Nine cells produced a traceback. Each is fixed here by
**naming the exception** — never by broadening a handler, which would convert
every future defect into a tidy exit 2.

The probe had a defect of its own worth recording: ``setattr`` on a *missing*
attribute silently succeeds, so patching ``COVERAGE_JSON`` (the real name is
``DEFAULT_REPORT``) left four gates running against the real files and reporting
OK. That looked like a wrong-verdict finding twice over and was an artefact both
times. The tests below patch only attributes that exist, and would fail loudly
if a name were wrong.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path
from types import ModuleType

import check_contract_pin
import check_critical_coverage
import check_doc_integrity
import check_performance_budgets
import check_tier_gating
import generate_sbom
import pytest
import verify_cold_clone

from tests.architecture import claim_surface

#: Byte 0x81 is UNDEFINED in cp1252 and invalid as a UTF-8 start byte, so it
#: raises on decode. A box-drawing character would decode to mojibake WITHOUT
#: raising — M-AUDIT.1's first cp1252 test used one and passed against the
#: reintroduced defect.
UNDECODABLE: bytes = b"\x81\x92 hostile\n"


@pytest.fixture
def hostile(tmp_path: Path) -> dict[str, Path]:
    """Build the hostile inputs once.

    Args:
        tmp_path: Scratch tree.

    Returns:
        Named paths: outside, empty, undecodable, deep.
    """
    empty = tmp_path / "empty.json"
    empty.write_text("", encoding="utf-8")
    undecodable = tmp_path / "héllo–─.toml"
    undecodable.write_bytes(UNDECODABLE)
    deep = tmp_path / ("d" * 120) / ("f" * 120 + ".json")
    deep.parent.mkdir(parents=True, exist_ok=True)
    return {
        "outside": tmp_path / "gone.json",
        "empty": empty,
        "undecodable": undecodable,
        "deep": deep,
    }


# --- coverage floors ---------------------------------------------------------


@pytest.mark.parametrize("case", ["empty", "undecodable"])
def test_an_unparseable_coverage_report_is_refused(
    case: str,
    hostile: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A report that exists but will not parse is a failure, not a traceback.

    A pytest run killed mid-write leaves exactly this. Before M-GATE.6 it
    escaped as ``json.decoder.JSONDecodeError``.

    Args:
        case: Which hostile input.
        hostile: The inputs.
        monkeypatch: Sets argv.
        capsys: Captures the report.
    """
    monkeypatch.setattr(sys, "argv", ["x", "--report", str(hostile[case])])

    assert check_critical_coverage.main() == 2
    assert "UNREADABLE" in capsys.readouterr().err


@pytest.mark.parametrize("case", ["outside", "deep"])
def test_a_missing_coverage_report_is_refused(
    case: str, hostile: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Absent and unparseable are different failures and both are failures.

    Args:
        case: Which hostile input.
        hostile: The inputs.
        monkeypatch: Sets argv.
    """
    monkeypatch.setattr(sys, "argv", ["x", "--report", str(hostile[case])])

    assert check_critical_coverage.main() == 2


# --- performance budgets -----------------------------------------------------


@pytest.mark.parametrize("case", ["outside", "empty", "undecodable", "deep"])
def test_every_bad_benchmark_report_is_refused(
    case: str, hostile: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Missing, empty, undecodable and deeply-nested all exit non-zero.

    Args:
        case: Which hostile input.
        hostile: The inputs.
        monkeypatch: Sets argv.
    """
    monkeypatch.setattr(sys, "argv", ["x", "--report", str(hostile[case])])

    assert check_performance_budgets.main() == 2


# --- the SBOM ----------------------------------------------------------------


@pytest.mark.parametrize("case", ["outside", "undecodable"])
def test_an_unreadable_lockfile_refuses_the_sbom(
    case: str, hostile: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An SBOM missing a whole ecosystem is worse than no SBOM.

    ``PYTHON_LOCK``, not ``UV_LOCK`` — patching the wrong name is how the probe
    reported this gate as passing when it had never been redirected at all.

    Args:
        case: Which hostile input.
        hostile: The inputs.
        monkeypatch: Redirects the lockfile and sets argv.
    """
    assert hasattr(generate_sbom, "PYTHON_LOCK")
    monkeypatch.setattr(generate_sbom, "PYTHON_LOCK", hostile[case])
    monkeypatch.setattr(sys, "argv", ["x", "--check"])

    assert generate_sbom.main() == 2


# --- the contract pin --------------------------------------------------------


def test_an_undecodable_contract_file_is_refused(
    hostile: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """``UnicodeDecodeError`` is a ``ValueError``, not an ``OSError``.

    That is precisely why it escaped the handler, which caught
    ``(SurfaceError, OSError)``.

    Args:
        hostile: The inputs.
        monkeypatch: Redirects the parser and sets argv.
    """
    monkeypatch.setattr(claim_surface, "CONTRACTS", hostile["undecodable"])
    monkeypatch.setattr(sys, "argv", ["x"])

    assert check_contract_pin.main() == 2


# --- documentation -----------------------------------------------------------


def test_an_undecodable_document_is_reported_not_crashed_on(
    hostile: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """One broken file must not hide every link problem in the tree.

    Args:
        hostile: The inputs.
        monkeypatch: Redirects the scanned source list.
    """
    monkeypatch.setattr(
        check_doc_integrity, "markdown_link_sources", lambda: [hostile["undecodable"]]
    )

    findings = check_doc_integrity.undecodable_documents()

    assert len(findings) == 1
    assert hostile["undecodable"].name in findings[0]


def test_a_valid_document_is_not_reported_as_undecodable() -> None:
    """The negative control. An audit that flags everything gets ignored."""
    assert check_doc_integrity.undecodable_documents() == []


# --- the fallback idiom itself -----------------------------------------------


@pytest.mark.parametrize(
    "module",
    [check_doc_integrity, generate_sbom, check_tier_gating],
    ids=lambda m: m.__name__,
)
def test_the_named_fallback_renders_a_path_outside_the_repository(
    module: ModuleType, tmp_path: Path
) -> None:
    """One idiom, three scripts, and it must not raise on an outside path.

    These are separate top-level scripts with no shared module, so the idiom is
    duplicated by necessity. A second, *different* idiom would not be — and
    `tests/architecture/test_relative_path_fallbacks.py` is what keeps a fourth
    script from inventing one.

    Args:
        module: The script under test.
        tmp_path: A path outside the repository.
    """
    outside = tmp_path / "somewhere.txt"

    assert module._named(outside) == "somewhere.txt"


@pytest.mark.parametrize(
    "module",
    [check_doc_integrity, generate_sbom, check_tier_gating],
    ids=lambda m: m.__name__,
)
def test_the_named_fallback_still_relativises_an_inside_path(
    module: ModuleType,
) -> None:
    """The control. A fallback that always falls back reports nothing useful.

    Args:
        module: The script under test.
    """
    inside = module.REPO_ROOT / "docs" / "index.md"

    assert module._named(inside) == "docs/index.md"


# --- defect 43's rendering half ----------------------------------------------


def _cp1252_stream() -> io.TextIOWrapper:
    """Build a real cp1252 console stream.

    Returns:
        A ``TextIOWrapper`` that raises on a character cp1252 cannot encode.
    """
    return io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")


def test_a_cp1252_console_cannot_carry_the_report_unaided() -> None:
    """Establish the hazard is real before asserting the fix.

    Without this the test below could pass on a stream that never had a problem.
    """
    stream = _cp1252_stream()

    with pytest.raises(UnicodeEncodeError):
        stream.write("─– stage output\n")


def test_force_utf8_stdout_makes_the_report_survivable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**Defect 43's rendering half**, closed.

    The reconfigure was previously inline in ``main``, and pytest replaces
    ``sys.stdout`` with a capture object that is not a ``TextIOWrapper`` — so
    the branch never ran under test and nothing asserted it. Extracting it makes
    it reachable with a stream built for the purpose.

    Args:
        monkeypatch: Substitutes stdout.
    """
    stream = _cp1252_stream()
    monkeypatch.setattr(sys, "stdout", stream)

    assert verify_cold_clone.force_utf8_stdout() is True
    assert stream.encoding == "utf-8"

    stream.write("─– stage output\n")
    stream.flush()


def test_force_utf8_stdout_reports_when_it_cannot_act(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stream it cannot reconfigure returns False rather than raising.

    Args:
        monkeypatch: Substitutes stdout with a non-wrapper.
    """
    monkeypatch.setattr(sys, "stdout", io.StringIO())

    assert verify_cold_clone.force_utf8_stdout() is False


# --- a floor's declared service dependency (M-PERF.2 U3) ---------------------
#
# The failure this closes was not a crash. It was worse: a clean, confident,
# WRONG number. `qrp/experiment_tracking/client.py` read 31.48% against a 40%
# floor and `scripts/migrate_clickhouse.py` 80.98% against 97%, because the run
# had no MLflow and no ClickHouse and the tests covering those lines skipped.
# Both were reported as coverage regressions, which sends the reader to profile
# code that is fine -- the same class as comparing benchmark medians across two
# machines and believing the verdict.

DEPENDENT_FLOORS = tuple(
    critical for critical in check_critical_coverage.CRITICAL_PATHS if critical.requires
)


def _below_every_floor() -> dict[str, float]:
    """Build a coverage report that would breach every dependent floor.

    Deliberately below all of them, so a floor that is *measured* rather than
    refused produces a visible failure line. That is what makes the two
    directions distinguishable.

    Returns:
        Per-file coverage percentages.
    """
    return {
        f"{critical.prefix}measured.py"
        if critical.prefix.endswith("/")
        else critical.prefix: 0.0
        for critical in DEPENDENT_FLOORS
    }


def test_some_floor_actually_declares_a_dependency() -> None:
    """Non-vacuity. With no dependent floors, both probes below prove nothing."""
    assert DEPENDENT_FLOORS, (
        "no floor declares a service dependency, so the refusal path is "
        "unreachable and the two probes below pass while measuring nothing"
    )


def test_a_floor_whose_dependency_is_absent_is_refused_not_measured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PROBE, absent direction. Refused, and NOT reported as a low number.

    Args:
        monkeypatch: Removes the service variables.
    """
    for critical in DEPENDENT_FLOORS:
        for need in critical.requires:
            monkeypatch.delenv(need.variable, raising=False)

    failures, _unmatched, refusals = check_critical_coverage.evaluate(
        _below_every_floor()
    )

    assert len(refusals) == len(DEPENDENT_FLOORS)
    for critical in DEPENDENT_FLOORS:
        assert any(critical.prefix in refusal for refusal in refusals)
        assert not any(critical.prefix in failure for failure in failures), (
            f"{critical.prefix} was reported as a coverage regression while its "
            f"dependency was absent. That number is a misconfiguration, not a "
            f"measurement."
        )


def test_the_same_floors_are_measured_once_the_dependency_is_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PROBE, present direction. The control that stops the refusal being always-on.

    Same floors, same report, only the environment differs — and now the low
    numbers DO produce failures. Without this half, a refusal that fired
    unconditionally would look identical to one that fires correctly.

    Args:
        monkeypatch: Supplies the service variables.
    """
    for critical in DEPENDENT_FLOORS:
        for need in critical.requires:
            monkeypatch.setenv(need.variable, "configured-for-this-test")

    failures, _unmatched, refusals = check_critical_coverage.evaluate(
        _below_every_floor()
    )

    assert refusals == []
    for critical in DEPENDENT_FLOORS:
        assert any(critical.prefix in failure for failure in failures), (
            f"{critical.prefix} produced no failure line even at 0% coverage "
            f"with its dependency present, so this floor enforces nothing"
        )


def test_a_blank_variable_counts_as_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """``QRP_MLFLOW_URL=`` is not a configured service.

    An empty string is what a workflow leaves behind when a secret or an output
    fails to interpolate, and it is exactly the case where a silent low number
    would be most convincing.

    Args:
        monkeypatch: Sets the variable blank.
    """
    monkeypatch.setenv(check_critical_coverage.MLFLOW.variable, "   ")

    assert check_critical_coverage.MLFLOW.available() is False


def test_the_refusal_names_the_service_and_how_to_supply_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refusal the reader cannot act on is a failure with extra steps.

    Args:
        monkeypatch: Removes the service variables.
    """
    for critical in DEPENDENT_FLOORS:
        for need in critical.requires:
            monkeypatch.delenv(need.variable, raising=False)

    _failures, _unmatched, refusals = check_critical_coverage.evaluate(
        _below_every_floor()
    )
    rendered = "\n".join(refusals)

    for critical in DEPENDENT_FLOORS:
        for need in critical.requires:
            assert need.service in rendered
            assert need.variable in rendered
            assert need.provision in rendered
