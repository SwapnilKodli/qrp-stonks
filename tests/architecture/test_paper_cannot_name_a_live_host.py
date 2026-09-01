"""Standing check: ``qrp.paper`` cannot express Alpaca's live host.

`roadmap.md` M-PAPER.1 §0.3. The requirement is not that the adapter is
*configured* away from live, and not that it *defaults* away from live — it is
that no expression in the package produces a live host at all. Under the
Founder's second ruling paper is the operating mode rather than a stage, so this
adapter will run for months without anyone re-reading its wiring; a guarantee
that lives in a configuration file would have decayed long before then.

Four structural properties, walked over the AST of every shipped module in
``qrp/paper``:

1. ``PAPER_HOST`` is assigned exactly once, at module level, to a string
   literal, and that literal begins with ``paper-``. Alpaca's live host is
   ``api.alpaca.markets``; a constant constrained to the ``paper-`` prefix
   cannot name it.
2. No string literal in the package carries a scheme followed by a host.
   ``"https://"`` is fine; ``"https://anything"`` is not.
3. Every URL f-string interpolates ``PAPER_HOST`` immediately after its
   ``://``.
4. ``paper_url`` takes ``path`` and nothing else, and every ``urlopen`` or
   ``Request`` in the package is addressed from its result.

Fired in both directions
-------------------------

A check that has only ever been observed passing is a check nobody knows works
(`governance.md` §8.1). Each planted case below **copies the shipped module** and
mutates it — the P12.4 U2 pattern — rather than hand-writing a fixture that
resembles it, so what is proved to fail is this repository's own code with one
edit, not a straw module.
"""

from __future__ import annotations

import ast
import shutil
from pathlib import Path
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.paper.endpoint import (
    LIVE_HOST,
    PAPER_HOST,
    PAPER_PREFIX,
    paper_url,
    require_paper_endpoint,
)

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: The name the package's single host constant must carry.
HOST_CONSTANT: Final = "PAPER_HOST"

#: The URL builder, and its one permitted parameter.
URL_BUILDER: Final = "paper_url"
URL_BUILDER_PARAMETERS: Final = ("path",)

#: Call targets that reach the network.
NETWORK_CALLS: Final = frozenset({"urlopen", "Request"})


def _named(path: Path, root: Path) -> str:
    """Render a module path relative to the tree being scanned.

    ``Path.relative_to`` RAISES for a path outside its base, and this runs while
    BUILDING a violation message -- so an unguarded call would replace the
    finding with a traceback, in the branch that only runs when something is
    already wrong. That has happened four times in this repository and
    ``tests/architecture/test_relative_path_fallbacks.py`` now fails on a fifth.
    The fallback idiom is ``check_doc_integrity._named``'s.

    Args:
        path: The module.
        root: The tree root.

    Returns:
        The relative path, or the bare file name when it lies outside ``root``.
    """
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def _package_modules(root: Path) -> list[Path]:
    """Return every shipped module in ``qrp/paper`` under ``root``.

    Args:
        root: Tree to scan. Parameterised so a planted tree runs through the
            SAME code path as the real one.

    Returns:
        The module paths, sorted.
    """
    return sorted((root / "qrp" / "paper").rglob("*.py"))


def _call_target(node: ast.Call) -> str:
    """Return the bare name a call targets.

    Args:
        node: The call.

    Returns:
        ``"Request"`` for both ``Request(...)`` and ``urllib.request.Request(...)``,
        and likewise for ``urlopen``. Empty for anything else.
    """
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    if isinstance(node.func, ast.Name):
        return node.func.id
    return ""


def _addressed_names(tree: ast.Module) -> set[str]:
    """Return names that provably carry a URL built by :data:`URL_BUILDER`.

    Two hops, because that is how many the stdlib takes: ``paper_url`` produces a
    URL, ``Request`` wraps it, and ``urlopen`` receives the wrapper. A name is
    addressed when it was bound from the builder, or from a ``Request`` whose own
    first argument was already addressed. Anything else — a literal, a parameter,
    a concatenation — is not, which is the point.

    Args:
        tree: The parsed module.

    Returns:
        The addressed names.
    """
    names: set[str] = set()
    for _ in range(2):
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            value = node.value
            if not isinstance(value, ast.Call):
                continue
            target = _call_target(value)
            addressed = target == URL_BUILDER or (
                target == "Request"
                and bool(value.args)
                and _is_addressed(value.args[0], names)
            )
            if addressed:
                names.update(
                    item.id for item in node.targets if isinstance(item, ast.Name)
                )
    return names


def _is_addressed(argument: ast.expr, names: set[str]) -> bool:
    """Report whether an argument carries a URL the builder produced.

    Args:
        argument: The argument expression.
        names: Names already known to be addressed.

    Returns:
        Whether the host in that argument can only have come from
        :data:`HOST_CONSTANT`.
    """
    if isinstance(argument, ast.Call):
        return _call_target(argument) == URL_BUILDER
    return isinstance(argument, ast.Name) and argument.id in names


def _docstrings(tree: ast.Module) -> set[int]:
    """Return the node ids of every docstring in a module.

    Docstrings are **prose**, and this package's prose necessarily discusses the
    live host it refuses to name — a rule whose own explanation trips it cannot
    pass. The same distinction the no-order-bypasses-Risk guard draws at
    ADR-0028: a token's appearance in text is not the thing the token names.
    Comments never reach the AST at all, so nothing is needed for them.

    Args:
        tree: The parsed module.

    Returns:
        The ids of the docstring constant nodes.
    """
    found: set[int] = set()
    for node in (tree, *ast.walk(tree)):
        if not isinstance(
            node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
        ):
            continue
        first = node.body[0] if node.body else None
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            found.add(id(first.value))
    return found


def _scheme_violations(tree: ast.Module, where: str) -> list[str]:
    """Report literals and f-strings that could name a host.

    Args:
        tree: The parsed module.
        where: The module's path, for the message.

    Returns:
        One string per violation.
    """
    found: list[str] = []
    joined_parts: set[int] = _docstrings(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        for index, part in enumerate(node.values):
            joined_parts.add(id(part))
            if not (
                isinstance(part, ast.Constant)
                and isinstance(part.value, str)
                and part.value.endswith("://")
            ):
                continue
            following = node.values[index + 1] if index + 1 < len(node.values) else None
            interpolated = (
                isinstance(following, ast.FormattedValue)
                and isinstance(following.value, ast.Name)
                and following.value.id == HOST_CONSTANT
            )
            if not interpolated:
                found.append(
                    f"{where}: a URL f-string does not interpolate "
                    f"{HOST_CONSTANT} immediately after its scheme"
                )
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and "://" in node.value
            and not node.value.endswith("://")
            and id(node) not in joined_parts
        ):
            found.append(
                f"{where}: the string literal {node.value!r} carries a scheme "
                f"followed by a host; the host must come from {HOST_CONSTANT}"
            )
    return found


def _host_constant_violations(modules: list[Path], root: Path) -> list[str]:
    """Report anything wrong with the package's single host constant.

    Args:
        modules: The modules to scan.
        root: The tree root, for relative paths in messages.

    Returns:
        One string per violation.
    """
    found: list[str] = []
    assignments = 0
    for path in modules:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            targets: list[ast.expr] = []
            value: ast.expr | None = None
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
                value = node.value
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
                value = node.value
            if not any(
                isinstance(target, ast.Name) and target.id == HOST_CONSTANT
                for target in targets
            ):
                continue
            assignments += 1
            where = _named(path, root)
            if not (isinstance(value, ast.Constant) and isinstance(value.value, str)):
                found.append(f"{where}: {HOST_CONSTANT} is not a string literal")
            elif not value.value.startswith(PAPER_PREFIX):
                found.append(
                    f"{where}: {HOST_CONSTANT} is {value.value!r}, which does not "
                    f"begin with {PAPER_PREFIX!r}. That is how this package is "
                    f"structurally unable to name a live venue, and it no longer "
                    f"is."
                )
    if assignments != 1:
        found.append(
            f"{HOST_CONSTANT} is assigned {assignments} time(s) at module level "
            f"across qrp/paper; exactly one assignment is the whole guarantee"
        )
    return found


def _builder_violations(modules: list[Path], root: Path) -> list[str]:
    """Report a URL builder that takes a host, or a call that bypasses it.

    Args:
        modules: The modules to scan.
        root: The tree root, for relative paths in messages.

    Returns:
        One string per violation.
    """
    found: list[str] = []
    definitions = 0
    for path in modules:
        where = _named(path, root)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        bound = _addressed_names(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == URL_BUILDER:
                definitions += 1
                parameters = tuple(
                    argument.arg
                    for argument in (*node.args.posonlyargs, *node.args.args)
                )
                if parameters != URL_BUILDER_PARAMETERS:
                    found.append(
                        f"{where}: {URL_BUILDER} takes {parameters}, not "
                        f"{URL_BUILDER_PARAMETERS}. A host-shaped parameter is a "
                        f"host somebody can supply."
                    )
            if not isinstance(node, ast.Call):
                continue
            target = _call_target(node)
            if target not in NETWORK_CALLS or not node.args:
                continue
            if not _is_addressed(node.args[0], bound):
                found.append(
                    f"{where}: a {target}() call is addressed from something "
                    f"other than {URL_BUILDER}(), so its host does not come from "
                    f"{HOST_CONSTANT}"
                )
    if definitions != 1:
        found.append(
            f"{URL_BUILDER} is defined {definitions} time(s) in qrp/paper; "
            f"exactly one definition is what makes the host un-parameterised"
        )
    return found


def live_endpoint_violations(root: Path = REPO_ROOT) -> list[str]:
    """Return every way ``qrp/paper`` could name a host other than the paper one.

    Args:
        root: Tree to scan. Parameterised so a planted tree runs through this
            exact function rather than a copy of it.

    Returns:
        The violations, sorted. Empty means the live endpoint is unreachable.

    Raises:
        AssertionError: If the package holds no modules. A scan over nothing
            reports nothing, which is indistinguishable from a clean scan — the
            vacuous-pass failure this repository has shipped before.
    """
    modules = _package_modules(root)
    assert modules, (
        f"no modules found under {root / 'qrp' / 'paper'}. This check reports "
        f"violations, so an empty scan reports none and reads as a pass."
    )
    found = _host_constant_violations(modules, root)
    found.extend(_builder_violations(modules, root))
    for path in modules:
        found.extend(
            _scheme_violations(
                ast.parse(path.read_text(encoding="utf-8")), _named(path, root)
            )
        )
    return sorted(found)


def _planted(tmp_path: Path, old: str, new: str, module: str) -> Path:
    """Copy the shipped package into ``tmp_path`` and mutate one module.

    Copies rather than writes: what is proved to fail must be this repository's
    own code with one edit, not a fixture that merely resembles it (the P12.4 U2
    pattern).

    Args:
        tmp_path: Where to build the planted tree.
        old: The text to replace.
        new: What to replace it with.
        module: Which module in ``qrp/paper`` to mutate.

    Returns:
        The planted tree's root.
    """
    root = tmp_path / "planted"
    (root / "qrp").mkdir(parents=True)
    shutil.copytree(
        REPO_ROOT / "qrp" / "paper",
        root / "qrp" / "paper",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    target = root / "qrp" / "paper" / module
    source = target.read_text(encoding="utf-8")
    assert old in source, f"the planted edit does not apply to {module}"
    target.write_text(source.replace(old, new, 1), encoding="utf-8")
    return root


# --- the shipped tree ---------------------------------------------------------


def test_the_shipped_package_cannot_name_a_live_host() -> None:
    """U2.2. The real tree, through the real check."""
    assert live_endpoint_violations() == []


def test_the_scan_is_not_vacuous() -> None:
    """A check over an empty package reports nothing and reads as a pass."""
    assert len(_package_modules(REPO_ROOT)) >= 5


def test_the_prefix_rule_separates_the_two_hosts() -> None:
    """The rule the AST walk enforces actually discriminates.

    ``PAPER_HOST != LIVE_HOST`` is not asserted: both are ``Final`` literals, so
    mypy narrows the comparison to a tautology and reports it — a check the type
    checker can answer without running is a check that measures nothing. What is
    asserted is the property the walk relies on: the prefix admits one host and
    excludes the other.
    """
    assert PAPER_HOST.startswith(PAPER_PREFIX)
    assert not LIVE_HOST.startswith(PAPER_PREFIX)


# --- planted cases: the check observed FAILING --------------------------------


def test_a_planted_live_host_constant_is_caught(tmp_path: Path) -> None:
    """The shipped module, with the live host substituted for the paper one."""
    root = _planted(
        tmp_path,
        f'PAPER_HOST: Final = "{PAPER_HOST}"',
        f'PAPER_HOST: Final = "{LIVE_HOST}"',
        "endpoint.py",
    )

    violations = live_endpoint_violations(root)

    assert violations, "the live host was planted and the check did not fire"
    assert any(PAPER_PREFIX in item for item in violations)


def test_a_planted_host_parameter_is_caught(tmp_path: Path) -> None:
    """The shipped builder, given a host parameter — the configurable design."""
    root = _planted(
        tmp_path,
        "def paper_url(path: str) -> str:",
        "def paper_url(host: str, path: str) -> str:",
        "endpoint.py",
    )

    violations = live_endpoint_violations(root)

    assert any(URL_BUILDER in item and "host" in item for item in violations), (
        f"a host parameter on the URL builder was not caught: {violations}"
    )


def test_a_planted_absolute_url_literal_is_caught(tmp_path: Path) -> None:
    """A hardcoded URL anywhere in the package, bypassing the builder."""
    root = _planted(
        tmp_path,
        'ORDERS_PATH: Final = "/v2/orders"',
        'ORDERS_PATH: Final = "https://api.alpaca.markets/v2/orders"',
        "broker.py",
    )

    violations = live_endpoint_violations(root)

    assert any("scheme followed by a host" in item for item in violations), (
        f"a hardcoded absolute URL was not caught: {violations}"
    )


def test_a_planted_unaddressed_request_is_caught(tmp_path: Path) -> None:
    """A ``Request`` built from something other than the builder's result."""
    root = _planted(
        tmp_path,
        "        request = urllib.request.Request(\n            url,",
        "        request = urllib.request.Request(\n            path,",
        "transport.py",
    )

    violations = live_endpoint_violations(root)

    assert any("addressed from something other than" in item for item in violations), (
        f"an unaddressed Request was not caught: {violations}"
    )


# --- the runtime refusal, for the hole the AST cannot see ---------------------


def test_the_live_base_url_is_refused_by_name() -> None:
    """SV-2's verbatim refusal. The variable a person fills in, not a code path."""
    with pytest.raises(InvariantViolationError) as caught:
        require_paper_endpoint(f"https://{LIVE_HOST}")

    message = str(caught.value)
    assert "LIVE trading host" in message
    assert PAPER_HOST in message


def test_the_paper_base_url_is_accepted() -> None:
    """The check is not trivially refusing everything."""
    require_paper_endpoint(f"https://{PAPER_HOST}")


def test_a_base_url_with_no_host_is_refused() -> None:
    """An unparseable value fails closed, naming that nothing could be read."""
    with pytest.raises(InvariantViolationError, match="No host could be determined"):
        require_paper_endpoint("not-a-url")


def test_a_protocol_relative_path_is_refused() -> None:
    """``//evil.example/x`` is an authority, not a path segment."""
    with pytest.raises(InvariantViolationError, match="AUTHORITY"):
        paper_url("//evil.example/v2/orders")


def test_a_relative_path_is_refused() -> None:
    """A relative path would resolve against whatever came before it."""
    with pytest.raises(InvariantViolationError, match="must begin with"):
        paper_url("v2/orders")


def test_every_url_this_package_builds_names_the_paper_host() -> None:
    """The positive case, so the refusals above are not the only evidence."""
    assert paper_url("/v2/orders") == f"https://{PAPER_HOST}/v2/orders"
