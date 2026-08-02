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


def _modules_referencing(package: str, marker: str) -> set[str]:
    """Return modules within a package whose source references ``marker``.

    Args:
        package: Package name directly beneath ``qrp/``.
        marker: Symbol name to look for in the module source.

    Returns:
        Repository-relative paths of the matching modules.
    """
    matches: set[str] = set()
    for path in sorted((REPO_ROOT / "qrp" / package).rglob("*.py")):
        if marker in path.read_text(encoding="utf-8"):
            matches.add(str(path.relative_to(REPO_ROOT)))
    return matches


@pytest.mark.skip(reason=ACTIVATION_REASON)
def test_every_order_submitting_module_also_invokes_risk() -> None:
    """No module may reach the execution port without reaching the risk port."""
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
