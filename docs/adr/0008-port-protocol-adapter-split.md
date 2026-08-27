# ADR-0008: Ports declared in `core`, implementations in adapter packages

- **Status:** Accepted — ratified 2026-08-12 by Founder (S. Kodli)
- **Tier:** 3 (`governance.md` §4.2)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — this record adopts a convention binding *future* ports rather than changing existing code, so there is nothing to count until a port is placed against it. Closing it means costing the relocation of one existing port as a representative sample.
- **Date:** 2026-08-02
- **Raised at:** `roadmap.md` P1 M1.2
- **Decision requested:** *Ratify that when `roadmap.md` names a file under `qrp/core/`, that file holds the Protocol and value types only, with any implementation living in an adapter package — and adopt this as the general pattern for every future port.*

## Ratification — 2026-08-12

**Accepted as filed** by Founder (S. Kodli) at the M-GOV.1 sitting. Ports are declared in
`qrp/core`; implementations live in adapters. This is the standing pattern for
every future port, which is what the record asked for.

Recorded as assent to what was filed. Nothing below has been rewritten.

## Context

`roadmap.md` M1.2 lists `qrp/core/di.py` and `qrp/core/logging.py` among the files
to create, alongside "OTel logging/tracing/metrics bootstrap" and a "DI container
+ plugin discovery".

Milestone 1.1 established, and `tests/core/test_ports.py` now enforces by AST
scan, that **`qrp/core` imports nothing internal, imports nothing external, and
performs no I/O**. An OpenTelemetry bootstrap is both an external dependency and
I/O. A wired DI container resolves adapters, and `architecture.md` §3.2 rule 4
forbids the domain from importing an adapter.

Implementing M1.2's file list literally would have broken the invariant M1.1 had
just proved. The files exist at the named paths; their contents were split:

| Artifact | Home |
|---|---|
| `LoggerPort`, `LogRecord`, `LogLevel` | `qrp/core/logging.py` — stdlib only |
| `ContainerPort`, `Registration`, `PluginDeclaration`, DI exceptions | `qrp/core/di.py` — stdlib only |
| OTel-aware logger, sink, correlation context, bootstrap | `qrp/config/logging_impl.py` |
| Concrete container, entry-point discovery | `qrp/config/container.py` |

## Decision

Ratify the split, and adopt it as the standing pattern: **a `roadmap.md` file
listing under `qrp/core/` denotes the port, not the adapter.** Where a milestone
names both, the implementation goes to the package that owns the I/O.

## Consequences

### Positive

- `qrp/core` stays dependency-free and I/O-free, which is what makes it
  independently testable, deterministic, and reusable across backtest, paper and
  live without variation.
- The pattern is already what `architecture.md` §3.2 rule 4 requires; this makes
  it explicit for the cases where `roadmap.md`'s file list is ambiguous.
- It generalises: P2's `HistoricalDataPort` and P9's `BrokerPort` face exactly the
  same question, and now have an answer that does not need re-litigating.

### Negative — accepted

- A reader following `roadmap.md` literally will find less in `qrp/core/di.py`
  than the milestone text implies, and must follow a pointer to `qrp/config/`. The
  module docstrings say where the implementation lives, but the indirection is
  real.
- Two files per port instead of one.

### Neutral

- No behaviour change is requested. This ratifies what M1.2 shipped and fixes the
  interpretation for later milestones.

## References

- `architecture.md` §3.2 rules 1 and 4
- `roadmap.md` P1 M1.2 *Files to Create*
- `tests/core/test_ports.py` — the AST purity scan that enforces it
