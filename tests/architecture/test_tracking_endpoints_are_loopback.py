"""Standing gate: no test may point a tracking endpoint at a non-loopback host.

Why this gate exists, stated as a measurement rather than a worry
----------------------------------------------------------------

``tests/conftest.py``'s ``refuse_network`` fixture patches
``urllib.request.urlopen``, and its own docstring names its bound: *"a future
dependency bringing its own transport would not be caught here, and this fixture
would need extending."*

ROADMAP.md P12.4 U1.4 measured that dependency arriving. The MLflow client uses
``requests``, and a full round trip -- create experiment, create run, log
parameters, log metrics, terminate, read back -- was observed against a live
server with **zero** interceptions at the guard's chokepoint. That measurement is
asserted directly in
``tests/experiment_tracking/test_client.py::test_the_mlflow_client_does_not_pass_through_the_network_guard``.

Widening ``refuse_network`` itself is ADR-0027, which is **Tier 4 and Proposed**;
it also amends ``GOVERNANCE.md`` 8.4, so it is not available without a signature.
This gate closes the specific exposure P12.4 opens without touching either: it
makes a non-loopback tracking endpoint **unrepresentable in the suite**, so there
is no value the unguarded transport could carry outward.

It is deliberately narrow. It says nothing about ``requests`` in general and
claims nothing about transports other than the one this milestone introduced.
Overclaiming here would be the same defect as a guard that reports green while
measuring something else.
"""

from __future__ import annotations

import ast
import urllib.parse
from pathlib import Path
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.endpoint import TrackingEndpoint

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

TESTS_ROOT: Final = REPO_ROOT / "tests"

#: The constructor whose argument this gate inspects.
ENDPOINT_TYPE: Final = "TrackingEndpoint"

#: Hosts a test may reach. The same set ``refuse_network`` permits, kept in step
#: with it deliberately: a gate that permitted more than the fixture does would
#: be quietly authorising what the fixture refuses.
LOOPBACK_HOSTS: Final = frozenset({"localhost", "127.0.0.1", "::1"})


def _endpoint_literals(path: Path) -> list[str]:
    """Return every string literal passed to ``TrackingEndpoint`` in one module.

    Only literals. A call whose argument is a name or a subscript -- the
    ``os.environ[...]`` form the live fixtures use -- is not inspectable here and
    is covered at runtime instead, by the fixture's own refusal.

    Args:
        path: Python source file to scan.

    Returns:
        The literal URIs, in source order.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = (
            func.attr
            if isinstance(func, ast.Attribute)
            else func.id
            if isinstance(func, ast.Name)
            else None
        )
        if name != ENDPOINT_TYPE:
            continue
        found.extend(
            argument.value
            for argument in node.args
            if isinstance(argument, ast.Constant) and isinstance(argument.value, str)
        )
    return found


def _reaches_outward(uri: str) -> bool:
    """Return whether this literal could actually carry a request off the machine.

    Constructed through the REAL type rather than by re-parsing the URI here. A
    literal the constructor refuses -- ``databricks://``, ``file://``, a scheme
    with no host -- appears in this suite precisely to prove it is refused, and
    flagging those would make the gate fire on its own negative controls. G1's
    demonstration standard names that failure directly: a rule with no negative
    control produces false positives, and *"a checker that flags everything gets
    switched off"*.

    Args:
        uri: The literal.

    Returns:
        ``True`` if the endpoint constructs and its host is not loopback.
    """
    try:
        endpoint = TrackingEndpoint(uri)
    except InvariantViolationError:
        return False
    return (urllib.parse.urlsplit(endpoint.uri).hostname or "") not in LOOPBACK_HOSTS


def scan(root: Path = TESTS_ROOT) -> dict[str, list[str]]:
    """Find every non-loopback tracking endpoint literal beneath ``root``.

    Args:
        root: Tree to scan. Parameterised so a planted fixture is scanned by the
            SAME code path the real tree is -- a probe against a
            reimplementation would prove something about the reimplementation.

    Returns:
        A mapping of file name to the offending URIs.
    """
    offenders: dict[str, list[str]] = {}
    if not root.exists():
        return offenders
    for path in sorted(root.rglob("*.py")):
        outside = [uri for uri in _endpoint_literals(path) if _reaches_outward(uri)]
        if outside:
            offenders[path.name] = outside
    return offenders


def candidate_count(root: Path = TESTS_ROOT) -> int:
    """Return how many endpoint literals this gate actually inspects.

    A gate over an empty scope passes vacuously -- it reports green having
    checked nothing, which is indistinguishable from success and is the reason
    the failure mode survives (``GOVERNANCE.md`` 8.1).

    Args:
        root: Tree to scan.

    Returns:
        The number of CONSTRUCTIBLE literals in scope. Literals the type refuses
        are excluded: they are negative controls, and counting them would let
        this gate report a healthy scope made entirely of things it can never
        flag -- vacuity wearing a number.
    """
    if not root.exists():
        return 0
    total = 0
    for path in sorted(root.rglob("*.py")):
        for uri in _endpoint_literals(path):
            try:
                TrackingEndpoint(uri)
            except InvariantViolationError:
                continue
            total += 1
    return total


def test_no_test_points_a_tracking_endpoint_outside_loopback() -> None:
    """The MLflow client escapes ``refuse_network``; nothing may aim it outward."""
    count = candidate_count()
    assert count > 0, (
        f"this gate inspected {count} TrackingEndpoint literals. A guard over an "
        f"empty scope reports green having checked nothing. If the tracking "
        f"tests have moved, the scan is looking in the wrong place."
    )

    offenders = scan()

    assert not offenders, (
        f"a test constructs a tracking endpoint outside loopback: {offenders}. "
        f"The MLflow client uses `requests`, which tests/conftest.py's "
        f"refuse_network guard does not intercept -- measured at ROADMAP.md "
        f"P12.4 U1.4 -- so such a call would leave the machine unobserved. "
        f"Permitted hosts: {sorted(LOOPBACK_HOSTS)}."
    )


def test_the_gate_fires_on_a_planted_outward_endpoint(tmp_path: Path) -> None:
    """Observe it failing, rather than trusting that it would.

    Scanned through :func:`scan` itself, parameterised on ``root``, so this
    exercises the SAME code path the real tree does. A probe against a
    reimplementation would prove something about the reimplementation.
    """
    planted = tmp_path / "test_planted.py"
    planted.write_text(
        "from qrp.experiment_tracking.endpoint import TrackingEndpoint\n"
        "endpoint = TrackingEndpoint('https://mlflow.example.com')\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {"test_planted.py": ["https://mlflow.example.com"]}


def test_the_gate_passes_on_a_planted_loopback_endpoint(tmp_path: Path) -> None:
    """The negative control G1's demonstration standard requires.

    Both halves are mandatory: *"observed to fail on the input it newly catches,
    and observed to pass on a negative control that it must not catch."* Without
    this, a gate that flagged every endpoint would satisfy the test above.
    """
    planted = tmp_path / "test_planted.py"
    planted.write_text(
        "from qrp.experiment_tracking.endpoint import TrackingEndpoint\n"
        "endpoint = TrackingEndpoint('http://localhost:5000')\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {}


def test_a_refused_scheme_is_not_reported_as_reaching_outward(tmp_path: Path) -> None:
    """The gate must not fire on this suite's own negative controls.

    ``databricks://`` appears in ``tests/experiment_tracking/test_endpoint.py``
    precisely to prove it is refused. A gate that flagged it would be firing on
    the evidence that the affordance is closed.
    """
    planted = tmp_path / "test_planted.py"
    planted.write_text(
        "from qrp.experiment_tracking.endpoint import TrackingEndpoint\n"
        "TrackingEndpoint('databricks://workspace')\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {}
