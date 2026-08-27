# ADR-0028: The no-order-bypasses-Risk guard discovers order paths by substring — decide the mechanism before P7.1 activates it

- **Status:** **Closed by demonstration under ruling G1** — option (a) implemented 2026-08-13
- **Tier:** 4 (it changes what a `governance.md` §9 red-line guard asserts, §4.2 clause 4)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — **the cost depends on
  which option is chosen and none has been implemented.** What is bounded:
  option (c) is a docstring and one added assertion in a single test module;
  option (b) is one registry module plus a contract change in `.importlinter`,
  which is itself a boundary edit; option (a) is a rewrite of
  `_modules_referencing` into an AST walk, roughly 40–60 lines, plus fixtures
  for each call shape it must recognise. **Measure at ratification, against the
  commit that implements the chosen option.** Recording the number now would be
  a guess presented as a measurement, which §8.8 forbids.
- **Date:** 2026-08-11
- **Milestone:** M-AUDIT.2 (recorded as defect 38 at M-AUDIT.1, unfiled until now)
- **Decision requested:** *The no-order-bypasses-Risk guard discovers order paths
  with a raw substring match over source text, so a module can satisfy the risk
  half by mentioning `RiskPort` in a comment. It activates at P7.1. Which
  discovery mechanism does it use when it does?*

## Re-tiered by ruling G1 — 2026-08-12

**Not implemented here, and deliberately so.**

Ruling G1 (`governance.md` §4.2.1) makes options (a) and (c) **strictly
strengthening**: both cause the guard to catch strictly more than a raw substring
match does, and neither permits anything it currently refuses. Both are therefore
**Tier 2 and self-accept, on demonstration**, and no longer need a signature.

**Neither is demonstrated.** G1's standard applies with unusual force here,
because this record's own analysis of option (a) says so: a structural rule that
misses a call shape reports green over a real bypass, and *"under-reporting is
worse than over-reporting, because nobody looks for what a checker did not say."*
The demonstration must therefore be **per call shape** — direct call, method
call, aliased import, injected port held as an attribute — each observed to fail,
with a negative control that must not be caught.

**Option (b) remains Founder-only.** It requires an `.importlinter` amendment,
which is a boundary change to what is *enforced* rather than a strengthening of
an existing gate, so §4.2's standing rule keeps it at Tier 3 minimum.

**The deadline is unchanged.** The guard activates at P7.1, which ratifying
ADR-0024 has now unblocked. It is vacuously safe only while `qrp/risk`,
`qrp/execution`, `qrp/live` and `qrp/paper` are empty. **That protection expires
the moment P7.1 writes a module**, and the demonstration should land before it.

## Closed by demonstration — 2026-08-13

**Option (a), structural AST discovery, is implemented.** No signature was
required and none was sought: ruling G1 (`governance.md` §4.2.1) makes a strictly
strengthening change **Tier 2 on demonstration**, and the M-GOV.1 re-tiering note
below records that options (a) and (c) qualify.

**The tier in this record's header stays 4**, because that is the tier it was
*filed* at and `governance.md` §7.6 keeps a record's account intact. What was
Tier 2 is the **act** — the strengthening — not the record.

### The demonstration

`tests/architecture/test_structural_port_discovery.py`, 12 cases.

**Caught — one case per shape this record named:**

| Shape | Caught |
|---|---|
| direct call | yes |
| method call on an injected port | yes |
| aliased import (`… import ExecutionPort as Port`) | yes |
| port held as a declared attribute | yes |

**Not caught — the negative controls, and the defect itself:**

| Prose form | Old substring rule | Structural rule |
|---|---|---|
| docstring mention | **matched** | not a reference |
| comment | **matched** | not a reference |
| string literal `MARKER = "ExecutionPort"` | **matched** | not a reference |

The comparison is asserted rather than described: one case runs the old
`marker in source` rule against all three prose forms and requires all three to
match, then requires the structural rule to match none. **That is what makes the
change measurably strengthening rather than claimed.**

A further case requires that every shape the substring rule caught as real code
is still caught — a change that catches more but misses something is a weakening,
not a strengthening, and would have needed a signature.

### What the rule is

An identifier counts when it appears as an `ast.alias`, an `ast.Name`, or an
`ast.Attribute`'s attribute. It does **not** count inside an `ast.Constant`,
which is where every docstring and string literal lands; comments never reach the
AST at all.

**A module that will not parse counts as referencing**, deliberately. A guard
that silently skips what it cannot read is a guard with a hole, and M-GATE.6's
conclusion applies: under-reporting is worse than over-reporting, because nobody
goes looking for what a checker did not say.

### What did not change

**The gate's activation is untouched.** `qrp/risk`, `qrp/execution`, `qrp/live`
and `qrp/paper` are still empty, `require_non_vacuous` still refuses a zero
scope, and the guard stays correctly skipped-but-collected until P7.1. A case
asserts exactly that, so this milestone changed **how** discovery works and not
**when** the gate fires.

**Option (b) was not taken and remains Founder-only** — it needs an
`.importlinter` amendment, which §4.2's standing rule keeps at Tier 3 minimum.
**Option (c) is superseded** by (a) having landed; it was the weaker of the two
delegable options and accepted a named hole.

**The deadline is met.** The guard now activates strong whenever P7.1 writes its
first module.

## Context

`governance.md` §9 names two non-delegable red lines. One of them —
*every order path traverses the Risk Engine* — is enforced by
`tests/architecture/test_no_order_bypasses_risk.py`, authored against empty
packages in roadmap.md P0 M0.1 and **collected but skipped** ever since.

Its discovery is a substring match. Verbatim, from `_modules_referencing`:

```python
for path in sorted(base.rglob("*.py")):
    if marker in path.read_text(encoding="utf-8"):
        matches.add(str(path.relative_to(root)))
```

The markers are the literal strings `"ExecutionPort"` and `"RiskPort"`. The
assertion is `submitters - risk_aware`.

### Why this is a defect and not a simplification

**A module satisfies the risk half by mentioning `RiskPort` in a docstring, a
comment, or a string literal.** Nothing requires the reference to be an import,
a call, or reachable code at all. A module that submits orders and merely
*mentions* the risk port in prose subtracts cleanly and the guard reports green.

This is **defect #7's shape**, and that one shipped: the CI drift check matched
the job *name* `"mypy --strict"` rather than a command that ran it, so the gate
reported present while nothing invoked it. The pattern is a check keyed on a
token's *appearance* rather than on the *thing the token names*. The project has
now recorded eight instances of *green while measuring something other than what
it claims*; this would be the ninth, sitting inside a red-line guard.

The module already records the bound honestly — M-GATE.2 wrote it down rather
than fixing it, correctly, because changing what a guard asserts is above Tier 2:

> **Discovery is a raw substring match over source text**, not a structural one.
> That is recorded here rather than silently relied on: the marker would match
> inside a comment, a docstring or a string literal […] Changing this changes
> what the guard asserts and is above Tier 2 (governance.md 8.10).

### Why the deadline is real

The guard activates at **roadmap.md P7.1 T6**. P7.1 is unblocked by ratifying
**ADR-0024** (sizing ownership). If 0024 is signed while this record is
unresolved, the guard goes live **weak**: `qrp/risk`, `qrp/execution`, `qrp/live`
and `qrp/paper` acquire code, `require_non_vacuous` starts passing because the
scope is no longer empty, and from that moment the gate reports on a property it
does not actually check.

Today the guard is vacuously safe — those packages hold no code, so
`candidate_count()` is **zero** and `require_non_vacuous` refuses. That refusal
is what stands between the current state and a silently permissive red-line gate.
It expires the moment P7.1 writes the first module.

### What is not in question

The **complementary static guarantee is already active and unaffected**:
`.importlinter` contracts 3 and 6 make `qrp.risk` and `qrp.execution`
unreachable from `qrp.strategies` today, and the contract pin
(`scripts/check_contract_pin.py`) holds their semantics. This record is about the
runtime-path guard, not the import graph.

## Options

**No recommendation is made.** This is a Tier 4 record and the choice is the
Founder's; each option is stated with what it costs and what it leaves open.

### (a) Structural AST discovery

Replace the substring match with an AST walk that identifies modules whose
**call graph** reaches the execution port, and correspondingly for the risk port.

- **Closes the defect properly.** A docstring mention stops counting; a call is
  a call.
- **Cost:** a rewrite of `_modules_referencing`, roughly 40–60 lines, plus a
  fixture per call shape it must recognise — direct call, method call, aliased
  import, injected port held as an attribute. The last is the hard one and is
  where an AST rule most plausibly under-reports.
- **Risk:** a structural rule that misses a shape reports green over a real
  bypass. M-GATE.6's own conclusion applies — *under-reporting is worse than
  over-reporting, because nobody looks for what a checker did not say.* This
  option therefore needs its own negative control and a probe per shape.

### (b) Explicit registration

Require every order-submitting module to register itself in a declared list, and
gate the registry: a module reaching `ExecutionPort` without being registered
fails, and the registration itself is checked against the risk path.

- **Turns discovery into a declaration**, which cannot be satisfied by prose.
- **Cost:** one registry module, plus an `.importlinter` contract making the
  registry the only route to the port — **a boundary-file edit, and therefore a
  second Tier 3 act** on top of this one.
- **Risk:** a registry is a thing to forget. It moves the failure from *"the
  guard did not see it"* to *"nobody registered it"*, which is more visible but
  not automatic.

### (c) Accept the substring match, bound it, and guard the bound

Keep the mechanism, document the bound in the guard's failure message rather than
only in its docstring, and add a `require_non_vacuous`-style assertion that the
risk half is not being satisfied by a match that appears **only** outside code —
i.e. refuse when a module's sole `RiskPort` occurrence is in a comment or string.

- **Cheapest by a wide margin**, and it removes the specific hole that prompted
  the record without claiming structural discovery.
- **Cost:** a docstring, one added assertion, one test module touched.
- **Risk:** it is still a text match. It stops the *docstring* satisfaction case
  and does not stop a module that assigns `marker = "RiskPort"` and never uses
  it. Choosing this means **accepting a named, bounded weakness in a red-line
  guard**, which is exactly the kind of acceptance that should be a signature
  rather than an omission.

## Three-lens checklist

- [x] **Boundaries.** No module tree, Plane or dependency contract is touched by
      this record itself. Option (b) *would* touch `.importlinter` and is flagged
      above as carrying a second boundary act.
- [x] **Scientific guarantee.** None directly. No `skill.md` statistical standard
      and no point-in-time obligation is involved; this is a runtime safety path.
- [ ] **Maintainability.** **Unsure**, and that is why this is Tier 4 rather than
      Tier 3. (a) is maintainable only if its shape coverage is itself probed,
      and a structural rule that silently under-reports is worse than the
      substring match it replaces. (c) is trivially maintainable and leaves a
      documented hole in a red line. The reversal cost is unmeasured because it
      is option-dependent.

**One "unsure" escalates one tier** (§4.3), which is consistent with the Tier 4
declared above on §4.2 clause (4) grounds.

## Consequences of leaving it open

The guard stays **skipped and collected**, which is its correct state until P7.1
(`governance.md` §9.3 — its existence before the code it guards is the point).
`require_non_vacuous` continues to refuse an empty scope, so it cannot report a
false green today.

**The risk is not now; it is at activation.** If P7.1 lands before this record is
resolved, the guard begins reporting on a property it does not check, and it does
so quietly — the failure mode of every one of the eight recorded instances of
*green while measuring nothing*.

Recording it here does not create the obligation. It makes the obligation visible
at decision time, which is the whole reason `TIER-3-4-SHORTLIST.md` exists: the
same audit that produced this record found that the shortlist had once described
blocked work as unblocked, and a summary nobody can check is how that happens.
