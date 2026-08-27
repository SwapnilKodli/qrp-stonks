"""Standing gate: a baseline selection cannot be carried without its uncounted mark.

`roadmap.md` P12.4 U1.3 requires every fit in a hyperparameter search to
increment P8.3a's trial ledger. It cannot today, and M-BASELINE.1 §0.3 accepted
why: ``TrialLedger.evaluate`` is the only appending method, it takes a
``NetReturnSeries``, only ``net_of_cost`` may construct one, and that demands an
event-driven ``ReferenceRun`` which nothing turns a model's predictions into.

`architecture.md` §4.15 calls an uncounted search **silent multiple testing**,
and the load-bearing word is *silent*. So the mark is a mandatory field of a type
with no counted variant, and this gate makes it undroppable: any type that
carries a :class:`~qrp.ml.baselines.Selection` must carry the mark alongside it.

Why a field rather than a boolean
---------------------------------

A boolean is a **consumer-set flag**, which M-BASELINE.1 forbids outright — the
consumer could set it to say the search was counted.
:class:`~qrp.ml.baselines.UncountedSearch` has exactly one meaning and no
opposite, so the only way to stop carrying it is to drop it, and dropping it is
what this gate refuses.

What this gate does NOT claim
-----------------------------

It does not claim the exposure is bounded. It claims only that the exposure is
**visible** to anything holding a selection. Those are different guarantees and
conflating them would be the overclaim this repository keeps finding: the search
is still uncounted, and the mark says so rather than fixing it.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

PACKAGE_ROOT: Final = REPO_ROOT / "qrp"

#: The type whose presence in a dataclass obliges the mark.
#:
#: **``FittedBaseline``, not ``Selection``** — and the distinction is the whole
#: rule. A ``Selection`` already carries the mark, so a type holding one has the
#: exposure in hand; demanding a second copy would put the same fact in two
#: places that could disagree. What loses the mark is a type that keeps the
#: MODEL and discards the SEARCH it came out of, and a bare ``FittedBaseline``
#: field is exactly that shape.
#:
#: This gate found its own first draft wrong: scoped to ``Selection`` it flagged
#: ``BaselineComparison``, which holds a ``Selection`` and is therefore correct.
CARRIED_TYPE: Final = "FittedBaseline"

#: The type that owns the mark, and the only legitimate way to hold a fitted
#: baseline together with the search it came out of.
SELECTION_TYPE: Final = "Selection"

#: The mark itself.
MARK_TYPE: Final = "UncountedSearch"

#: The field name the mark occupies on ``Selection``.
MARK_FIELD: Final = "search"


def _annotation_names(node: ast.expr | None) -> set[str]:
    """Return every bare name mentioned in an annotation.

    Walks the annotation rather than string-matching it, so ``tuple[Selection,
    ...]`` and ``Selection | None`` are both seen for what they are.

    Args:
        node: The annotation, or ``None``.

    Returns:
        The names.
    """
    if node is None:
        return set()
    found: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            found.add(child.id)
        elif isinstance(child, ast.Attribute):
            found.add(child.attr)
        elif isinstance(child, ast.Constant) and isinstance(child.value, str):
            # A stringified annotation, which `from __future__ import
            # annotations` makes ordinary. Parsed rather than skipped: a carrier
            # written as "Selection" would otherwise be invisible here.
            try:
                found |= _annotation_names(ast.parse(child.value, mode="eval").body)
            except SyntaxError:
                continue
    return found


def _fields(node: ast.ClassDef) -> list[tuple[str, set[str], bool]]:
    """Return a class's annotated fields.

    Args:
        node: The class.

    Returns:
        Field name, the names in its annotation, and whether it has a default.
    """
    found: list[tuple[str, set[str], bool]] = []
    for statement in node.body:
        if isinstance(statement, ast.AnnAssign) and isinstance(
            statement.target, ast.Name
        ):
            found.append(
                (
                    statement.target.id,
                    _annotation_names(statement.annotation),
                    statement.value is not None,
                )
            )
    return found


def scan(root: Path = PACKAGE_ROOT) -> dict[str, list[str]]:
    """Find every type that carries a selection without carrying the mark.

    Args:
        root: Tree to scan. Parameterised so a planted fixture is scanned by the
            SAME code path the real tree is.

    Returns:
        A mapping of file name to the offending class names.
    """
    offenders: dict[str, list[str]] = {}
    if not root.exists():
        return offenders
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        bad: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            fields = _fields(node)
            carries = any(CARRIED_TYPE in names for _, names, _ in fields)
            marked = any(MARK_TYPE in names for _, names, _ in fields)
            if carries and not marked:
                bad.append(node.name)
        if bad:
            offenders[path.name] = bad
    return offenders


def candidate_count(root: Path = PACKAGE_ROOT) -> int:
    """Return how many selection-carrying types this gate inspects.

    A gate over an empty scope passes VACUOUSLY — green having checked nothing,
    indistinguishable from success (`governance.md` §8.1).

    Args:
        root: Tree to scan.

    Returns:
        The number of types carrying a selection.
    """
    if not root.exists():
        return 0
    total = 0
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and any(
                CARRIED_TYPE in names for _, names, _ in _fields(node)
            ):
                total += 1
    return total


def test_the_mark_is_mandatory_on_the_selection_itself() -> None:
    """No default, so a selection cannot be built without declaring the exposure.

    Read from the AST rather than by constructing one: a default added later
    would make every other assertion here pass while the mark quietly became
    optional.
    """
    source = PACKAGE_ROOT / "ml" / "baselines.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))

    selection = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == SELECTION_TYPE
    )
    marks = [
        (name, has_default)
        for name, names, has_default in _fields(selection)
        if MARK_TYPE in names
    ]

    assert marks == [(MARK_FIELD, False)], (
        f"Selection's uncounted mark is {marks}, expected exactly "
        f"[('{MARK_FIELD}', False)] — one field, no default. A default would let "
        f"a selection be constructed without declaring that its search was never "
        f"counted, which is the silence architecture.md 4.15 names."
    )


def test_the_mark_type_has_no_counted_variant() -> None:
    """One meaning, no opposite — which is what stops it becoming a flag.

    A boolean, or a mark with a ``counted`` sibling, would be the consumer-set
    flag M-BASELINE.1 forbids: the consumer could set it to say the search was
    counted when it was not.
    """
    source = PACKAGE_ROOT / "ml" / "baselines.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))

    mark = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == MARK_TYPE
    )
    booleans = [
        name for name, names, _ in _fields(mark) if "bool" in {n.lower() for n in names}
    ]

    assert booleans == [], (
        f"the uncounted mark carries boolean field(s) {booleans}. A boolean here "
        f"can be set to say the search WAS counted, which makes the mark a "
        f"consumer-set flag rather than a fact about the search."
    )


def test_no_type_carries_a_selection_without_the_mark() -> None:
    """The gate proper."""
    count = candidate_count()
    assert count > 0, (
        f"this gate inspected {count} selection-carrying types. A guard over an "
        f"empty scope reports green having checked nothing. If qrp/ml/baselines "
        f"has moved, the scan is looking in the wrong place."
    )

    offenders = scan()

    assert not offenders, (
        f"these carry a baseline Selection without its {MARK_TYPE}: {offenders}. "
        f"architecture.md 4.15 calls an uncounted hyperparameter search silent "
        f"multiple testing; the mark is what stops it being silent, so a type "
        f"that holds the selection and drops the mark has restored the silence."
    )


def test_the_gate_fires_on_a_planted_carrier(tmp_path: Path) -> None:
    """Observe it failing, rather than trusting that it would."""
    planted = tmp_path / "report.py"
    planted.write_text(
        "from dataclasses import dataclass\n"
        "from qrp.ml.baselines import FittedBaseline\n"
        "@dataclass(frozen=True)\n"
        "class BaselineReport:\n"
        "    model: FittedBaseline\n"
        "    title: str\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {"report.py": ["BaselineReport"]}


def test_the_gate_fires_on_a_baseline_hidden_in_a_container(tmp_path: Path) -> None:
    """``tuple[FittedBaseline, ...]`` carries one just as surely as a bare field.

    The annotation is walked rather than compared, so wrapping the model in a
    container is not a way past the gate.
    """
    planted = tmp_path / "batch.py"
    planted.write_text(
        "from dataclasses import dataclass\n"
        "from qrp.ml.baselines import FittedBaseline\n"
        "@dataclass(frozen=True)\n"
        "class BaselineBatch:\n"
        "    models: tuple[FittedBaseline, ...]\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {"batch.py": ["BaselineBatch"]}


def test_the_gate_passes_on_a_planted_carrier_that_keeps_the_mark(
    tmp_path: Path,
) -> None:
    """The negative control, without which the legal shape would be blocked too.

    A gate that flagged every selection-carrying type would satisfy the two
    tests above while making it impossible to hold a selection at all.
    """
    planted = tmp_path / "report.py"
    planted.write_text(
        "from dataclasses import dataclass\n"
        "from qrp.ml.baselines import FittedBaseline, UncountedSearch\n"
        "@dataclass(frozen=True)\n"
        "class BaselineReport:\n"
        "    model: FittedBaseline\n"
        "    search: UncountedSearch\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {}
