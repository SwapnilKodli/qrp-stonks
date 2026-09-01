"""ADR-0028's demonstration: structural discovery, proved per call shape.

The no-order-bypasses-Risk guard used to discover order paths with
``if marker in path.read_text()``. A module satisfied the risk half by mentioning
``RiskPort`` in a **docstring** — defect #7's shape, a check keyed on a token's
*appearance* rather than on the thing the token names, sitting inside one of
`governance.md` §9's two red lines.

Ruling **G1** (`governance.md` §4.2.1) makes replacing it with structural
discovery a **strictly strengthening** change: it catches strictly more and
permits strictly less. Such a change is **Tier 2 and self-accepts on
demonstration**, and G1's standard is both halves — *observed to fail on the
input it newly catches, observed to pass on a negative control.*

Why this module is per-shape
----------------------------

ADR-0028 states the risk in its own analysis of option (a):

    a structural rule that misses a shape reports green over a real bypass […]
    *under-reporting is worse than over-reporting, because nobody looks for what
    a checker did not say.*

So a single "it works" test would not discharge the standard. **Each call shape
the record names gets its own case**: direct call, method call on an injected
port, aliased import, and a port held as an attribute. Each is proved caught, and
each prose form is proved *not* caught.

The deadline this closes
------------------------

The guard is vacuously safe only while ``qrp/risk``, ``qrp/execution``,
``qrp/live`` and ``qrp/paper`` are empty — ``require_non_vacuous`` refuses a zero
scope. **That protection expires the moment P7.1 writes a module**, and ratifying
ADR-0024 unblocked P7.1.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import pytest

from .test_no_order_bypasses_risk import (
    EXECUTION_SUBMIT_MARKER,
    RISK_EVALUATE_MARKER,
    _modules_referencing,
    references_in_code,
)

PORT: Final = EXECUTION_SUBMIT_MARKER

# --- the four call shapes ADR-0028 names -------------------------------------

#: 1. Direct call. The port used by name at a call site.
SHAPE_DIRECT: Final = f'''"""A module."""

from qrp.core.ports import {PORT}


def submit(port: {PORT}) -> None:
    port.submit_order(None)
'''

#: 2. Method call on an injected port, typed only in the constructor signature.
SHAPE_INJECTED_METHOD: Final = f'''"""A module."""

from qrp.core.ports import {PORT}


class Runner:
    def __init__(self, port: {PORT}) -> None:
        self._port = port

    def go(self) -> None:
        self._port.submit_order(None)
'''

#: 3. Aliased import. The identifier is renamed at the import site, so every
#: later use spells something else entirely.
SHAPE_ALIASED: Final = f'''"""A module."""

from qrp.core.ports import {PORT} as Port


def submit(port: Port) -> None:
    port.submit_order(None)
'''

#: 4. The port held as a declared attribute rather than a parameter.
SHAPE_ATTRIBUTE: Final = f'''"""A module."""

from dataclasses import dataclass

from qrp.core import ports


@dataclass
class Runner:
    port: ports.{PORT}
'''

CAUGHT_SHAPES: Final = {
    "direct call": SHAPE_DIRECT,
    "method call on an injected port": SHAPE_INJECTED_METHOD,
    "aliased import": SHAPE_ALIASED,
    "port held as an attribute": SHAPE_ATTRIBUTE,
}

# --- the prose forms the old substring match could not tell apart ------------

#: The exact defect ADR-0028 was filed about: a docstring mention.
PROSE_DOCSTRING: Final = f'''"""This module does not touch the {PORT} at all."""


def helper() -> int:
    return 1
'''

#: A comment. Comments never reach the AST, so this one is easy — but it was
#: indistinguishable from real code under a substring match.
PROSE_COMMENT: Final = f'''"""A module."""


def helper() -> int:
    # The {PORT} is deliberately not used here.
    return 1
'''

#: A string literal holding the identifier — the shape that would let a module
#: satisfy the risk half with `marker = "RiskPort"` and never call anything.
PROSE_STRING_LITERAL: Final = f'''"""A module."""

MARKER = "{PORT}"


def helper() -> str:
    return MARKER
'''

NOT_CAUGHT_PROSE: Final = {
    "docstring mention": PROSE_DOCSTRING,
    "comment": PROSE_COMMENT,
    "string literal": PROSE_STRING_LITERAL,
}


@pytest.mark.parametrize("shape", CAUGHT_SHAPES.items(), ids=lambda kv: kv[0])
def test_every_call_shape_is_discovered(shape: tuple[str, str]) -> None:
    """The strengthening half of G1's standard, one case per shape.

    Args:
        shape: The shape's name and its source.
    """
    name, source = shape

    assert references_in_code(source, PORT), (
        f"structural discovery missed the {name!r} shape. A missed shape reports "
        f"green over a real bypass, which ADR-0028 calls out as worse than the "
        f"substring match it replaces."
    )


@pytest.mark.parametrize("prose", NOT_CAUGHT_PROSE.items(), ids=lambda kv: kv[0])
def test_prose_is_not_a_reference(prose: tuple[str, str]) -> None:
    """The negative control, and the defect being closed.

    Under the old substring discovery **every one of these counted**, so a module
    that submitted orders and merely *mentioned* the risk port in prose
    subtracted cleanly and the guard reported green.

    Args:
        prose: The form's name and its source.
    """
    name, source = prose

    assert not references_in_code(source, PORT), (
        f"a {name} still counts as reaching the port. That is the whole defect "
        f"ADR-0028 was filed about."
    )


def test_the_old_substring_rule_would_have_passed_all_three() -> None:
    """The comparison that makes the strengthening measurable rather than claimed.

    This is what `if marker in path.read_text()` did, run against the same three
    prose forms. All three matched — so the change is strictly strengthening, and
    demonstrably so rather than by assertion.
    """
    substring_verdicts = {
        name: PORT in source for name, source in NOT_CAUGHT_PROSE.items()
    }
    structural_verdicts = {
        name: references_in_code(source, PORT)
        for name, source in NOT_CAUGHT_PROSE.items()
    }

    assert all(substring_verdicts.values()), substring_verdicts
    assert not any(structural_verdicts.values()), structural_verdicts


def test_the_strengthening_permits_nothing_new() -> None:
    """G1 requires *strictly* strengthening: it must not admit anything either.

    Every shape the old rule caught as real code, the new rule must still catch.
    A change that catches more but also misses something is not a strengthening,
    and would need a signature rather than a demonstration.
    """
    regressions = [
        name
        for name, source in CAUGHT_SHAPES.items()
        if PORT in source and not references_in_code(source, PORT)
    ]

    assert not regressions, (
        f"these shapes were caught by the substring rule and are missed by the "
        f"structural one: {regressions}. That is a weakening, not a strengthening."
    )


def test_an_unparseable_module_counts_as_referencing() -> None:
    """Fail loud, not silent. A module the guard cannot read is not a pass."""
    assert references_in_code("def broken(:\n", PORT)


def test_the_real_tree_now_reaches_both_ports() -> None:
    """The guard's disposition changed at P8.1c, and the AST rule is why it can.

    ADR-0028 replaced substring discovery with ``references_in_code`` while the
    four packages were still empty, so the rule had never been exercised against
    real code. It is now: ``qrp/backtesting/execution.py`` references **both**
    ports in executable code, and the guard passes on that basis rather than on
    an empty scope.

    A module that merely *mentioned* ``RiskPort`` in a docstring would satisfy
    the old substring rule and fail this one — which is the whole reason
    ADR-0028 exists.

    **P9.1 widened the real scope.** ``qrp/execution`` was empty when this was
    written and now holds the order runtime, which reaches the execution port and
    therefore must reach the risk port too. Both packages are asserted the same
    way rather than one being special-cased; ``live`` and ``paper`` remain empty
    and are asserted to be, so the scope this guard inspects stays visible.
    """
    for package in ("backtesting", "execution"):
        submitters = _modules_referencing(package, PORT)
        risk_aware = _modules_referencing(package, RISK_EVALUATE_MARKER)

        assert submitters, f"qrp/{package} no longer reaches the execution port"
        assert submitters <= risk_aware, (
            f"these qrp/{package} modules reach {PORT} without reaching "
            f"{RISK_EVALUATE_MARKER}: {sorted(submitters - risk_aware)}"
        )
    # M-PAPER.1 U2 populated `paper`, so it is no longer the empty half of this
    # scope. It is asserted the SAME way as the two above rather than dropped --
    # a package removed from this list is a package whose scope stops being
    # visible, which is how a guard goes quietly vacuous.
    paper_submitters = _modules_referencing("paper", PORT)
    paper_risk_aware = _modules_referencing("paper", RISK_EVALUATE_MARKER)
    assert paper_submitters, "qrp/paper reached the execution port at M-PAPER.1 U2"
    assert paper_submitters <= paper_risk_aware, (
        f"these qrp/paper modules reach {PORT} without reaching "
        f"{RISK_EVALUATE_MARKER}: {sorted(paper_submitters - paper_risk_aware)}"
    )
    assert _modules_referencing("live", PORT) == set(), (
        "qrp/live now reaches the execution port. That is not a failure -- it is "
        "a milestone this assertion has not caught up with. Assert it the way "
        "`paper` is asserted above rather than deleting the line."
    )


def test_a_populated_tree_finds_the_submitter(tmp_path: Path) -> None:
    """Class B. A discovery rule that finds nothing everywhere proves nothing.

    Builds a scratch tree through the SAME code path the real scan uses, so the
    parameterised ``root`` is exercised rather than trusted.

    Args:
        tmp_path: Scratch tree.
    """
    package = tmp_path / "qrp" / "live"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('"""Empty."""\n', encoding="utf-8")
    (package / "runner.py").write_text(SHAPE_INJECTED_METHOD, encoding="utf-8")
    (package / "prose.py").write_text(PROSE_DOCSTRING, encoding="utf-8")

    found = _modules_referencing("live", PORT, root=tmp_path)

    assert {Path(p).name for p in found} == {"runner.py"}
