# Probes that cannot fail

M-AUDIT.1 mechanised **Class A** — a test asserting a token's absence while its
own module contains that token. That is one case of a larger family, and the
family has six recorded instances across three sessions.

!!! danger "The unifying property"
    The assertion's outcome is decided by the **test's own construction**, not by
    the behaviour under test. Such a test satisfies `contributing.md` §17 to the
    letter — it exists, it is green — and defeats its purpose entirely.

## The inventory

| # | Instance | Mechanism | Statically detectable? |
|---|---|---|---|
| 1 | the cp1252 test | cp1252 decodes box-drawing bytes to mojibake **without raising** | **No** — a codec's mapping table |
| 2 | `isinstance(result.detail, str)` | always true under `text=True` | **No** — needs type resolution |
| 3 | the renderer's pipe assertion | asserted the replacement it had just substituted in | **Yes** |
| 4 | the `co_names` import check | an import appears as its *full dotted string*, so the bare name is absent | **No** — a CPython bytecode fact |
| 5 | `setattr(mod, "COVERAGE_JSON", …)` | real name is `DEFAULT_REPORT`; the patch no-ops | **Yes** |
| 6 | `setattr(mod, "UV_LOCK", …)` | real name is `PYTHON_LOCK`; the patch no-ops | **Yes** |

**Three detectable, three not.** Two rules ship; one is reported undetectable.

!!! warning "An unfailable probe can manufacture a finding, not just miss one"
    Instances 5 and 6 produced two apparent **wrong-verdict findings** — gates
    "passing" on a missing file — that were artefacts of the probe. Both were
    within a sentence of being reported. `governance.md` §8.3 asks for the actual
    output rather than a claim of success; these were claims of *failure*, and
    false.

## Rule 1 — the phantom patch

`setattr` on a name a module does **not** define silently succeeds. The module
then runs against its real state and the probe reports on nothing.

`monkeypatch.setattr` **raises** on a missing attribute by default, which is the
language doing the right thing. The rule therefore fires only on the two forms
where nothing checks: the builtin `setattr`, and `monkeypatch.setattr(...,
raising=False)`.

**Three negative controls** keep it narrow:

- the same patch naming the **real** attribute — not flagged;
- `setattr` on an **object** rather than a module — `tests/core/conftest.py::set_attribute`
  exists to prove frozen value objects refuse assignment, and flagging it would
  make the rule about the word `setattr`;
- `monkeypatch.setattr` without `raising=False` — pytest already refuses it.

## Rule 2 — asserting your own substitution

`assert "\|" in row.replace("|", "\|")` tests `str.replace`, not the code under
test. The needle **is** the replacement.

The negative control is the same shape with a different needle:
`assert "z" in s.replace("|", "y")` can genuinely fail, and is not flagged. That
distinction is what makes this a rule rather than a ban on `.replace`.

## Reported undetectable — instance 2

A redundant `isinstance` against a type the annotation already guarantees.
**Measured, not assumed:**

```
uv run mypy --strict --warn-unreachable                     → Success: no issues
uv run mypy --strict --enable-error-code redundant-expr     → Success: no issues
```

Both were run against a reproduction of the exact shape — a frozen dataclass with
`detail: str` and `assert isinstance(result.detail, str)`. Neither flags it,
because `assert isinstance` is a *narrowing construct* mypy tolerates by design.

A bespoke rule would have to resolve a dataclass field's annotation through an
attribute access. **A rule that resolves types badly reports confident nonsense**,
and this project has twice shipped a checker whose first version produced false
positives. `governance.md` §8.6: record it, do not resolve it by assumption.

## The residual, priced

Instances 1, 2 and 4 rest on domain facts — a codec's mapping table, a type
system's narrowing rules, CPython's bytecode layout. **No static rule sees them.**

The general catch is **mutation testing**: mutate the code under test and assert
some test fails. Priced against this repository:

| Quantity | Measured |
|---|---|
| covered statements in `qrp/` + `scripts/` | **4,784** |
| full suite, no coverage instrumentation | **163.3 s** |
| naive sweep (whole suite per mutant) | **~217 hours** (≈ 9 days) |
| with coverage-directed test selection (≈20×) and 8 workers | **~1.4 hours per sweep**, repeated on every change |

It also needs a new dependency (`mutmut`, `cosmic-ray`), which `tech_stack.md`
governs and M-AUDIT.2's scope forbids adopting.

**Priced and not adopted.** The number is here so the decision is a decision
rather than an omission — and so that a future milestone arguing for it argues
against 217 hours rather than against an adjective.

## What this does not establish

- **The scan is clean, which is not the same as the suite being sound.** Two
  rules over 139 modules found nothing; three of the six recorded instances
  remain outside any rule's reach.
- **No CI run has ever executed.** Job 4l is wired and unproven, like the others.
- Class A (`tests/architecture/test_self_defeating_assertions.py`) remains a
  separate checker. It is not duplicated here.
