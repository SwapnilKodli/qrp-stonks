"""Standing gate: no code in this platform writes or removes the champion alias.

Governing rules:
    - governance.md 9: deployment to live capital is one of two non-delegable
      red lines. 9.2: there must be no path by which an AI alone promotes a
      model.
    - architecture.md 18.2: the ONLY legal Research to Production path is an
      immutable validation_history row, then a Governance Gate with an
      independent reviewer and four-eyes, then challenger, shadow, canary,
      champion, with armed rollback.
    - skill.md Core Axiom 6: propose, never dispose.

How this differs from the anti-deployment guard
------------------------------------------------

``test_anti_deployment.py`` asks *which packages* may write an alias, and
answers: not evaluation, learning or research_memory. It is scoped to the
learning plane and says nothing about the rest of the tree.

This asks a different question -- *which alias may be written anywhere at all* --
and answers: only ``challenger``. The two overlap nowhere. roadmap.md P12.4 wrote
the platform's first real alias-writing code, in ``qrp/ml/registry``, which the
anti-deployment guard does not scan; without this gate a champion write there
would be caught by nothing.

Why the champion path is absent rather than gated
--------------------------------------------------

P12.4 U2 attempted the gated design roadmap.md P12.4 0.3 asked for -- a champion
write requiring an authorisation artifact this codebase cannot produce -- and
found it not honestly achievable today, for two measured reasons:

1. An artifact this code can VERIFY it can also FORGE, unless the signing key
   lives outside the process, which needs asymmetric signature verification.
   tech_stack.md names NO cryptographic signing library, so adding one is a 10.1
   technology decision that P12.4 0.4 forbids.
2. The artifact 18.2 actually requires -- an immutable validation_history row
   plus four-eyes -- does not exist. validation_history has no schema and no
   ratified record; the Governance Gate is P11.1 and is unbuilt.

Anything the registry could have called an authorisation would have been a
boolean in disguise. P12.4 0.3 names the right answer for that case: a client
that COULD promote autonomously, with a comment saying it should not, is worse
than one that cannot promote at all.

**Deleting a champion alias is forbidden by the same rule.** architecture.md
18.2's armed rollback moves the champion alias back, which is the same
non-delegable act in the other direction. A system that cannot promote but can
demote still changes what production serves, and the asymmetry would be a
one-way door.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

PACKAGE_ROOT: Final = REPO_ROOT / "qrp"

#: MLflow client methods that move or remove a registry alias, plus the
#: deprecated stage transition it replaced. Kept in step with
#: test_anti_deployment.ALIAS_WRITING_CALLS deliberately: two gates disagreeing
#: about what counts as an alias write would leave a shape neither catches.
ALIAS_WRITING_CALLS: Final = frozenset(
    {
        "set_registered_model_alias",
        "delete_registered_model_alias",
        "transition_model_version_stage",
    }
)

#: The only alias any call site may name.
PERMITTED_ALIAS: Final = "challenger"

#: The constant that holds it. A call passing this NAME is reading
#: qrp.ml.registry.aliases.CHALLENGER_ALIAS, which is asserted equal to
#: PERMITTED_ALIAS by tests/ml/test_registry_aliases.py -- so the gate does not
#: have to choose between accepting a bare literal and accepting a name it
#: cannot resolve.
PERMITTED_ALIAS_CONSTANT: Final = "CHALLENGER_ALIAS"


def _alias_argument(call: ast.Call) -> str | None:
    """Return the alias a call names, as source text.

    Args:
        call: A call node already known to be alias-writing.

    Returns:
        The literal alias, the constant's name, or ``None`` when the argument is
        an expression this gate cannot read.
    """
    supplied: ast.expr | None = None
    for keyword in call.keywords:
        if keyword.arg == "alias":
            supplied = keyword.value
    # Positional: MLflow's signature is (name, alias, version).
    if supplied is None and len(call.args) >= 2:
        supplied = call.args[1]
    if supplied is None:
        return None
    if isinstance(supplied, ast.Constant) and isinstance(supplied.value, str):
        return supplied.value
    if isinstance(supplied, ast.Name):
        return supplied.id
    if isinstance(supplied, ast.Attribute):
        return supplied.attr
    return None


def _alias_writes_in_file(path: Path) -> list[tuple[str, str | None]]:
    """Return every alias-writing call in one module, with the alias it names.

    Args:
        path: Python source file to scan.

    Returns:
        Pairs of method name and alias, in source order.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[tuple[str, str | None]] = []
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
        if name in ALIAS_WRITING_CALLS:
            found.append((name, _alias_argument(node)))
    return found


def scan(root: Path = PACKAGE_ROOT) -> dict[str, list[str]]:
    """Find every alias write that names something other than the challenger.

    Args:
        root: Tree to scan. Parameterised so a planted fixture is scanned by the
            SAME code path the real tree is.

    Returns:
        A mapping of relative path to offending descriptions.
    """
    offenders: dict[str, list[str]] = {}
    if not root.exists():
        return offenders
    for path in sorted(root.rglob("*.py")):
        bad = [
            f"{method}(alias={alias!r})"
            for method, alias in _alias_writes_in_file(path)
            if alias not in {PERMITTED_ALIAS, PERMITTED_ALIAS_CONSTANT}
        ]
        if bad:
            offenders[path.name] = bad
    return offenders


def candidate_count(root: Path = PACKAGE_ROOT) -> int:
    """Return how many alias-writing calls this gate actually inspects.

    A gate over an empty scope passes VACUOUSLY -- green having checked nothing,
    indistinguishable from success, which is why the failure mode survives
    (governance.md 8.1). Before P12.4 this count was zero across the whole tree,
    which is precisely why this gate could not have been written earlier.

    Args:
        root: Tree to scan.

    Returns:
        The number of alias-writing calls in scope.
    """
    if not root.exists():
        return 0
    return sum(len(_alias_writes_in_file(path)) for path in sorted(root.rglob("*.py")))


def test_no_code_writes_or_removes_the_champion_alias() -> None:
    """Promotion to production is non-delegable, so no code here performs it."""
    count = candidate_count()
    assert count > 0, (
        f"this gate inspected {count} alias-writing calls across qrp/. A guard "
        f"over an empty scope reports green having checked nothing. If the "
        f"registry client has moved, the scan is looking in the wrong place."
    )

    offenders = scan()

    assert not offenders, (
        f"code writes a registry alias other than {PERMITTED_ALIAS!r}: "
        f"{offenders}. governance.md 9.2: there must be no path by which an AI "
        f"alone promotes a model. The only legal path is architecture.md 18.2's "
        f"-- immutable validation_history row, Governance Gate with an "
        f"independent reviewer and four-eyes, then challenger, shadow, canary, "
        f"champion. Rollback is the same act reversed and is forbidden here too."
    )


def test_the_gate_fires_on_a_planted_champion_write(tmp_path: Path) -> None:
    """Observe it failing, rather than trusting that it would."""
    planted = tmp_path / "promote.py"
    planted.write_text(
        "def promote(client, name, version):\n"
        "    client.set_registered_model_alias(name=name, alias='champion',\n"
        "                                      version=version)\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {
        "promote.py": ["set_registered_model_alias(alias='champion')"]
    }


def test_the_gate_fires_on_a_planted_champion_rollback(tmp_path: Path) -> None:
    """The other direction. An asymmetry here would be a one-way door."""
    planted = tmp_path / "rollback.py"
    planted.write_text(
        "def rollback(client, name):\n"
        "    client.delete_registered_model_alias(name, 'champion')\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {
        "rollback.py": ["delete_registered_model_alias(alias='champion')"]
    }


def test_the_gate_fires_on_an_unreadable_alias_expression(tmp_path: Path) -> None:
    """An alias this gate cannot read is refused, not waved through.

    ``alias=some_variable`` resolves at runtime to anything at all. Treating an
    unreadable argument as acceptable would leave the one shape a determined
    caller would actually use.
    """
    planted = tmp_path / "computed.py"
    planted.write_text(
        "def promote(client, name, version, which):\n"
        "    client.set_registered_model_alias(name=name, alias=which,\n"
        "                                      version=version)\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {
        "computed.py": ["set_registered_model_alias(alias='which')"]
    }


def test_the_gate_passes_on_a_planted_challenger_write(tmp_path: Path) -> None:
    """The negative control, which the legal path depends on.

    Without it, a gate that flagged EVERY alias write would satisfy the three
    tests above while blocking the one write architecture.md 18.2 permits.
    """
    planted = tmp_path / "register.py"
    planted.write_text(
        "from qrp.ml.registry.aliases import CHALLENGER_ALIAS\n"
        "def register(client, name, version):\n"
        "    client.set_registered_model_alias(name=name, alias=CHALLENGER_ALIAS,\n"
        "                                      version=version)\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {}
