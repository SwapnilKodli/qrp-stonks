"""No code in ``qrp.risk`` can build a looser control table.

`skill.md` §14's immutable operator rules include *"Position/exposure limits
cannot be widened intraday"*, and `roadmap.md` P7.1 names intraday limit-widening
as the failure mode. P7.1a made every limit **tighten-only** by omitting a relax
method. P7.1b adds the circuit breaker, which is the first code that *changes* a
limit at runtime — and therefore the first place that guarantee could be lost.

Losing it would not need a relax method. Two cheaper routes exist:

1. **Construct a fresh** ``LimitBook`` with whatever bounds you like. Every limit
   in it is individually valid; the *book* is looser than the one it replaced,
   and nothing raises.
2. **``dataclasses.replace`` a book** with a freshly built limit rather than a
   tightened one. Same outcome, one keyword away.

So the rule below is structural, not behavioural: **no callable in ``qrp/risk``
constructs a** ``LimitBook`` **at all**, and **every keyword value in a**
``replace()`` **call there is syntactically a** ``.tighten(...)`` **call**. A
breaker has no expression for a looser table, which is stronger than a test that
the tables it happens to produce are tighter.

The behavioural property test lives alongside it in
``tests/risk/test_kill_switch.py``; neither replaces the other.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

PACKAGE_ROOT: Final = Path("qrp/risk")

#: Constructors that would assemble a control table from scratch.
_BOOK_CONSTRUCTORS: Final = frozenset({"LimitBook"})

#: The one call that may produce a new bound.
_TIGHTEN: Final = "tighten"

#: Names a ``replace()`` call is reached under.
_REPLACE_CALLS: Final = frozenset({"replace"})


def _module_paths() -> list[Path]:
    """Return every module in the risk package.

    Returns:
        The Python files, sorted.
    """
    return sorted(PACKAGE_ROOT.rglob("*.py"))


def _called_name(node: ast.Call) -> str:
    """Return the callee's final identifier.

    Args:
        node: A call node.

    Returns:
        ``LimitBook`` for both ``LimitBook(...)`` and ``limits.LimitBook(...)``;
        the empty string for anything unnamed.
    """
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _is_tighten_call(node: ast.expr) -> bool:
    """Report whether an expression is a ``.tighten(...)`` call.

    Args:
        node: The expression.

    Returns:
        True if it is a call whose callee attribute is ``tighten``.
    """
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == _TIGHTEN
    )


def test_no_callable_in_risk_constructs_a_limit_book() -> None:
    """A breaker cannot assemble a control table from scratch.

    Construction is how configuration enters the system, and configuration is
    the Founder's — `governance.md` §9. Code that could build its own book could
    choose its own limits.
    """
    offenders: list[str] = []
    for path in _module_paths():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _called_name(node) in _BOOK_CONSTRUCTORS:
                offenders.append(f"{path}:{node.lineno}")

    assert not offenders, (
        f"these call sites construct a LimitBook inside qrp/risk: {offenders}. "
        f"Every limit in a freshly built book is individually valid while the "
        f"book itself is looser than the one it replaced, and nothing raises. "
        f"Derive from the book in force through tighten() instead."
    )


def test_every_replace_in_risk_passes_only_tightened_limits() -> None:
    """The second route to a looser book, closed the same way.

    ``dataclasses.replace(book, position=PositionLimit(0.9))`` widens without
    ever calling a relax method. Requiring every keyword value to be a
    ``.tighten(...)`` call makes the widening unspellable.
    """
    offenders: list[str] = []
    for path in _module_paths():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                not isinstance(node, ast.Call)
                or _called_name(node) not in _REPLACE_CALLS
            ):
                continue
            for keyword in node.keywords:
                if not _is_tighten_call(keyword.value):
                    offenders.append(f"{path}:{node.lineno} {keyword.arg}")

    assert not offenders, (
        f"these replace() keyword values are not tighten() calls: {offenders}. "
        f"skill.md 14: position and exposure limits cannot be widened intraday, "
        f"and tighten() is the only call that cannot widen one."
    )


def test_the_rules_would_catch_both_widening_routes() -> None:
    """`governance.md` §8.1: the gate is observed firing on what it claims to catch.

    Both rules run against synthesised offenders, so neither is a probe that has
    only ever seen clean code.
    """
    constructed = ast.parse(
        "def rebuild(book):\n"
        "    return LimitBook(position=PositionLimit(Decimal('0.9')))\n"
    )
    caught_construction = [
        node
        for node in ast.walk(constructed)
        if isinstance(node, ast.Call) and _called_name(node) in _BOOK_CONSTRUCTORS
    ]

    widened = ast.parse(
        "def widen(book):\n"
        "    return replace(book, position=PositionLimit(Decimal('0.9')))\n"
    )
    caught_replace = [
        keyword.arg
        for node in ast.walk(widened)
        if isinstance(node, ast.Call) and _called_name(node) in _REPLACE_CALLS
        for keyword in node.keywords
        if not _is_tighten_call(keyword.value)
    ]

    tightened = ast.parse(
        "def degross(book, f):\n"
        "    return replace(book, position=book.position.tighten(f))\n"
    )
    passed_negative_control = [
        keyword.arg
        for node in ast.walk(tightened)
        if isinstance(node, ast.Call) and _called_name(node) in _REPLACE_CALLS
        for keyword in node.keywords
        if not _is_tighten_call(keyword.value)
    ]

    assert caught_construction
    assert caught_replace == ["position"]
    assert passed_negative_control == []


def test_the_scan_is_not_vacuous() -> None:
    """A rule over an empty scope reports green having checked nothing.

    ``qrp/risk`` does contain ``replace()`` calls — the de-gross path is one — so
    the second rule has something to inspect. Without this, deleting
    ``kill_switch.degross`` would leave the rule trivially true and silent.
    """
    replace_calls = 0
    for path in _module_paths():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        replace_calls += sum(
            1
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and _called_name(node) in _REPLACE_CALLS
        )

    assert replace_calls > 0, (
        "no replace() call remains in qrp/risk, so the tightened-keyword rule "
        "now inspects nothing and passes vacuously."
    )
