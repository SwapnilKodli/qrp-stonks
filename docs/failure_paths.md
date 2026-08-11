# Failure-path hardening

M-GATE.2 asked whether a gate **can** fail. M-GATE.4 asked whether it covers its
claimed surface. M-GATE.5 asked whether the contracts have **changed**. None
asked: when a gate does fail, **does it report correctly?**

!!! danger "A gate's reporting path is its least-exercised code"
    It runs only when something is already wrong. So a defect there survives
    every green run — and does maximum damage, because **a gate that crashes is
    indistinguishable from a tooling error**. In CI that gets retried, or
    dismissed as flakiness, or read as *"the check is broken"* rather than *"the
    check is telling you something."*

## The `relative_to` class

`Path.relative_to` **raises** `ValueError` for a path outside the base rather
than falling back. That cost this project **four** occurrences, three of them
inside a branch that was in the middle of reporting a finding:

| # | Site | Where |
|---|---|---|
| 1 | `check_gate_parity._read` | inside `raise FileNotFoundError` |
| 2 | M-AUDIT.1's Class A checker | building a `Finding` for a `tmp_path` module |
| 3 | `render_defect_map.main` | the success message, when the destination is redirected |
| 4 | `check_contract_pin._load_pin` | inside `raise FileNotFoundError`, found by the test written to prove that refusal works |

Three occurrences triggered mechanisation for the self-defeating assertion
string. This is at four, so it is mechanical now:
`tests/architecture/test_relative_path_fallbacks.py`.

### The rule, and why it is narrow

A `x.relative_to(base)` call is **safe** when either it sits inside a `try`
catching `ValueError`, or `x` is bound by iteration over `base.glob(...)`,
`base.rglob(...)` or `base.iterdir()` — where membership holds by construction.

Three refinements were needed, each found by the checker misbehaving:

- **Comprehensions are not `ast.For`.** The first version flagged its own
  negative control, because `docs_on_disk` is a set comprehension.
- **A glob base may be a *descendant* of the `relative_to` base.**
  `(REPO_ROOT / "tests").rglob(...)` is safe against `relative_to(REPO_ROOT)`,
  and `CORE_DIR.rglob(...)` against `relative_to(CORE_DIR.parents[1])`.
- **Bindings must be scoped to the enclosing function.** A module-wide map let a
  safe `for path in X.glob(...)` in one function mark every *other* function's
  `path` safe — which silently hid a real finding in `check_tier_gating.main`.
  **A checker that under-reports is worse than one that over-reports**: nobody
  goes looking for what it did not say.

Seven sites were remediated with the `check_doc_integrity._named` idiom. The
negative control — a constructive computation and a guarded one — stays unflagged.

## The hostile-input matrix

Every gate's failure path, driven with a path outside the repository, bytes
cp1252 cannot decode, a missing file, an empty file, and a long Windows path.

| Gate | missing | empty | undecodable | outside repo | long path |
|---|---|---|---|---|---|
| `check_critical_coverage` | exit 2 | exit 2 | exit 2 | exit 2 | exit 2 |
| `check_performance_budgets` | exit 2 | exit 2 | exit 2 | exit 2 | exit 2 |
| `generate_sbom` | exit 2 | exit 1 | exit 2 | exit 2 | n/a |
| `check_contract_pin` | exit 2 | exit 2 | exit 2 | exit 2 | exit 1 |
| `check_doc_integrity` | exit 2 | — | exit 2 | exit 2 | n/a |
| `check_gate_parity` | exit 2 | — | n/a | exit 2 | n/a |
| `check_tier_gating` | exit 2 | n/a | n/a | n/a | n/a |
| `migrate` | refuses | refuses | refuses | n/a | n/a |

**Nine cells produced a traceback before this milestone.** All now report. The
`n/a` cells are recorded, not silently skipped: a gate that takes no path
argument has no path-outside-repo case, and `check_tier_gating` reads git rather
than a file.

`generate_sbom` on an **empty** lockfile exits 1 with *"THE COMMITTED SBOM IS
STALE"* rather than naming the empty lockfile. That is a correct refusal with an
imprecise diagnosis — recorded, not fixed, because changing it would change what
the gate asserts.

### Two findings that were not findings

The first pass reported four gates **passing** on a missing report and three on a
missing lockfile — an apparent wrong verdict, twice.

Both were artefacts of the probe. `setattr` on a **missing** attribute silently
succeeds, so patching `COVERAGE_JSON` (the real name is `DEFAULT_REPORT`) and
`UV_LOCK` (really `PYTHON_LOCK`) left the gates reading the real files. The probe
now asserts the attribute exists before patching — Class B applied to the probe
itself.

**No gate returns a wrong verdict.** Every failure path either reports or, before
this milestone, crashed.

## Remediation: name the exception, never broaden the handler

`UnicodeDecodeError` is a subclass of `ValueError`, **not** `OSError` — which is
exactly why it escaped `except (SurfaceError, OSError)` in `check_contract_pin`.

Every fix names the exact exceptions (`json.JSONDecodeError`,
`UnicodeDecodeError`, `tomllib.TOMLDecodeError`) and converts them into a
readable message with a non-zero exit. **None widens to `Exception`**, because a
handler wide enough to catch everything turns every future defect into a tidy
exit 2 — strictly worse than the crash it replaced.

## Defect 43's rendering half — closed

The cold-clone harness reconfigures stdout to UTF-8 so a stage's arbitrary output
cannot crash the report. It was inline in `main`, and **pytest replaces
`sys.stdout` with a capture object that is not a `TextIOWrapper`**, so the branch
never ran under test.

Extracting it as `verify_cold_clone.force_utf8_stdout()` makes it reachable. The
test builds a real cp1252 `TextIOWrapper`, asserts a box-drawing character
**raises** on it unaided, then asserts it does not after the call.

This closes the half that has appeared in every UNVERIFIED list since M-AUDIT.1.

## What this does not establish

- **No CI run has ever executed.** Job 4k is wired and unproven, like the others.
- The matrix covers the check scripts. `scan_dependencies.py` is on-demand and
  not in the default chain; its failure paths are unexercised here.
- A **long path** is exercised at ~250 characters. Windows `MAX_PATH` behaviour
  beyond 260 without long-path support is not tested.
