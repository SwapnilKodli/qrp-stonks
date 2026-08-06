"""Mean-variance optimization is unrepresentable in ``qrp.portfolio``.

`skill.md` §9 and `architecture.md` §4.9 both ban MVO as an error-maximizer.
`roadmap.md` P6.1 T6 asks for an assertion that it "is not importable/available".
**This module does the stronger thing and keeps the weaker one.**

MVO needs expected returns **and** a covariance, together, to produce weights.
The AST walk below asserts that no callable in the package annotated as
returning ``Weights`` or ``TargetWeights`` accepts an expected-returns type in
any parameter. That makes the operation unspellable — there is no signature to
write it against — rather than merely absent today. The import probe that
follows is the cheap belt-and-braces half: it catches a symbol appearing under
a recognisable name, which the AST walk would miss if someone returned a bare
tuple instead of ``Weights``.

Why the signature check is the load-bearing one: a test that MVO is absent
proves it for the paths someone thought to test. A signature that cannot express
MVO proves it for the paths nobody thought of, which is the difference
`PROJECT_HANDOFF.md` §7.3 names as the house pattern.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path
from typing import Final

import pytest

PACKAGE_ROOT: Final = Path("qrp/portfolio")

#: Return annotations that mean "this function allocates capital-relative risk".
_WEIGHT_RETURNS: Final = frozenset({"Weights", "TargetWeights"})

#: Type names that carry expected returns. A function taking one of these *and*
#: returning weights would be a mean-variance optimizer whatever it was called.
_EXPECTED_RETURN_TYPES: Final = frozenset(
    {
        "PosteriorExpectedReturns",
        "ExpectedReturns",
        "MeanReturns",
        "ExpectedReturn",
    }
)

#: Symbols whose presence would mean MVO arrived under its own name.
_FORBIDDEN_SYMBOLS: Final = (
    "mean_variance",
    "mean_variance_optimize",
    "minimum_variance",
    "efficient_frontier",
    "markowitz",
    "tangency_portfolio",
    "optimise_mean_variance",
)


def _annotation_names(node: ast.AST | None) -> set[str]:
    """Collect every identifier appearing in an annotation.

    Handles bare names, dotted paths, subscripts (``Sequence[X]``) and unions,
    so wrapping an expected-returns type in a container does not evade the check.

    Args:
        node: The annotation node, or ``None``.

    Returns:
        Every identifier mentioned.
    """
    if node is None:
        return set()
    return {
        child.id if isinstance(child, ast.Name) else child.attr
        for child in ast.walk(node)
        if isinstance(child, ast.Name | ast.Attribute)
    }


def _functions() -> list[tuple[Path, ast.FunctionDef | ast.AsyncFunctionDef]]:
    """Return every function defined anywhere in the package.

    Returns:
        Pairs of source path and function node.
    """
    found: list[tuple[Path, ast.FunctionDef | ast.AsyncFunctionDef]] = []
    for path in sorted(PACKAGE_ROOT.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                found.append((path, node))
    return found


def test_the_package_has_functions_to_inspect() -> None:
    """Guard the guard: an empty walk would pass every assertion below vacuously.

    `governance.md` §8.1 — a gate must be observed to fail on known-bad input
    before it is trusted, and a gate that inspects nothing cannot.
    """
    assert len(_functions()) > 10


def test_no_weight_producing_function_accepts_expected_returns() -> None:
    """The structural guarantee: MVO has no signature to be written against.

    A function taking expected returns and a covariance and returning weights is
    a mean-variance optimizer regardless of what it is named, so this checks the
    shape rather than the name.
    """
    offenders: list[str] = []

    for path, function in _functions():
        returns = _annotation_names(function.returns)
        if not (returns & _WEIGHT_RETURNS):
            continue

        arguments = function.args
        every_arg = [
            *arguments.posonlyargs,
            *arguments.args,
            *arguments.kwonlyargs,
        ]
        for argument in every_arg:
            named = _annotation_names(argument.annotation)
            if named & _EXPECTED_RETURN_TYPES:
                offenders.append(
                    f"{path.as_posix()}:{function.lineno} {function.name}() "
                    f"takes {argument.arg}: {sorted(named & _EXPECTED_RETURN_TYPES)} "
                    f"and returns {sorted(returns & _WEIGHT_RETURNS)}"
                )

    assert not offenders, (
        "a function now takes expected returns and returns weights, which is "
        "mean-variance optimization however it is named. skill.md 9 bans it as "
        "an error-maximizer: tiny changes in estimated means produce wildly "
        "different concentrated weights, and the instability grows exactly as "
        "diversification becomes more valuable. Offenders:\n  " + "\n  ".join(offenders)
    )


def test_the_ast_walk_fires_on_a_known_bad_signature() -> None:
    """Prove the gate fires (`governance.md` §8.1) rather than trusting it.

    The detector is run against a synthetic module that *is* a mean-variance
    optimizer. If this stops failing, the walk above has stopped looking.
    """
    bad = ast.parse(
        "def optimise(mu: PosteriorExpectedReturns, cov: Covariance) -> Weights: ...\n"
    )
    function = next(node for node in ast.walk(bad) if isinstance(node, ast.FunctionDef))

    returns = _annotation_names(function.returns)
    taken = {
        name
        for argument in function.args.args
        for name in _annotation_names(argument.annotation)
    }

    assert returns & _WEIGHT_RETURNS
    assert taken & _EXPECTED_RETURN_TYPES, (
        "the detector no longer recognises an expected-returns parameter, so "
        "the real check above would pass vacuously"
    )


def test_the_ast_walk_sees_through_a_container_annotation() -> None:
    """Wrapping the type in a Sequence must not evade the check."""
    wrapped = ast.parse(
        "def f(mu: Sequence[PosteriorExpectedReturns]) -> Weights: ...\n"
    )
    function = next(
        node for node in ast.walk(wrapped) if isinstance(node, ast.FunctionDef)
    )

    taken = {
        name
        for argument in function.args.args
        for name in _annotation_names(argument.annotation)
    }

    assert "PosteriorExpectedReturns" in taken


@pytest.mark.parametrize("symbol", _FORBIDDEN_SYMBOLS)
def test_no_mean_variance_symbol_is_importable(symbol: str) -> None:
    """The roadmap's T6 assertion, kept as the cheap complement to the AST walk.

    Args:
        symbol: A name MVO would plausibly arrive under.
    """
    package = importlib.import_module("qrp.portfolio")

    assert not hasattr(package, symbol), (
        f"qrp.portfolio exposes {symbol!r}. ARCHITECTURE.md 4.9 disallows "
        f"mean-variance optimization explicitly."
    )


def test_the_posterior_type_has_no_weight_producing_consumer() -> None:
    """Black-Litterman output must not be convertible to weights inside the package.

    `skill.md` §9 names treating Black-Litterman output as weights an
    anti-pattern; its posteriors "must still be fed to a constrained optimizer —
    not final weights". That optimizer does not live here.
    """
    consumers = [
        f"{path.as_posix()}:{function.lineno} {function.name}()"
        for path, function in _functions()
        if _annotation_names(function.returns) & _WEIGHT_RETURNS
        and any(
            _annotation_names(argument.annotation) & {"PosteriorExpectedReturns"}
            for argument in [*function.args.args, *function.args.kwonlyargs]
        )
    ]

    assert not consumers, (
        "PosteriorExpectedReturns acquired a consumer that returns weights: "
        + ", ".join(consumers)
    )
