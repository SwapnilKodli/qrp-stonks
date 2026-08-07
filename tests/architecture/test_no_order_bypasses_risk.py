"""Standing gate: every order path must traverse the independent Risk Engine.

Governing rules:
    - ARCHITECTURE.md 9.1: "The Risk Engine is a separate module with veto
      authority, invoked by the runtime around every order. Strategies cannot
      import or disable it."
    - ARCHITECTURE.md 4.10: strategies and portfolio NEVER import risk; the
      runtime routes every order through it. "Property test: no order path
      bypasses ``evaluate``."
    - skill.md 10 and 16: survival dominates growth, and the risk veto is never
      inside the strategy code path so it can always say no.
    - CONTRIBUTING.md 12 and 17: the no-order-bypasses-Risk test is one of the
      five mandatory, non-negotiable CI gates.

Activating milestone:
    ROADMAP.md P7.1 T6 ("activate the 'no order path bypasses Risk' CI test from
    P0"). The gate is authored here in ROADMAP.md P0 M0.1 and skipped only because
    qrp/risk, qrp/execution, qrp/live and qrp/paper contain no code yet. It must
    remain COLLECTED — visible in ``pytest --collect-only`` — so the gate exists
    before the code it guards.

Scope of this check. This is the structural necessary condition: any module that
reaches the execution port must also reach the risk port. P7.1 additionally adds
the exhaustive Hypothesis property test over the order finite-state machine, which
is the sufficient condition. Both are required; neither replaces the other.

The complementary static guarantee is already ACTIVE: ``.importlinter`` contracts 3
and 6 make qrp.risk and qrp.execution unreachable from qrp.strategies today.
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# The runtime packages permitted to submit orders at all (ARCHITECTURE.md 5.2/5.3):
# live and paper wiring, and the backtester, which shares the same ExecutionPort.
ORDER_SUBMITTING_PACKAGES = ("live", "paper", "backtesting", "execution")

# Sentinels for the single execution abstraction and the risk veto. These are the
# names declared as Protocols in qrp/core/ports.py by ROADMAP.md P1.1 T4.
EXECUTION_SUBMIT_MARKER = "ExecutionPort"
RISK_EVALUATE_MARKER = "RiskPort"

ACTIVATION_REASON = (
    "Activated in ROADMAP P7.1 — target code does not yet exist "
    "(qrp/risk, qrp/execution, qrp/live and qrp/paper are empty namespaces)"
)


def _modules_referencing(package: str, marker: str, root: Path = REPO_ROOT) -> set[str]:
    """Return modules within a package whose source references ``marker``.

    **Discovery is a raw substring match over source text**, not a structural
    one. That is recorded here rather than silently relied on: the marker would
    match inside a comment, a docstring or a string literal, and a module could
    satisfy the risk half by mentioning ``RiskPort`` in prose. Changing this
    changes what the guard asserts and is above Tier 2 (GOVERNANCE.md 8.10);
    M-GATE.2 recorded it and did not touch it.

    Args:
        package: Package name directly beneath ``qrp/``.
        marker: Symbol name to look for in the module source.
        root: Tree to scan. Parameterised so a fixture tree runs through the
            SAME code path as the real one.

    Returns:
        Relative paths of the matching modules.
    """
    matches: set[str] = set()
    base = root / "qrp" / package
    if not base.exists():
        return matches
    for path in sorted(base.rglob("*.py")):
        if marker in path.read_text(encoding="utf-8"):
            matches.add(str(path.relative_to(root)))
    return matches


def candidate_count(root: Path = REPO_ROOT) -> int:
    """Return how many order-submitting modules this guard actually inspects.

    Not the file count. The assertion is ``submitters - risk_aware``; when
    ``submitters`` is empty the difference is empty **whatever risk_aware
    contains**, so the guard cannot fail. Four docstring-only ``__init__.py``
    files give four files and **zero candidates**.

    Args:
        root: Tree to scan.

    Returns:
        The number of modules referencing the execution port.
    """
    return sum(
        len(_modules_referencing(package, EXECUTION_SUBMIT_MARKER, root))
        for package in ORDER_SUBMITTING_PACKAGES
    )


def require_non_vacuous(root: Path = REPO_ROOT) -> None:
    """Refuse to report a pass over an empty scope.

    Same refusal as ``check_gate_parity.main()`` makes when an extractor returns
    nothing. Runs only when the guard is ACTIVATED; while skipped it is never
    reached, which is correct — today the scope is legitimately empty because
    qrp/risk, qrp/execution, qrp/live and qrp/paper hold no code.

    Args:
        root: Tree to scan.

    Raises:
        AssertionError: If no module in scope reaches the execution port.
    """
    count = candidate_count(root)
    assert count > 0, (
        f"the no-order-bypasses-Risk guard found {count} modules referencing "
        f"{EXECUTION_SUBMIT_MARKER} across {ORDER_SUBMITTING_PACKAGES}. The "
        f"assertion is `submitters - risk_aware`, so an empty submitters set "
        f"makes it trivially true whatever risk_aware holds -- the guard reports "
        f"green having checked nothing. If those packages are still empty this "
        f"gate is not ready to activate; if they are not, the scan is looking in "
        f"the wrong place."
    )


@pytest.mark.skip(reason=ACTIVATION_REASON)
def test_every_order_submitting_module_also_invokes_risk() -> None:
    """No module may reach the execution port without reaching the risk port."""
    require_non_vacuous()

    bypassing: set[str] = set()
    for package in ORDER_SUBMITTING_PACKAGES:
        submitters = _modules_referencing(package, EXECUTION_SUBMIT_MARKER)
        risk_aware = _modules_referencing(package, RISK_EVALUATE_MARKER)
        bypassing |= submitters - risk_aware

    assert not bypassing, (
        f"these modules reach {EXECUTION_SUBMIT_MARKER} without reaching "
        f"{RISK_EVALUATE_MARKER}: {sorted(bypassing)}. The Risk Engine holds a "
        f"non-bypassable veto and is invoked by the runtime around every order "
        f"(ARCHITECTURE.md 9.1). Route the order through Risk; do not widen the "
        f"limit and do not add an exemption."
    )
