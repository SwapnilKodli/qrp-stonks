"""Boundaries this module must not cross, asserted rather than trusted.

Four of them, and each fails in a way that ordinary tests would not notice.

**Zero network calls in the default suite.** SEC fair access is a condition of
use. A suite that reaches EDGAR on every run gets the operator's IP blocked, and
the block arrives long after the commit that caused it.

**No HTTP library type on a port surface.** ``urllib`` types stop at
:class:`~qrp.intelligence.filings.UrllibFetcher`. A consumer that could see one
would make swapping the client a domain change.

**No wall clock.** Receipt and recording instants come from the injected
``Clock``, which is what makes the dissemination model replayable.

**``qrp.core`` unchanged.** The kernel's purity scan is a standing gate and this
milestone must not have moved it.
"""

from __future__ import annotations

import ast
import inspect
import os
from pathlib import Path
from typing import Final, get_type_hints

import pytest

import qrp.intelligence.filings as filings_package
from qrp.core.ports.intelligence import EntityResolverPort
from qrp.intelligence.filings import (
    CikResolver,
    EdgarClient,
    EdgarClientError,
    FilingsIngestor,
    HttpResponse,
    UrllibFetcher,
)
from tests.intelligence.filings.conftest import FIXTURE_CIK, LIVE_FLAG

#: Every source file in the package under test.
PACKAGE_SOURCES: Final = sorted(
    Path(str(filings_package.__file__)).parent.rglob("*.py")
)


# --- no network in the default suite ----------------------------------------


def test_the_network_guard_is_active(edgar_client: EdgarClient) -> None:
    """The guard fires when something tries to reach out.

    Asserted rather than assumed: a monkeypatch that silently failed to apply
    would leave the suite one mistake away from live traffic, and nothing would
    say so.
    """
    # A reserved TLD, not the real host: the guard is host-independent, and
    # naming the real one here would put a live URL in a file that does not need
    # it. The cross-source scan in test_access_compliance.py enforces that.
    with pytest.raises(AssertionError, match="outbound HTTP call"):
        UrllibFetcher().get("https://edgar.invalid/submissions/CIK0000320193.json", {})


def test_the_fixture_client_never_touches_the_network(
    edgar_client: EdgarClient,
) -> None:
    """The ordinary path is served entirely from committed data."""
    document = edgar_client.submissions(FIXTURE_CIK)

    assert document["name"] == "FIXTURE INDUSTRIES INC"


def test_no_test_module_points_at_the_real_edgar_host() -> None:
    """Fixtures are served from an origin that cannot resolve.

    A fixture served from a URL that looks live is one keystroke from becoming
    live. ``edgar.invalid`` is in a reserved TLD and can never resolve.
    """
    offenders = [
        path.name
        for path in sorted(Path(__file__).parent.rglob("*.py"))
        if "data.sec.gov" in path.read_text(encoding="utf-8")
        and path.name != Path(__file__).name
    ]

    assert offenders == [], f"{offenders} reference the real EDGAR host"


@pytest.mark.live
@pytest.mark.skipif(
    LIVE_FLAG not in os.environ,
    reason=(
        f"live EDGAR call is opt-in; set {LIVE_FLAG}=1 to enable. Skipped by "
        f"default because SEC fair access is a condition of use, not a "
        f"performance setting (ARCHITECTURE.md 19)."
    ),
)
def test_a_live_edgar_call_is_opt_in() -> None:
    """The only test permitted to reach EDGAR, and it is off by default.

    It exists so the live path is exercisable deliberately — a client nobody has
    ever pointed at the real endpoint is a client that fails the first time it
    matters. It is rate-limited by the same bucket as everything else.
    """
    from qrp.intelligence.filings import EdgarSession

    session = EdgarSession(
        base_url="https://data.sec.gov",
        user_agent="QRP Research (live check) research@example.com",
        requests_per_second=10,
    )
    response = UrllibFetcher().get(
        f"{session.base_url}/submissions/CIK{FIXTURE_CIK}.json",
        {"User-Agent": session.user_agent, "Accept": "application/json"},
    )

    assert response.status in (200, 403, 404)


# --- the port boundary ------------------------------------------------------


def test_no_urllib_type_crosses_the_client_boundary() -> None:
    """``UrllibFetcher.get`` returns the local value type, not a urllib object."""
    hints = get_type_hints(UrllibFetcher.get)

    assert hints["return"] is HttpResponse


def test_the_ingestor_exposes_no_http_type() -> None:
    """Nothing on the ingestion surface names a transport concept."""
    forbidden = {"urllib", "http", "socket", "request", "response"}

    for name, member in inspect.getmembers(FilingsIngestor, inspect.isfunction):
        if name.startswith("_"):
            continue
        rendered = str(get_type_hints(member)).lower()
        assert not (forbidden & set(rendered.split())), (
            f"FilingsIngestor.{name} names a transport type in its signature"
        )


def test_client_failures_are_core_exceptions() -> None:
    """The domain handles a failure without importing the HTTP library."""
    from qrp.core.exceptions import QRPError

    assert issubclass(EdgarClientError, QRPError)


def test_the_resolver_matches_the_declared_port_signature() -> None:
    """``CikResolver.resolve`` accepts what ``EntityResolverPort`` declares.

    Compared by signature rather than by ``isinstance``: the port is not
    ``runtime_checkable``, and structural conformance is what actually matters —
    a resolver the domain can call without knowing which implementation it holds.
    """
    declared = inspect.signature(EntityResolverPort.resolve)
    actual = inspect.signature(CikResolver.resolve)

    assert list(actual.parameters) == list(declared.parameters)
    assert (
        get_type_hints(CikResolver.resolve)["asof"]
        is (get_type_hints(EntityResolverPort.resolve)["asof"])
    )


# --- no wall clock ----------------------------------------------------------


def test_the_package_contains_no_wall_clock_read() -> None:
    """No ``datetime.now`` or ``time.time`` call anywhere in the package.

    An **AST** walk, not a substring search: this package's docstrings discuss
    ``datetime.now()`` precisely in order to forbid it, and a test that could not
    tell a call from a mention would be disabled the moment someone deleted the
    prose. The P2.3 precedent.
    """
    forbidden = {("datetime", "now"), ("time", "time")}
    offenders: list[str] = []

    for path in PACKAGE_SOURCES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            if (
                isinstance(function, ast.Attribute)
                and isinstance(function.value, ast.Name)
                and (function.value.id, function.attr) in forbidden
            ):
                offenders.append(f"{path.name}:{node.lineno}")

    assert offenders == [], (
        f"{offenders} read a wall clock. Time enters through the injected Clock "
        f"and nowhere else; a wall-clock read makes the dissemination model "
        f"unreplayable (ARCHITECTURE.md 8.3)."
    )


def test_no_hardcoded_edgar_host_in_the_package() -> None:
    """The endpoint is settings-driven, so a mirror or a test can redirect it."""
    offenders = [
        path.name
        for path in PACKAGE_SOURCES
        if "https://data.sec.gov" in path.read_text(encoding="utf-8")
    ]

    assert offenders == [], (
        f"{offenders} hardcode the EDGAR host; it belongs in configuration "
        f"(CONTRIBUTING.md 7.1)"
    )


def test_no_hardcoded_user_agent_in_the_package() -> None:
    """Operator identification is configuration, never a literal."""
    offenders = [
        path.name
        for path in PACKAGE_SOURCES
        if "@example." in path.read_text(encoding="utf-8")
        and path.name != "client.py"  # the docstring's illustrative example
    ]

    assert offenders == []


# --- the kernel is untouched ------------------------------------------------


def test_core_purity_is_unchanged() -> None:
    """The kernel's AST purity scan is a standing gate this milestone must clear.

    Asserted here as well as in ``tests/core`` so a failure names the milestone
    that broke it rather than only the file.
    """
    core = Path(str(filings_package.__file__)).parents[3] / "qrp" / "core"

    for path in sorted(core.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("qrp.intelligence"), (
                    f"{path.name} imports qrp.intelligence; core imports nothing "
                    f"internal (contract 1)"
                )
