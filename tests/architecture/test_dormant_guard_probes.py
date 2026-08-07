"""Firing probes for the two dormant guards, and proof neither passes vacuously.

The anti-deployment and no-order-bypasses-Risk guards enforce `governance.md`
§9's two red lines — *production never modifies itself* and *every order path
traverses Risk*. Both have been collected-and-skipped since Phase 0. **Neither
had ever been observed to fail**, which by §8.1's own definition makes them
assertions rather than gates.

Two things are established here.

**They fire.** Each guard's real scan function is run against a synthetic tree
that violates it, and observed failing — with a negative control, because a
probe that fails on everything proves nothing. The fixture is scanned by the
**same code path** the real tree uses, parameterised by root: a probe against a
reimplementation would prove something about the reimplementation.

**They currently pass vacuously, and that is now refused on activation.** The
anti-deployment guard inspects `ast.Call` nodes and the research-side packages
hold twelve docstring-only `__init__.py` files — **zero call expressions**. The
no-order guard's assertion is ``submitters - risk_aware``, and ``submitters`` is
**empty**, so the difference is empty whatever the other set holds. Both are
structurally incapable of failing today. That is legitimate — the code they
guard does not exist yet — but it must not be reported as a pass once they are
activated, which is what ``require_non_vacuous`` now prevents.

Following ``_mutation.py``: the real tree is never touched, every fixture lives
under ``tmp_path`` or ``tests/``, and nothing here is importable from ``qrp``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .test_anti_deployment import (
    ALIAS_WRITING_CALLS,
    RESEARCH_SIDE_PACKAGES,
    _scan_package,
)
from .test_anti_deployment import candidate_count as alias_candidates
from .test_anti_deployment import require_non_vacuous as alias_non_vacuous
from .test_no_order_bypasses_risk import (
    EXECUTION_SUBMIT_MARKER,
    ORDER_SUBMITTING_PACKAGES,
    RISK_EVALUATE_MARKER,
    _modules_referencing,
)
from .test_no_order_bypasses_risk import candidate_count as order_candidates
from .test_no_order_bypasses_risk import require_non_vacuous as order_non_vacuous

REPO_ROOT = Path(__file__).resolve().parents[2]


def _package(root: Path, name: str, body: str) -> Path:
    """Write a synthetic package under a scratch root.

    Args:
        root: Scratch tree root.
        name: Package name beneath ``qrp/``.
        body: Module source.

    Returns:
        The written module path.
    """
    package = root / "qrp" / name
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text('"""Fixture."""\n', encoding="utf-8")
    module = package / "promoter.py"
    module.write_text(body, encoding="utf-8")
    return module


# --- the anti-deployment guard fires ----------------------------------------

#: A research-side module that promotes a model. This is the act
#: `skill.md` Axiom 6 forbids: the learning plane proposing AND disposing.
_ALIAS_WRITE = '''"""Fixture: a learning-plane module that promotes a model."""

import mlflow


def promote(version: str) -> None:
    """Move the champion alias. Exactly what ARCHITECTURE.md 18.1 forbids."""
    client = mlflow.MlflowClient()
    client.set_registered_model_alias("qrp-model", "champion", version)
'''

#: The same module with the promotion removed. Reads the registry, writes nothing.
_ALIAS_CLEAN = '''"""Fixture: a learning-plane module that only observes."""

import mlflow


def inspect(version: str) -> str:
    """Read the registry. Proposing is permitted; disposing is not."""
    client = mlflow.MlflowClient()
    return str(client.get_model_version("qrp-model", version))
'''


def test_the_anti_deployment_guard_fails_on_a_registry_alias_write(
    tmp_path: Path,
) -> None:
    """SV-1. The guard observed failing on the input it exists to catch.

    Args:
        tmp_path: Scratch tree.
    """
    _package(tmp_path, "learning", _ALIAS_WRITE)

    offenders = _scan_package("learning", root=tmp_path)

    assert offenders, (
        "the anti-deployment guard did not detect a registry-alias write. It has "
        "never been observed to fail on the real tree, so this probe is the only "
        "evidence it enforces anything."
    )
    assert "set_registered_model_alias" in next(iter(offenders.values()))


def test_the_anti_deployment_guard_passes_its_negative_control(
    tmp_path: Path,
) -> None:
    """The control. A probe that fails on everything proves nothing.

    Args:
        tmp_path: Scratch tree.
    """
    _package(tmp_path, "learning", _ALIAS_CLEAN)

    assert _scan_package("learning", root=tmp_path) == {}


@pytest.mark.parametrize("call", sorted(ALIAS_WRITING_CALLS))
def test_every_forbidden_alias_call_is_detected(call: str, tmp_path: Path) -> None:
    """Each name in the forbidden set is caught, not just the first.

    The set is closed: a promotion method absent from it passes. That is a real
    limitation of the guard's design, recorded rather than fixed — changing the
    set changes what the guard asserts.

    Args:
        call: One forbidden MLflow call.
        tmp_path: Scratch tree.
    """
    body = f'"""Fixture."""\n\n\ndef go(c: object) -> None:\n    c.{call}("m", "a")\n'
    _package(tmp_path, "evaluation", body)

    offenders = _scan_package("evaluation", root=tmp_path)

    assert offenders
    assert call in next(iter(offenders.values()))


def test_the_guard_scans_every_research_side_package(tmp_path: Path) -> None:
    """A package missing from the scan is a hole the guard cannot see through."""
    for package in RESEARCH_SIDE_PACKAGES:
        _package(tmp_path, package, _ALIAS_WRITE)
        assert _scan_package(package, root=tmp_path), package


# --- the no-order-bypasses-Risk guard fires ---------------------------------

#: A module that reaches the execution port without reaching the risk port.
_BYPASSES_RISK = f'''"""Fixture: an order path that skips the veto."""

from qrp.core.ports import {EXECUTION_SUBMIT_MARKER}


def route(port: {EXECUTION_SUBMIT_MARKER}) -> None:
    """Submit without evaluating. ARCHITECTURE.md 9.1 forbids exactly this."""
    port.submit(object())
'''

#: The same path with the veto in it.
_TRAVERSES_RISK = f'''"""Fixture: an order path that traverses the veto."""

from qrp.core.ports import {EXECUTION_SUBMIT_MARKER}, {RISK_EVALUATE_MARKER}


def route(port: {EXECUTION_SUBMIT_MARKER}, risk: {RISK_EVALUATE_MARKER}) -> None:
    """Evaluate, then submit. The runtime routes every order through Risk."""
    risk.evaluate(object())
    port.submit(object())
'''


def _bypassing(root: Path) -> set[str]:
    """Run the guard's own logic over a scratch tree.

    Args:
        root: Scratch tree.

    Returns:
        Modules reaching execution without reaching risk.
    """
    found: set[str] = set()
    for package in ORDER_SUBMITTING_PACKAGES:
        submitters = _modules_referencing(package, EXECUTION_SUBMIT_MARKER, root)
        risk_aware = _modules_referencing(package, RISK_EVALUATE_MARKER, root)
        found |= submitters - risk_aware
    return found


def test_the_no_order_guard_fails_on_a_path_that_skips_risk(tmp_path: Path) -> None:
    """SV-2. The guard observed failing on the input it exists to catch.

    The fixture *describes* an order path; it is not one. Nothing in it is
    reachable from ``qrp``, and no size, notional or veto decision is computed.

    Args:
        tmp_path: Scratch tree.
    """
    _package(tmp_path, "live", _BYPASSES_RISK)

    assert _bypassing(tmp_path), (
        "the no-order-bypasses-Risk guard did not detect a submission path that "
        "skips the veto. This guard enforces one of GOVERNANCE.md 9's two red "
        "lines and had never been observed to fail."
    )


def test_the_no_order_guard_passes_its_negative_control(tmp_path: Path) -> None:
    """The control: the same path with Risk traversed must pass.

    Args:
        tmp_path: Scratch tree.
    """
    _package(tmp_path, "live", _TRAVERSES_RISK)

    assert _bypassing(tmp_path) == set()


def test_the_guard_scans_every_order_submitting_package(tmp_path: Path) -> None:
    """A package missing from the scan is a route around the veto."""
    for package in ORDER_SUBMITTING_PACKAGES:
        _package(tmp_path, package, _BYPASSES_RISK)
        assert _bypassing(tmp_path), package


# --- neither may pass vacuously ---------------------------------------------


def test_both_guards_are_vacuous_on_the_real_tree_today() -> None:
    """The finding, pinned as a fact rather than left as a surprise.

    Zero candidates each. This is legitimate — the code they guard does not
    exist — but it means neither has ever been capable of failing, and the
    activation milestones must not read a pass as evidence.

    When P7.1 and P12.6 populate those packages this test starts failing, which
    is the signal to re-read it rather than a regression.
    """
    assert alias_candidates() == 0, (
        "the research-side packages now contain call expressions; the "
        "anti-deployment guard is no longer vacuous and P12.6 can activate it."
    )
    assert order_candidates() == 0, (
        "order-submitting modules now reference the execution port; the "
        "no-order guard is no longer vacuous and P7.1 can activate it."
    )


def test_the_anti_deployment_vacuity_refusal_fires(tmp_path: Path) -> None:
    """SV-3. An empty scope must refuse, not pass.

    Args:
        tmp_path: An empty tree.
    """
    with pytest.raises(AssertionError, match="VACUOUSLY"):
        alias_non_vacuous(tmp_path)


def test_the_no_order_vacuity_refusal_fires(tmp_path: Path) -> None:
    """SV-3. An empty scope must refuse, not pass.

    Args:
        tmp_path: An empty tree.
    """
    with pytest.raises(AssertionError, match="checked nothing"):
        order_non_vacuous(tmp_path)


def test_the_vacuity_refusal_passes_on_a_populated_scope(tmp_path: Path) -> None:
    """The control. A refusal that fires on everything blocks activation forever."""
    _package(tmp_path, "learning", _ALIAS_WRITE)
    alias_non_vacuous(tmp_path)

    _package(tmp_path, "live", _BYPASSES_RISK)
    order_non_vacuous(tmp_path)


# --- the guards keep their scope, their assertions and their skips -----------


def test_neither_guard_consults_an_exemption_list() -> None:
    """T4. Neither guard consults an exemption list.

    An allowlist grown to cover everything is the declared-difference trap one
    layer over: a sound mechanism neutered by how it is used.

    Audited **structurally**, over each module's actual collection constants,
    not by grepping its source. The first version of this test grepped for
    "EXEMPT" and matched the no-order guard's own error message — *"do not add
    an exemption"* — which is the self-defeating-assertion-string mistake
    `CLAUDE.md` now records, made for the third time.

    The enumerated constants below are **scope** definitions, which are the
    inverse of exemptions: a name absent from ``ALIAS_WRITING_CALLS`` is not
    excused, it is simply never looked for. That is a real limitation of the
    design and it is recorded in ``docs/dormant_guards.md`` rather than relied on
    silently.
    """
    from . import test_anti_deployment, test_no_order_bypasses_risk

    expected = {
        "test_anti_deployment": {"RESEARCH_SIDE_PACKAGES", "ALIAS_WRITING_CALLS"},
        "test_no_order_bypasses_risk": {"ORDER_SUBMITTING_PACKAGES"},
    }
    for module in (test_anti_deployment, test_no_order_bypasses_risk):
        collections = {
            name
            for name, value in vars(module).items()
            if name.isupper() and isinstance(value, frozenset | set | tuple | list)
        }
        assert collections == expected[module.__name__.rsplit(".", 1)[-1]], (
            f"{module.__name__} has collection constants "
            f"{sorted(collections)}; a new one is either a scope change or an "
            f"exemption registry, and both need reading before they are trusted."
        )


def test_both_guards_remain_skipped_and_collected() -> None:
    """`governance.md` §9.3: their existence before the code they guard is the point.

    Deleting either is a §10 tripwire, and activating either early is out of
    scope — no-order-bypasses-Risk activates at P7.1, which is behind ADR-0024.
    """
    for module in ("test_anti_deployment.py", "test_no_order_bypasses_risk.py"):
        source = (Path(__file__).parent / module).read_text(encoding="utf-8")
        assert "@pytest.mark.skip(reason=ACTIVATION_REASON)" in source, (
            f"{module} is no longer skipped. Activation is a milestone act, not "
            f"a side effect."
        )
