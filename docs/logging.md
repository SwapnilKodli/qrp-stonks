# Logging

Structured JSON, one object per line, every record carrying the lineage needed to
trace it back to the run that produced it. No `print` anywhere in library code
(`CONTRIBUTING.md` §7.1).

## Port and adapter

| Where | What |
|---|---|
| `qrp/core/logging.py` | `LoggerPort` Protocol and the frozen `LogRecord`. Stdlib only. |
| `qrp/config/logging_impl.py` | The OpenTelemetry-aware adapter, its sink, and bootstrap. |

The split is not bureaucratic. `qrp.core` imports nothing external and performs no
I/O (`ARCHITECTURE.md` §3.2 rule 1), and a log sink is I/O by definition. An AST
purity scan enforces it.

## Mandatory fields

Every record carries **all three**, and they are required at the type level:

| Field | Answers |
|---|---|
| `run_id` | Which run emitted this? |
| `config_hash` | Under exactly which configuration? |
| `correlation_id` | Which causal chain does it belong to? |

Plus `timestamp` (UTC), `level`, `service`, and `event`. A record missing any of
the three raises at construction — a caller cannot forget one, and a line without
them is an orphan that cannot be joined to a lineage record.

`event` is a **stable name**, not a prose sentence: `order.submitted`, not
`"Submitted the order"`. A stable name is what makes a log queryable rather than
grep-able.

```python
from qrp.config import bootstrap_logging, correlation_scope
from qrp.core.logging import LogLevel

logger = bootstrap_logging(settings.logging, run_id, config_hash, redactor)

with correlation_scope(request_id):
    logger.log(LogLevel.INFO, "order.submitted", {"instrument": "AAPL"})
```

Nothing is configured at import time. `bootstrap_logging` is an explicit call, so
importing a module never mutates global logging state or opens a sink.

## Correlation propagation

Correlation IDs live in a `contextvars.ContextVar`, not a thread-local. That is
the only mechanism that survives an `await`: a task started inside a correlation
scope keeps it, and a sibling task started under a different one does not inherit
it by accident. A thread-local would be shared by every task on the event loop, so
concurrent operations would overwrite each other's ID.

The scope restores its previous value on exit **including when the block raises**,
so a failed operation cannot leak its correlation ID into whatever runs next.
Outside any scope the field reads `uncorrelated` — the mandatory field is never
empty.

## OpenTelemetry

When a span is active, its `trace_id` and `span_id` are attached, so a log line
joins to the trace that produced it. **No exporter is wired and no network egress
happens** — records go to a stream. Exporters are `ROADMAP.md` P13.1; this module
is the seam they plug into.

## The redaction guarantee

The redactor sits between the logger and the sink. A logger that writes first and
filters afterwards has already leaked.

It removes:

1. **Resolved secret values**, registered at the moment they are resolved, matched
   as substrings anywhere in a rendered string.
2. **Reference strings** — `vault://...` discloses where a secret lives.
3. **Sensitive keys** — `password`, `token`, `secret`, `api_key`, `credential`,
   `private_key`, `authorization`, `session`, and similar. The key name alone is
   enough; the value is never inspected.

It is **fail-closed**: a value the filter cannot positively determine to be
non-sensitive is replaced with `***REDACTED***<TypeName>`. The type is disclosed so
the line stays debuggable; the content is not. That catches the two most common
accidental carriers — an object whose `__str__` embeds a credential, and an
exception quoting the DSN it failed to connect to.

The trade is deliberate. An over-redacted line costs an engineer a few minutes; a
leaked broker credential costs capital, and **deleting it from a log store does not
un-leak it** — rotate first, then scrub (`CONTRIBUTING.md` §20).

Very short values are not registered: masking a one-character secret would replace
that character throughout every line, destroying readability while protecting
nothing.

The three lineage fields are scrubbed as text but never dropped — a redacted
record is still joinable.

### The canary test

`tests/config/test_secrets_redaction.py` routes a known credential through every
plausible carrier at once — a plain field, a sensitive key, a nested payload, an
exception string, an opaque object, and a reference — then asserts on the raw bytes
the sink received.

**If that test ever fails, a real credential is one deploy away from a log store.**

## Log levels

`live` runs at `INFO`, never `DEBUG`. Debug logging in the live plane raises the
odds of a payload reaching a sink that the redactor has to catch, and the redactor
is a defence, not a licence.
