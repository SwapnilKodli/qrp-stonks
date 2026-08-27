# Ubiquitous language — the QRP domain glossary

These are the terms the codebase uses, **verbatim and without synonyms**
(`contributing.md` §7.1). They are defined once in `qrp/core` and never redefined
elsewhere. Never write `Trade` for `Fill`, `Candle` for `Bar`, or `Price` for
`Money`: a synonym is how one concept quietly becomes two.

Everything here is **frozen and slotted** — immutable, and closed to attribute
injection. Invariants are enforced in `__post_init__`, so an object that exists is
an object that is valid. There is no half-built state to defend against downstream.

## Kernel guarantees

`qrp/core` is the innermost layer. It:

- imports **nothing internal** — no other `qrp` package (import-linter contract 1);
- imports **nothing external** — Python standard library only, no third-party
  dependency at all;
- performs **no I/O** — no file, network, database or subprocess access;
- reads **no ambient state** — no `datetime.now()`, no randomness, no environment.

Determinism is the point: identical inputs produce identical outputs, so a
backtest and production behave the same way. Time enters only through `Clock`.

---

## Value objects

### `Money`

An exact amount in a single currency.

| Property | Rule |
|---|---|
| Representation | `decimal.Decimal`, never binary floating point |
| Float input | **Rejected at runtime** with `FloatPrecisionError` — including `inf`, `-inf`, `nan`, `0.0`, `-0.0`, and `bool` |
| Accepted input | `Decimal`, `int`, `str` (use `Money.of` for the type-checked union) |
| Arithmetic | `+`/`-` only within one currency; `*` and `/` by exact scalars only |
| Comparison | Ordering only within one currency; equality across currencies is `False`, not an error |
| Rounding | `ROUND_HALF_EVEN`, declared as `money.ROUNDING_MODE` — never the ambient decimal context |
| Precision | `ARITHMETIC_PRECISION = 34` (IEEE 754-2008 Decimal128) |
| Quantisation | Explicit, via `quantize()`; arithmetic never rounds implicitly |

Binary floating point cannot represent most decimal fractions: `0.1 + 0.2 != 0.3`.
Accepting a float and converting it would preserve the caller's error while
appearing to fix it, so it is rejected at the boundary. Rounding is banker's
rounding because always-up rounding biases a long series of settlements in one
direction rather than cancelling.

Governed by `skill.md` §17; `roadmap.md` P1.1 T1.

### `Currency`

An ISO 4217 currency, as a `StrEnum` carrying its minor-unit exponent. Not every
currency has two decimal places — JPY and KRW have none — so the exponent is data,
not a constant.

### `Instrument`

A tradable instrument, identified **primarily by FIGI**. A ticker symbol is
neither unique nor stable over time, and a reused delisted symbol is a classic
source of survivorship bias. `cik` and `lei` are carried where applicable so
filings and counterparty data resolve without a second lookup.

Invariants: FIGI and symbol non-empty; `tick_size` and `lot_size` exact,
finite and strictly positive.

Governed by `architecture.md` §19, §6.4.

### `Event`

The base type for anything observed at a point in time. Carries the **bitemporal
pair**:

| Field | Meaning |
|---|---|
| `event_ts` | When it became true in the world |
| `available_ts` | When the platform could first have known it |

Both are timezone-aware **UTC**; naive and non-UTC values are rejected.
`available_ts >= event_ts` is enforced, so an artifact claiming to have been
knowable before it happened **cannot exist as a value**. That is what "structural
impossibility of look-ahead" means concretely (`architecture.md` §8.3).

A 10-K's period of report and its EDGAR dissemination time are weeks apart; a
macro series is revised long after the period it describes. Filtering on
`event_ts` silently trades on information nobody had.

`Event` is the one sanctioned single-level inheritance outside the exception
hierarchy: `Bar` and `Fill` **are** events on the bus. `contributing.md` §8 forbids
*deep* hierarchies, not the ubiquitous language's own taxonomy.

### `Bar`

An OHLCV bar over one instrument, and an `Event`.

Invariants: `low <= open, close <= high`; `low <= high`; all four prices in one
currency; `volume` exact, finite and non-negative. Zero volume is legitimate — a
quiet bar is still a bar.

### `Fill`

One execution against an order, and an `Event`.

References its order by `client_order_id` rather than by object, because a fill may
arrive after a crash and be reconciled against an order rebuilt from the event log.
`fee` is a separate field and is **never netted into `price`**: a fee folded into a
price is invisible to transaction-cost analysis (`skill.md` §12).

### `Order`

An instruction to trade, and its lifecycle state.

`client_order_id` is **deterministic** — a SHA-256 digest over the documented
`OrderIdentity` tuple (strategy, FIGI, side, quantity, type, limit price,
`decision_ts`, sequence). No `uuid4`, no wall clock, and deliberately not the
built-in `hash`, whose string seed is randomised per process and would mint a new
id on every restart, defeating idempotent retries (`architecture.md` §10.2).

Quantities are normalised before hashing, so `100` and `100.00` share an id: they
are the same quantity, and a retry written with different trailing zeros must
deduplicate rather than open a second position.

Invariants: quantity exact and strictly positive (direction is carried by `side`);
limit price required for `LIMIT` and `STOP_LIMIT`, forbidden for `MARKET`.

### `OrderState`

The lifecycle FSM, transcribed edge for edge from `architecture.md` §10.1 into
`order.LEGAL_TRANSITIONS`:

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> VALIDATED
  VALIDATED --> RISK_APPROVED
  RISK_APPROVED --> SUBMITTED
  SUBMITTED --> ACKED
  SUBMITTED --> REJECTED
  ACKED --> PARTIALLY_FILLED
  ACKED --> FILLED
  ACKED --> CANCELLED
  PARTIALLY_FILLED --> FILLED
  PARTIALLY_FILLED --> CANCELLED
  FILLED --> [*]
  REJECTED --> [*]
  CANCELLED --> [*]
```

Terminal states: `FILLED`, `REJECTED`, `CANCELLED`.

`transition(order, to_state)` is **pure** — it returns a new `Order` and never
mutates its input. Illegal transitions raise `InvalidOrderStateTransitionError`.

**`SUBMITTED` is reachable only from `RISK_APPROVED`.** That is the structural
half of the guarantee that no order bypasses the Risk Engine; the runtime half is
the standing gate in `tests/architecture/test_no_order_bypasses_risk.py`.

### `Clock`

The single monotonic event clock, declared as a Protocol only.

Two contracts the type system cannot express: successive reads never move
backwards, and a component may observe only events with `event_ts <= now()`. There
is deliberately **no** `peek`, `advance_to` or `next_event` method — an API that
can see the future makes look-ahead available to every caller, and no downstream
validation recovers the guarantee once it exists.

Implementations live outside the kernel because a wall clock is I/O: a simulation
clock at `roadmap.md` P8.1 (`qrp.backtesting`), a wall clock at P11.1 (`qrp.live`).

---

## Exceptions

Single-rooted, so a domain violation is always distinguishable from an arbitrary
runtime failure.

```
QRPError
└── DomainError
    ├── InvariantViolationError            structural invariant broken
    ├── FloatPrecisionError                binary float where exactness is required
    ├── CurrencyMismatchError              two currencies combined without a rate
    ├── InvalidOrderStateTransitionError   FSM edge that does not exist
    ├── MonotonicityViolationError         event time moved backwards
    └── LeakageError                       information used before it was knowable
```

Every message names the invariant that was violated, not merely that something was
invalid.

---

## Ports

Declared in `qrp/core/ports/` as `typing.Protocol` with **zero implementation**.
Adapters implement them from the outside; the domain depends on the port and never
on the adapter (`architecture.md` §3.2 rule 4).

Two laws hold across the whole port surface and are verified by test:

1. **Every as-of read takes a mandatory `asof` with no default**, and no overload
   omits it. `asof ≡ decision_ts` — the same instant under two names. A defaulted
   `asof` is a "latest" read wearing a disguise (`architecture.md` §6.3).
2. **No "latest" method exists anywhere**, most pointedly on
   `KnowledgeGraphPort`, which exposes only `neighbors_asof` and `paths_asof`
   (`architecture.md` §20).

| Group | Ports | Implemented at |
|---|---|---|
| `ports.data` | `MarketDataPort`, `HistoricalDataPort`, `RealTimeDataPort`, `DataCleaningPort`, `DataValidationPort` | P2.1–P2.3 |
| `ports.research` | `FeaturePort`, `StrategyPort`, `SignalPort`, `PortfolioConstructorPort`, `ModelPort` | P4.1, P5.1, P6.1, P12.4 |
| `ports.trading` | `RiskPort`, `ExecutionPort`, `BrokerPort` | P7.1, P8.1, P9.2 |
| `ports.intelligence` | `IntelligencePort`, `EventExtractionPort`, `EntityResolverPort`, `KnowledgeGraphPort`, `EdgeLogPort` | P3.1–P3.3 |
| `ports.learning` | `OutcomeEvaluationPort`, `AttributionPort`, `CalibrationPort`, `DriftDetectorPort`, `ResearchSchedulerPort`, `ResearchMemoryPort`, `EvidenceStorePort` | P12.2–P12.6 |

### `ExecutionPort` — the one execution abstraction

The single most load-bearing interface in the platform. It is used
**byte-identically** by backtest, paper and live; only the adapter behind it
differs (`skill.md` §16; `architecture.md` §5.2, §5.3). There is no `submit_live`,
no `submit_backtest`, and no environment flag that changes its behaviour — a
path-specific fork is precisely the research-to-production skew the single
abstraction exists to prevent.

### `RiskPort` — the veto

`evaluate` returns a `RiskDecision`, never `None`. There is no "no opinion"
outcome, because an ambiguous result would be read as approval by a careless
caller. A veto must carry at least one reason: an unexplained veto cannot be
reviewed, appealed, or audited.

### The learning plane proposes, never disposes

Nothing in the port surface lets research-side code promote a model, move a
registry alias, or deploy — verified by test. `DriftSignal.is_early_warning` is
constrained to `True`: a `False` would be a detector claiming authority to force a
production change, and under delayed labels no method can confirm a change in
P(Y|X) from inputs alone (`architecture.md` §21.2). Promotion is legal only through
the Governance Gate (`architecture.md` §18.2; `skill.md` Core Axiom 6).

---

## Placeholder payload types

`qrp/core/ports/_payloads.py` declares empty Protocols for payloads whose concrete
shape a later milestone owns — `Frame`, `Subgraph`, `CalibrationReport` and so on.
Each docstring names the milestone that will give it structure.

They constrain nothing today. What they do is let every port signature say *what
kind of thing* flows through it without either writing `Any` (which erases the
contract) or building P2–P12 inside P1.1 (which YAGNI forbids). Real domain
concepts — `Money`, `Instrument`, `Order`, `Fill`, `Bar`, `Event` — are used
directly wherever they apply.
