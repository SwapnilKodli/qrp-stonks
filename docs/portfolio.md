# Portfolio allocation

`qrp/portfolio` turns a covariance estimate into a **relative risk allocation**.
It implements the allocation half of `ROADMAP.md` P6.1 — milestone **M6.1a**.

!!! warning "These weights are not position sizes"
    The allocation sums to one and carries **no claim on capital**: no notional,
    no leverage, no exposure, no quantity. Converting a weight into capital at
    risk needs a Kelly fraction and a volatility target, and **who owns that
    conversion is an open question** recorded in
    [ADR-0024](adr/0024-sizing-ownership-portfolio-vs-risk.md). Nothing in this
    package anticipates either answer.

## What it does

| Module | Responsibility |
|---|---|
| `covariance.py` | Ledoit-Wolf shrinkage and factor-model covariance estimation |
| `hrp.py` | Hierarchical Risk Parity — clustering, quasi-diagonalisation, recursive bisection |
| `black_litterman.py` | Posterior expected returns from equilibrium plus views |
| `weights.py` | `Weights` and `TargetWeights`, and knowability propagation |
| `errors.py` | Package-local errors, all descending from `DomainError` |

## The three structural guarantees

Each is made by **removing an affordance**, not by testing for its absence — the
house pattern recorded in `PROJECT_HANDOFF.md` §7.3. A test proves a property on
the paths someone thought to test; a type that cannot express the mistake proves
it on the paths nobody thought of.

### 1. Mean-variance optimization is unrepresentable

`skill.md` §9 calls MVO an *error-maximizer*: tiny changes in estimated means
produce wildly different, concentrated weights, and **Markowitz's curse** is that
the instability grows exactly as diversification becomes more valuable — the more
correlated the assets, the more ill-conditioned Σ and the more unstable its
inverse. `ARCHITECTURE.md` §4.9 disallows it explicitly.

MVO needs **expected returns and a covariance together** to produce weights. No
function in this package accepts both. `PosteriorExpectedReturns` has no consumer
here that returns `Weights`, so Black-Litterman output cannot become weights
inside the package — which is precisely the anti-pattern `skill.md` §9 names.

`tests/architecture/test_mvo_unrepresentable.py` walks the package's AST and
fails if any callable returning `Weights` or `TargetWeights` ever acquires an
expected-returns parameter, including one wrapped in a container. The roadmap's
weaker "assert MVO is not importable" check is kept alongside it as
belt-and-braces.

### 2. An unshrunk covariance cannot be obtained

`Covariance` refuses direct construction. Its only public paths are
`Covariance.ledoit_wolf(...)` and `Covariance.factor_model(...)`, and
`CovarianceEstimator` has **no member naming a raw sample estimate** — so one
cannot even be labelled.

```python
Covariance(assets=("A", "B"), matrix=raw_sample, ...)
# CovarianceConstructionError: Covariance cannot be constructed directly...
```

**What this does not check**, stated rather than overclaimed: it cannot verify
that the returns are point-in-time correct, survivorship-free, or drawn from the
period the caller believes. It checks that *shrinkage was applied*. That is the
enforceable part — the same limit `GOVERNANCE.md` §8.8 states for a measured
reversal cost.

### 3. Knowability propagates as a maximum

`TargetWeights.available_ts` is the **maximum** over its constituent signals'
`available_ts`, as a constructor invariant. An allocation is actionable only once
the *last* signal feeding it was knowable; the minimum, or any single signal's,
would claim a decision could have been taken before its inputs existed.

This is the M4.1 rule applied to features, extended to signals in M5.1, and one
layer further out here.

## Why HRP, and why the singular matrix matters

HRP (López de Prado, 2016) clusters assets on a correlation distance, orders them
so similar assets sit adjacent, then splits risk down the tree in inverse
proportion to variance. **It inverts nothing.** The only division is by the
diagonal, elementwise — a reciprocal of scalars, not a matrix inverse.

That is why a rank-deficient covariance allocates rather than raising. The suite
demonstrates this rather than asserting it: on a rank-2 matrix over three assets,
`numpy.linalg.inv` raises `LinAlgError` while HRP returns `(0.25, 0.5, 0.25)` —
the two perfectly-correlated names splitting one asset's worth of risk between
them, which is also the economically right answer.

A **zero** variance is a different thing and is refused. An asset that never
moved has an infinite inverse-variance weight; that is degenerate input, not the
rank deficiency HRP is chosen to tolerate, and the error message says so.

## Black-Litterman: τ and Ω are required

`skill.md` §9 records that τ (prior uncertainty) and Ω (view confidence) are
"notoriously very difficult to specify". Both are therefore **required
parameters with no defaults** — a default would let a caller skip the choice
while appearing to have made it, which is the unstated assumption `skill.md` §5
exists to prevent. The posterior carries the τ it used.

Note that a view *agreeing* with the prior leaves the posterior unmoved. That is
the correct Bayesian answer, not a defect, and it is pinned by a test because it
reads like one.

The blend does invert. **That is not the inversion `skill.md` §9 bans** — the ban
is on inverting Σ to produce *weights*, the error-maximizing step. Blending two
distributions is a different operation and its output is explicitly not a weight.

## What this package deliberately does not do

| Absent | Where it belongs |
|---|---|
| Fractional Kelly, hard position caps | **Blocked on [ADR-0024](adr/0024-sizing-ownership-portfolio-vs-risk.md)** — M6.1b |
| Volatility targeting, exposure and correlation limits | Same |
| The risk veto, CVaR budget, kill switch | P7 |
| Order routing | P9 |
| Backtesting, CPCV, DSR/PBO | P8 |
| `SignalPort.resolve()` | Deferred — it returns `SizedIntent`, which is sizing |

`PortfolioConstructorPort` is **not implemented**, and the reason is worth
recording: as declared at M1.1 it takes `Sequence[SizedIntent]`, so its input
type presupposes that sizing already happened. `SizedIntent` has no concrete type
(M5.1 deferred it for the same reason), and what it must contain differs by
ADR-0024 option. Implementing the port would have meant choosing an answer.

## Dependencies

scikit-learn and SciPy, added by
[ADR-0023](adr/0023-portfolio-numerical-dependencies.md). Both are confined to
this package — asserted by `tests/portfolio/test_boundary_coverage.py`, because
`mypy.ini` justifies their untyped surface on exactly that containment.

## Import position

`qrp.portfolio` imports only `qrp.core` and third-party numerics. It cannot
import `qrp.strategies` or `qrp.risk`: import-linter contract 6 makes the three
**mutually independent**, so that risk is applied *around* allocation and never
*by* it.

That is why signals arrive through the structural `KnowableSignal` Protocol
rather than by importing the concrete type — the ports-and-adapters idiom, not a
way around the contract.

## Measured performance

Over a 50-asset, 504-observation universe on a single developer machine. Recorded
as a baseline for P6.1b and P8, **not as a budget**, and never asserted on — a
timing assertion fails on a loaded machine and gets marked flaky rather than
fixed.

| Operation | Mean |
|---|---|
| Black-Litterman blend | 262 µs |
| Ledoit-Wolf estimation | 2,213 µs |
| Full HRP allocation | 2,420 µs |

No CI has ever run, so cross-machine variance is unmeasured.
