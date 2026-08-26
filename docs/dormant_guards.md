# The dormant guards — **neither is dormant any longer**

Two gates enforce `governance.md` §9's non-delegable red lines. Both were
**collected and skipped since Phase 0**, and until M-GATE.2 **neither had ever
been observed to fail** — which by §8.1's own definition made them assertions
rather than gates.

| Guard | Asserts | Activated |
|---|---|---|
| ~~**anti-deployment**~~ | No `evaluation` / `learning` / `research_memory` code writes an MLflow registry alias | **M12.A U3** — see [the activation](#the-anti-deployment-activation-m12a-u3) |
| ~~**no-order-bypasses-Risk**~~ | Every order path traverses the Risk Engine | **P8.1c** — see [backtest execution](backtesting.md#the-gate-activation) |

Both are now live. Deleting either is a §10 tripwire — and so is re-skipping
one, which `test_gate_integrity.py::test_activated_guard_is_present_and_carries_no_skip`
and `test_dormant_guard_probes.py` both assert against, reading the decorator
list from the **AST** rather than the source text.

This page keeps its name because what it records is the discipline, not the
state: a gate authored before the code it guards, held skipped-but-collected,
and activated only after being *observed failing*.

## The anti-deployment activation (M12.A U3)

The sequence, in this order and no other.

**1 — the scope, and what the guard actually examines.**

```
RESEARCH_SIDE_PACKAGES = ('evaluation', 'learning', 'research_memory')
ALIAS_WRITING_CALLS    = ['delete_registered_model_alias',
                          'set_registered_model_alias',
                          'transition_model_version_stage']

candidate_count()  BEFORE M12.A (main @ ce76df7):  0
candidate_count()  AFTER  M12.A U1+U2:            63
```

M-GATE.2 measured the *before* figure: twelve docstring-only `__init__.py` files
and **zero `ast.Call` nodes**. `require_non_vacuous()` refuses a zero-candidate
scope by design, so the guard could not honestly have activated at any point in
those eight milestones.

**2 — still vacuous?** No. M12.A U2's `qrp/evaluation/retirement.py` is the first
real code in the learning plane.

**3 — observed failing, then passing.** Both through the guard's own
`_scan_package(package, root)`, which has been parameterised on `root` since
M-GATE.2 for exactly this: *a probe against a reimplementation would prove
something about the reimplementation.*

Against a fixture whose learning-plane module promotes a model:

```
AssertionError: research-side packages must never write an MLflow registry
alias, but found: {'qrp/learning/deploy.py': ['set_registered_model_alias']}.
Promotion is legal only via the ARCHITECTURE.md 18.2 path: immutable
validation_history row -> Governance Gate with an independent reviewer and
four-eyes -> @challenger -> shadow -> canary -> @champion, with armed rollback.
See skill.md Core Axiom 6.
```

Against the real tree:

```
require_non_vacuous(real tree) -> PASSED (63 call expressions)
_scan_package over qrp/ -> {}  (empty: True)
```

**4 — only then was the skip removed.**

| | before | after |
|---|---|---|
| suite skips | 8 | **7** |
| departed skip | `test_anti_deployment.py:154` — *"Activated in ROADMAP P12.6 — target code does not yet exist"* | — |
| deferred guards | **1** | **0** |

!!! danger "`governance.md` §9.3 still says P12.6, and it is a boundary file"
    §9.3 names both activation points and both are now wrong: *"activates in
    P12.6"* for this guard and *"activates in P7.1"* for its sibling, which in
    fact activated at P8.1c.

    `governance.md` is a **boundary file**, so correcting it needs a ratified
    Tier 3+ ADR — and a Tier 2 correction cannot record itself there. **This is
    the second instance of the gap [ADR-0025](adr/0025-boundary-files-scope-vs-tier.md)
    was opened for**, the first being P7.1b's correction of the sibling guard.
    Reported, not edited.

    `CLAUDE.md` is not a boundary file and has been corrected.

## The activation point was corrected at P7.1b

P7.1b was the milestone that `CLAUDE.md` and `governance.md` §9.3 both named as
the no-order guard's activation. **It could not honestly activate there**, and
the determination was made before any other work in that milestone:

```
scope (ORDER_SUBMITTING_PACKAGES) : ('live', 'paper', 'backtesting', 'execution')
qrp/live         files=1  modules referencing ExecutionPort: []
qrp/paper        files=1  modules referencing ExecutionPort: []
qrp/backtesting  files=1  modules referencing ExecutionPort: []
qrp/execution    files=1  modules referencing ExecutionPort: []
candidate_count() over the real tree = 0
```

Run un-skipped, the guard refuses:

```
AssertionError: the no-order-bypasses-Risk guard found 0 modules referencing
ExecutionPort across ('live', 'paper', 'backtesting', 'execution'). … an empty
submitters set makes it trivially true whatever risk_aware holds -- the guard
reports green having checked nothing.
```

**A gate switched on to fail is worse than one honestly dormant**, and widening
its scope to `qrp/risk` to manufacture candidates would be the inverse of what a
gate is for — `risk` is not an order-submitting package.

The corrected milestone is **P8.1**, on the roadmap's own words: P8.1 T5 is
*"reuse the SAME `ExecutionPort`/`Strategy`/`Portfolio`/`Risk` objects as live
(byte-identical)"*, which puts the first `ExecutionPort`-referencing code inside
`qrp/backtesting` — a package already in scope. P9.1 and P9.2 then broaden it to
`qrp/execution`. P8.1 is the earliest point the guard inspects anything.

The negative control, run on a populated fixture tree through the same code
path:

```
populated fixture tree candidate_count() = 1
require_non_vacuous(populated fixture) -> PASSED (no refusal)
bypassing modules                        = []
bypassing fixture candidate_count()      = 1
bypassing modules                        = ['qrp/live/promoter.py']
```

The refusal fires on the real tree; the guard passes on a compliant populated
tree and catches a bypassing one. That pair is ruling G1's demonstration, so the
correction is Tier 2 and self-accepting.

!!! warning "`governance.md` §9.3 still says P7.1"
    It is a `BOUNDARY_FILES` entry, so correcting it needs a ratified Tier 3+
    ADR. It is **reported, not edited**. `CLAUDE.md`, this page and the guard
    module are not boundary files and carry the correction.

## The no-order guard's discovery is now structural

**Closed 2026-08-13 by ADR-0028 option (a), demonstrated under ruling G1 rather
than signed.**

Discovery used to be `if marker in path.read_text()`. A module satisfied the risk
half by mentioning `RiskPort` in a **docstring** — defect #7's shape, a check
keyed on a token's *appearance* rather than on the thing it names, inside a
`governance.md` §9 red line.

An identifier now counts only as **code**: an `ast.alias`, an `ast.Name`, or an
`ast.Attribute`'s attribute. Never inside an `ast.Constant`, which is where every
docstring and string literal lands; comments never reach the AST at all.

| Shape | Old substring rule | Structural rule |
|---|---|---|
| direct call | matched | **caught** |
| method call on an injected port | matched | **caught** |
| aliased import | matched | **caught** |
| port held as a declared attribute | matched | **caught** |
| docstring mention | **matched** | not a reference |
| comment | **matched** | not a reference |
| string literal `MARKER = "ExecutionPort"` | **matched** | not a reference |

`tests/architecture/test_structural_port_discovery.py` proves each row. One case
runs the **old** rule against all three prose forms and requires all three to
match, so the strengthening is measured rather than claimed; another requires
every shape the old rule caught to still be caught, because a change that catches
more but misses something is a weakening.

**A module that will not parse counts as referencing.** A guard that silently
skips what it cannot read is a guard with a hole.

**The activation is unchanged by ADR-0028.** The four packages are still empty,
`require_non_vacuous` still refuses the zero scope, and the guard stays
skipped-but-collected. What ADR-0028 changed is *how* discovery works, not *when*
the gate fires — so when P8.1 writes its first module, the gate activates
**strong**.

## Both passed vacuously at M-GATE.2 — and neither does now

This was the milestone's headline finding, and it was not a defect — it was a
property nobody had measured.

| Guard | Files scanned | **What it examined at M-GATE.2** | **Today** |
|---|---|---|---|
| anti-deployment | 12 | **0 `ast.Call` nodes** | **63** — `qrp/evaluation` holds real code as of M12.A U2 |
| no-order-bypasses-Risk | 4 | **0 modules referencing `ExecutionPort`** | populated since P8.1c |

The rest of this section records the state as measured at M-GATE.2. The
anti-deployment guard's scope stopped being empty at **M12.A U2**, when
`qrp/evaluation/retirement.py` became the first real code in the learning plane.
`test_dormant_guard_probes.py` pins the new disposition, and whether the guard
can honestly *activate* is M12.A U3's determination.

The research-side packages hold twelve docstring-only `__init__.py` files, so the
AST walk inspects **zero call expressions**. The no-order guard's assertion is
`submitters - risk_aware`, and `submitters` is **empty** — so the difference is
empty *whatever the other set contains*.

**Both are structurally incapable of failing today.** That is legitimate: the
code they guard does not exist. What is not legitimate is reading their pass as
evidence, and that is what a reader at P8.1 or P12.6 would naturally do.

!!! danger "A guard over an empty scope now refuses"
    `require_non_vacuous()` in each module fails loudly when the scope contains
    no candidates, naming the guard and the empty scope. It runs **only on
    activation** — while the test is skipped it is never reached, which is
    correct today.

    This is the same refusal `check_gate_parity.main()` makes when an extractor
    returns nothing. Vacuous truth is the failure mode, and it is invisible
    precisely because it is indistinguishable from success.

## Discovery mechanisms — one is structural, one is not

**Recorded plainly, because the difference matters and only one is sound.**

### anti-deployment — AST walk, name-matched

Parses each module and walks for `ast.Call` nodes whose `func.attr` or `func.id`
is in `ALIAS_WRITING_CALLS` (`set_registered_model_alias`,
`delete_registered_model_alias`, `transition_model_version_stage`).

Robust against comments and string literals — a mention in prose is not a call.
But it matches the **method name**, not the receiver, and the forbidden set is
**closed**: a promotion method not in the list is not exempted, it is simply
never looked for.

### no-order-bypasses-Risk — raw substring match

```python
if marker in path.read_text(encoding="utf-8"):
```

This is **not structural**. `"ExecutionPort"` would match inside a comment, a
docstring or a string literal, and a module could satisfy the risk half by
*mentioning* `RiskPort` in prose without ever calling it.

**This is defect #7's shape — the CI check that matched the job name
`"mypy --strict"` rather than running it — inside a red-line guard.** It is
recorded and **not fixed**: changing how a guard discovers violations changes
what it asserts, which is Tier 4 under `governance.md` §8.10 and was not
M-GATE.2's to do.

The complementary static guarantee *is* sound and *is* active: import-linter
contracts 3 and 6 make `qrp.risk` and `qrp.execution` structurally unreachable
from `qrp.strategies`, with mutation cases proving they fire by name.

## No exemption mechanism exists

Audited structurally over each module's collection constants, not by grepping
source — the first attempt grepped for `EXEMPT` and matched the no-order guard's
own error message, *"do not add an exemption"*.

| Module | Collection constants |
|---|---|
| `test_anti_deployment` | `RESEARCH_SIDE_PACKAGES`, `ALIAS_WRITING_CALLS` |
| `test_no_order_bypasses_risk` | `ORDER_SUBMITTING_PACKAGES` |

All three are **scope** definitions, which are the inverse of exemptions: a name
absent from `ALIAS_WRITING_CALLS` is not excused, it is never looked for. A test
pins this set, so a new collection constant — scope change or exemption registry
— has to be read before it is trusted.

## Both are now observed firing

`tests/architecture/test_dormant_guard_probes.py` runs each guard's **own scan
function**, parameterised by root, against a synthetic tree that violates it. A
probe against a reimplementation would prove something about the
reimplementation.

Every probe has a negative control, following the mutation-gate idiom: a probe
that fails on everything proves nothing.

| Probe | Known-bad input | Control |
|---|---|---|
| anti-deployment | a learning-plane module calling `set_registered_model_alias` | the same module reading the registry only |
| — per call | each of the three forbidden names, separately | — |
| no-order | a `live` module reaching `ExecutionPort` with no `RiskPort` | the same path with `risk.evaluate` first |
| vacuity | an empty tree | a populated tree |

Fixtures live under `tmp_path`, never in `qrp/`, and compute no position size,
notional or veto decision.

## The network guard's bound is breached

`governance.md` §8.4 states its own limit — that `urllib.request.urlopen` is the
chokepoint only because nothing else in the lockfile carries a transport. **That
sentence had never been re-tested.** It has now.

**Method:** enumerate all 84 distributions in `uv.lock`; classify each by known
role; probe the fixture with a transport it does not patch. Classification is by
what a package *is*, not by import-scanning every wheel — which cannot be done
offline and would not be honest to claim.

| Locked and transport-capable | Transport | Caught? |
|---|---|---|
| `requests` | its own urllib3-backed session | **No** |
| `urllib3` | raw HTTP connection pooling | **No** |
| `arcticdb` | bundled C++ S3 client — not Python at all | **No** |

**scikit-learn and scipy are clean.** Neither ships an HTTP client.
`sklearn.datasets`' fetchers use `urllib.request` and *are* caught.

`osv-scanner` is outside both the audit and the fixture: a Go binary invoked as a
subprocess by a script, never from the default suite.

**The probe:** a raw socket to a closed loopback port returns
`ConnectionRefusedError`, not the fixture's `AssertionError`. The guard never
sees the connection. **Breached in fact, not in theory** — recorded as
[ADR-0027](adr/0027-network-guard-scope.md) and deliberately not fixed, because
widening a standing gate's scope is Tier 4.

## What remains open

- **Neither guard has ever run against real code**, and will not until P8.1 and
  P12.6. The probes prove the mechanisms fire; they do not prove the guards will
  catch a real violation in code nobody has written.
- **The no-order guard's substring discovery** stands uncorrected. It needs its
  own record.
- **ADR-0027 is unratified**, so §8.4 still states a bound the measurement
  contradicts.
