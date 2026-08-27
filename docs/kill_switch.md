# The kill switch

`skill.md` §14: even fully automated systems have human operators, and their
discretionary interventions are the most common cause of failure. The immutable
operator rules are encoded here or nowhere.

P7.1a built the thing that can say no. This is the thing that stops the system
when saying no is no longer enough.

## The state machine

Transcribed from `architecture.md` §9.3 and **compared against it edge by edge,
in both directions**, by a test that parses the Mermaid block out of the document
rather than transcribing it a second time.

```mermaid
stateDiagram-v2
  [*] --> NORMAL
  NORMAL --> DEGRADED: soft limit breach
  DEGRADED --> NORMAL: recovered
  DEGRADED --> HALT_NEW: hard limit / drawdown
  HALT_NEW --> FLATTEN: circuit breaker
  FLATTEN --> SHUTDOWN: emergency
  HALT_NEW --> NORMAL: manual documented reset
  SHUTDOWN --> [*]
```

| from | to | trigger | in §9.3 | implemented |
|---|---|---|---|---|
| NORMAL | DEGRADED | soft limit breach | yes | yes |
| DEGRADED | NORMAL | recovered | yes | yes |
| DEGRADED | HALT_NEW | hard limit / drawdown | yes | yes |
| HALT_NEW | FLATTEN | circuit breaker | yes | yes |
| FLATTEN | SHUTDOWN | emergency | yes | yes |
| HALT_NEW | NORMAL | manual documented reset | yes | yes |

Six documented, six implemented, **no asymmetry in either direction**. ADR-0010
exists because the *order* FSM was transcribed with two edges missing and the gap
was found only by this comparison; here it is mechanical.

### What the diagram does not draw

**24 of the 30 `(state, trigger)` pairs are refused**, and the absences carry as
much weight as the edges:

| from | legal triggers |
|---|---|
| NORMAL | soft limit breach |
| DEGRADED | hard limit / drawdown · recovered |
| HALT_NEW | circuit breaker · **manual documented reset** |
| FLATTEN | emergency |
| SHUTDOWN | *(terminal — none)* |

There is no way back from `FLATTEN`, no automatic exit from `HALT_NEW`, and
`SHUTDOWN --> [*]` is the terminal marker rather than a transition.

!!! warning "A hard breach from `NORMAL` escalates in two steps"
    §9.3 draws no `NORMAL → HALT_NEW`, so a hard limit or drawdown breach
    arriving from a clean book reaches `HALT_NEW` on the **second** observation,
    via `DEGRADED`. The system accepts new risk for one observation after the
    hard breach.

    That is the diagram's shape, not a choice made in the code. It is **reported
    as [ADR-0031](adr/0031-kill-switch-missing-escalation-edge.md), Proposed —
    awaiting Founder**, with three options and no recommendation, because
    `governance.md` §9 makes this non-delegable. The edge was **not** added.

## The manual reset

**`HALT_NEW → NORMAL` is the only way back, and it is manual.** No timeout, no
auto-recovery, no retry, no exponential backoff that eventually resumes.

### Who may perform it, and what it demands

`ManualReset` requires an **operator identity** and a **rationale**, and refuses
a blank either:

```
InvariantViolationError: a manual reset must name the operator performing it.
skill.md 14 requires every intervention logged with timestamp and rationale, and
separation of duties means an anonymous reset cannot be reviewed at all. There is
no default operator.
```

```
InvariantViolationError: a manual reset must state its rationale. skill.md 14
requires a post-mortem after any limit breach, and a reset with no recorded
reason leaves nothing to post-mortem. Resuming trading is a decision; it has to
be an explained one.
```

`skill.md` §14 also requires **separation of duties**: the person who researches
a strategy should not be the sole person who can disable its risk limits. This
milestone records *who*; enforcing *which* identities may reset is an
authorisation question with no home in the platform yet, and is not implemented.

### The absence is the guarantee

`KillSwitch`'s public surface is `{observe, reset, state, log,
consecutive_vetoes, is_terminal, halts_new_risk}` — no `recover`, no `resume`,
no `clear`, no `timeout`, no `set_state`. And `observe()` **cannot emit**
`MANUAL_RESET` **for any input**: an AST walk asserts that `reset` is the only
method referencing the trigger in code, and a property test drives arbitrary
observation sequences from `HALT_NEW` and asserts none reaches `NORMAL`.

The AST walk matters. A substring search reports `observe` and `_advance` too,
because both *mention* the trigger in their docstrings while neither constructs
it — defect #7's shape exactly, and the reason ADR-0028 replaced substring
discovery with `references_in_code`.

## The transition log

**Append-only and hash-chained.** Every record carries its predecessor's digest;
`verify()` re-derives the whole chain.

| what | how |
|---|---|
| amend an entry | detected — the content no longer hashes to the recorded digest |
| delete an entry | detected — sequence and position disagree at that point |
| reorder entries | detected — the predecessor link breaks |
| write through `entries` | impossible — it returns a `tuple` |

`TransitionLog`'s surface is `{append, entries, head_digest, verify}`. There is
no `amend`, no `delete`, no `pop`, no `truncate`, no `__setitem__`.

The digest is a pure function of the record's content and the predecessor's
digest — no clock, no randomness, and **not** the builtin `hash`, whose string
seed is randomised per process. That is the reasoning
`qrp.core.order.derive_client_order_id` records, and this reuses its idiom rather
than inventing a second one.

### Written before, not after

`architecture.md` §9.3 requires every transition logged immutably. The append
happens **first**, and the new `KillSwitch` is constructed from its result:

```python
self.log.append(...)          # if this raises, nothing below runs
return KillSwitch(state=destination, ...)
```

So there is no window in which the system has moved and the record has not. The
ordering is proved rather than asserted about: a log whose `append` raises leaves
the machine in its original state, with an empty chain.

**Nothing is logged when no edge is taken.** The log records transitions; an
entry for "observed, no change" would make the chain a record of observations
instead.

## Circuit breakers

Keyed off P7.1a's `Veto`. A ruling's `binding_controls` are classified by the
configured `BreakerPolicy`:

| classification | effect |
|---|---|
| `soft_controls` | `NORMAL → DEGRADED`, and the control table is de-grossed |
| `hard_controls` | `DEGRADED → HALT_NEW` |
| `consecutive_vetoes_to_trip` | consecutive vetoes in `HALT_NEW` → `FLATTEN` |
| `emergency_controls` | breached in `FLATTEN` → `SHUTDOWN` |

A control appearing in both `soft_controls` and `hard_controls` is **refused at
construction** — an ambiguous classification would resolve by whichever branch
happened to be evaluated first. An empty classification is refused too: a
severity that classifies nothing is a kill switch that cannot be reached rather
than one that is off.

An approval **breaks the streak**. The breaker needs *consecutive* vetoes.

### A breaker can only tighten

`degross()` derives a new control table by calling `tighten()` on every limit of
the one in force. `skill.md` §14's drawdown protocol — *"−X% → halve size"* —
with the factor configured rather than chosen here.

Losing the tighten-only guarantee would not need a relax method. Two cheaper
routes exist, and both are closed structurally by
`tests/architecture/test_no_limit_is_loosened.py`:

1. **Constructing a fresh `LimitBook`.** Every limit in it is individually
   valid, the book is looser than the one it replaced, and nothing raises. An
   AST walk asserts **no callable in `qrp/risk` constructs a `LimitBook` at
   all**.
2. **`dataclasses.replace` with a freshly built limit.** Same outcome, one
   keyword away. An AST walk asserts **every keyword value in a `replace()` call
   in `qrp/risk` is syntactically a `.tighten(...)` call**.

Both rules are run against synthesised offenders, so neither is a probe that has
only ever seen clean code, and a third check refuses to let the second rule pass
vacuously if the last `replace()` call in the package is ever deleted.

A limit already at zero is refused rather than silently left alone: a zero bound
forbids every position, which is `HALT_NEW` expressed as a limit.

## `FLATTEN` is a state, not an action

!!! danger "Reaching `FLATTEN` does not flatten anything"
    The state records that positions **should** be flattened. Flattening
    requires order submission, which is **roadmap.md P9** and does not exist —
    there is no `ExecutionPort` implementation, no order, and nothing here
    stubs one.

    The state is reachable, its transitions are tested, and **its effect is
    unimplemented**. An operator reading `FLATTEN` today must flatten manually.

## Configuration

`config/risk/baseline.yaml`, under `risk_profile.kill_switch`. **No field has a
default**; deleting a key fails at construction rather than falling back.

**Every value is a placeholder awaiting the Founder**, on the same footing as the
P7.1a limits. `governance.md` §9 makes the risk veto non-delegable, and the
soft/hard classification decides whether a breach degrades the system or halts
it — a policy decision, not a mechanism. `degross_factor: 0.5` is the one value
with a stated source, and only as an *example*: `skill.md` §14's drawdown
protocol writes *"−X% → halve size"*, so halving is the document's illustration
rather than a threshold it sets.

## The no-order-bypasses-Risk gate

`CLAUDE.md` and `governance.md` §9.3 both named P7.1 as this gate's activation.
**It could not honestly activate here.** The determination, its evidence and the
corrected milestone are in
[the dormant guards page](dormant_guards.md#the-activation-point-was-corrected-at-p71b).

## What is next

**P8** — the Rust event engine, which `roadmap.md` calls the pivot of the
critical path, and the milestone at which the no-order gate first has something
to inspect.
