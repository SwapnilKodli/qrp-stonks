"""No LLM in the learning plane or the training pipeline. M12.A U2.5.

`skill.md` Core Axiom 6 and `tech_stack.md` §3.9 Prohibited. `architecture.md`
§21.2 makes the Learning plane the thing that *launches research and never
deploys it*, and §18.1 denies it every write that touches production.

**This is where a language model feels most natural and is most dangerous.** A
summariser that ranks candidate strategies is a promotion decision wearing
prose; an "explanation" of a drawdown is an attribution nothing validated. The
prohibition is not about validation paths narrowly — it covers summarising,
explaining and ranking, and there is no exception for "just the analysis".

So it is asserted structurally rather than reviewed for: an AST walk over the
learning plane and the training pipeline, refusing both an **import** of an LLM
client and a **name** that reads like one.

The one declared exception, and why it is declared rather than silent
----------------------------------------------------------------------

``qrp/learning/hypotheses/`` is described by `architecture.md` §3.1 as
*"hypothesis generation from research memory (LLM-assisted, gated)"*. That is
the architecture's own decision and this test may not overturn it, so the path
is **excluded by name with the citation attached** — the ``UNPROBED_GATES``
idiom, where a gap is stated rather than implied absent.

It is empty today. When it is not, its gate is `architecture.md` §18.1's plane
rights and §18.2's promotion path, not this file.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

import pytest

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: Packages this scan covers: the three learning-plane packages, plus the
#: training pipeline M12.A U1 populated. ``qrp/ml`` is in scope because a model
#: trained by a language model is the same failure arriving one layer down.
SCANNED_PACKAGES: Final = (
    "evaluation",
    "learning",
    "research_memory",
    "ml",
)

#: Paths excluded from the scan, each with the reason. **Asserted non-empty and
#: justified**, so the exclusion is visible in the test output rather than
#: implied absent.
DECLARED_EXCEPTIONS: Final[dict[str, str]] = {
    "qrp/learning/hypotheses": (
        "architecture.md 3.1 describes this package as 'hypothesis generation "
        "from research memory (LLM-assisted, gated)'. That is the "
        "architecture's own decision and a test may not overturn it; the gate "
        "on it is 18.1's plane rights and 18.2's promotion path, not this "
        "file. The package is empty today."
    ),
}

#: LLM client libraries. An import of any of them is the prohibition breached in
#: the most direct way there is.
_LLM_PACKAGES: Final = frozenset(
    {
        "openai",
        "anthropic",
        "langchain",
        "langchain_core",
        "langchain_community",
        "llama_index",
        "litellm",
        "ollama",
        "cohere",
        "mistralai",
        "transformers",
        "sentence_transformers",
        "vllm",
        "guidance",
        "instructor",
        "dspy",
    }
)

#: Tokens that name a language-model interaction even when the client is
#: hand-rolled. A ``def summarise_with_prompt`` importing nothing still does the
#: thing the axiom forbids.
_LLM_TOKENS: Final = frozenset(
    {"llm", "gpt", "prompt", "completion", "chat_model", "embedding_model"}
)


def scanned_sources() -> tuple[Path, ...]:
    """Return every Python module in scope, honouring the declared exceptions.

    Returns:
        The module paths, sorted.
    """
    excluded = tuple(REPO_ROOT / path for path in DECLARED_EXCEPTIONS)
    found: list[Path] = []
    for package in SCANNED_PACKAGES:
        for path in sorted((REPO_ROOT / "qrp" / package).rglob("*.py")):
            if any(path.is_relative_to(skip) for skip in excluded):
                continue
            found.append(path)
    return tuple(found)


def _root(module: str) -> str:
    """Return the top-level name of a dotted module path.

    Args:
        module: The dotted path.

    Returns:
        Everything before the first dot.
    """
    return module.split(".")[0]


def llm_uses_in(tree: ast.AST) -> tuple[str, ...]:
    """Return every way this tree reaches a language model.

    Args:
        tree: A parsed module.

    Returns:
        One finding per violation, empty when the module uses none.
    """
    findings: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            findings.extend(
                f"line {node.lineno}: imports {alias.name}"
                for alias in node.names
                if _root(alias.name) in _LLM_PACKAGES
            )
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module is not None
            and _root(node.module) in _LLM_PACKAGES
        ):
            findings.append(f"line {node.lineno}: imports from {node.module}")
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            hit = _token_in(node.name)
            if hit is not None:
                findings.append(f"line {node.lineno}: {node.name} names {hit!r}")
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            hit = _token_in(node.id)
            if hit is not None:
                findings.append(f"line {node.lineno}: binds {node.id} naming {hit!r}")
    return tuple(findings)


def _token_in(name: str) -> str | None:
    """Return the LLM token an identifier contains, if any.

    Args:
        name: The identifier.

    Returns:
        The matched token, or ``None``.
    """
    lowered = name.lower()
    for token in sorted(_LLM_TOKENS):
        if token in lowered:
            return token
    return None


def _named(path: Path) -> str:
    """Return a repository-relative name, or the bare filename if outside it.

    ``Path.relative_to`` RAISES for a path outside its base, and this call sits
    inside a branch that only runs when something is already wrong -- where a
    traceback would replace the finding the gate was trying to report. The
    fallback idiom is ``check_doc_integrity._named``'s, and
    ``tests/architecture/test_relative_path_fallbacks.py`` is what caught its
    absence here.

    Args:
        path: The module path.

    Returns:
        The relative path, or the filename.
    """
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


def test_the_walk_has_something_to_walk() -> None:
    """A scan over docstring-only modules would report green having read nothing."""
    sources = scanned_sources()
    substantive = [path for path in sources if path.name != "__init__.py"]

    assert len(sources) >= 10, sorted(path.name for path in sources)
    assert substantive, (
        "every module in scope is a package initialiser, so this scan inspects "
        "no behaviour. It was written after M12.A put real code in qrp/ml and "
        "qrp/evaluation; if that code has gone, so has the reason to believe "
        "this gate means anything."
    )


def test_no_module_in_scope_reaches_a_language_model() -> None:
    """The learning plane and the training pipeline, module by module."""
    for path in scanned_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        findings = llm_uses_in(tree)

        assert not findings, (
            f"{_named(path)} reaches a language "
            f"model: {list(findings)}. skill.md Core Axiom 6 and tech_stack.md "
            f"3.9 forbid it, and there is no exception for summarising, "
            f"explaining or ranking -- a summariser that ranks strategies is a "
            f"promotion decision wearing prose."
        )


PLANTED: Final = (
    ("client-import", "import openai\n", "imports openai"),
    (
        "client-from",
        "from anthropic import Anthropic\n",
        "imports from anthropic",
    ),
    (
        "submodule-import",
        "import langchain.chains\n",
        "imports langchain.chains",
    ),
    (
        "hand-rolled-function",
        "def build_prompt(record):\n    return record\n",
        "names 'prompt'",
    ),
    (
        "hand-rolled-class",
        "class LlmRanker:\n    pass\n",
        "names 'llm'",
    ),
    (
        "bound-name",
        "completion = call_the_thing()\n",
        "naming 'completion'",
    ),
)


@pytest.mark.parametrize(
    ("label", "source", "expected"), PLANTED, ids=[case[0] for case in PLANTED]
)
def test_each_rule_fires_on_a_planted_language_model(
    label: str, source: str, expected: str
) -> None:
    """`governance.md` §8.1 — proven to fire, not assumed to.

    Args:
        label: What was planted.
        source: The planted module body.
        expected: The finding it must produce.
    """
    findings = llm_uses_in(ast.parse(source))

    assert findings, f"the {label} plant produced no finding; the rule is dead."
    assert any(expected in finding for finding in findings), (
        f"the {label} plant produced {list(findings)}, none mentioning {expected!r}."
    )


def test_ordinary_research_code_is_not_a_finding() -> None:
    """The rules leave the plane able to do its work.

    A rule that flagged ``assess``, ``concurrency`` or a Decimal computation
    would be satisfied only by an empty package.
    """
    permitted = (
        "from decimal import Decimal\n"
        "import polars as pl\n"
        "def assess(behaviour, criteria) -> Assessment:\n"
        "    return Assessment(behaviour, ())\n"
        "class SampleWeights:\n"
        "    pass\n"
        "weights = compute(Decimal(1))\n"
    )

    assert llm_uses_in(ast.parse(permitted)) == ()


def test_the_declared_exceptions_are_named_and_justified() -> None:
    """The gap is stated, not implied absent — the ``UNPROBED_GATES`` idiom.

    A scan that silently skipped a package would claim coverage it does not
    have, which is worse than an honest gap.
    """
    assert DECLARED_EXCEPTIONS, (
        "DECLARED_EXCEPTIONS is empty, which claims the scan covers every "
        "module in every package it names. architecture.md 3.1 sanctions one "
        "LLM-assisted package, so that is not true."
    )
    for path, reason in DECLARED_EXCEPTIONS.items():
        assert (REPO_ROOT / path).exists(), (
            f"{path} is excluded but does not exist. An exclusion for a path "
            f"that is not there hides nothing and would hide something if the "
            f"path came back under a different name."
        )
        assert "architecture.md" in reason, path
        assert len(reason.strip()) > 80, path


def test_the_excluded_package_is_still_empty() -> None:
    """And when it stops being empty, this says so rather than the exclusion hiding it.

    `architecture.md` §3.1 sanctions an LLM there **gated**. The gate is §18.1's
    plane rights and §18.2's promotion path, and neither exists yet — so code
    arriving in that package before they do is a finding, reported here because
    this is the file that stopped looking at it.
    """
    hypotheses = REPO_ROOT / "qrp" / "learning" / "hypotheses"
    modules = [path for path in hypotheses.rglob("*.py") if path.name != "__init__.py"]

    assert not modules, (
        f"qrp/learning/hypotheses now holds {[p.name for p in modules]}, and "
        f"this scan does not read it. architecture.md 18.2's promotion path is "
        f"P12.6's and does not exist yet, so an LLM-assisted generator arriving "
        f"before its gate is a finding rather than progress."
    )
