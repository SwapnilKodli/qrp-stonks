# Experiment tracking

`ROADMAP.md` P12.4 U1. Self-hosted MLflow, and the lineage every run carries
before it is allowed to exist.

`TECH_STACK.md` §3 already ratifies **self-hosted MLflow with `@champion` /
`@challenger` aliases, registry on our Postgres** as Primary and Production
Approved, so this implements a decision rather than taking one. **No ADR is
authored for it.**

## Versions

```
pinned in docker-compose.yml:   ghcr.io/mlflow/mlflow:v2.22.1
reported by the running server: 2.22.1
client floor in pyproject.toml: mlflow-skinny>=2.22,<3   (resolved 2.22.5)
```

The client is held to the server's line deliberately. A client and server that
drift across a major version disagree about the registry protocol, and the
failure is a silent `4xx` rather than an import error.

!!! note "`mlflow-skinny`, not `mlflow`"
    The server runs in compose from the official image. The only thing this
    environment needs is the **client**; the full package would add Flask,
    SQLAlchemy, Alembic and Gunicorn to the closure to ship a server we do not
    run here.

## What arrived with it

`mlflow-skinny` added **22 packages** to the resolved environment. Most are
ordinary substrate — `cryptography`, `gitpython`, `cloudpickle`, `sqlparse`,
`h11`, `cffi`. Three are worth naming.

| package | why it is here | why it is not a §10.1 decision |
|---|---|---|
| `fastapi`, `uvicorn`, `starlette` | declared by `mlflow-skinny` | FastAPI is already **Production Approved** in `TECH_STACK.md` §8 |
| `databricks-sdk` | a **hard** dependency of `mlflow-skinny` | nothing selected Databricks; §10.1's tree governs *choosing* a capability, and this is the irreducible closure of an already-ratified Primary — the same branch `pyproject.toml` records for scipy |
| `google-auth` | pulled by `databricks-sdk` | as above |

**`databricks-sdk` is reported rather than silently accepted, and then made
unreachable.** `TrackingEndpoint` refuses every scheme but `http` and `https`,
so no value can route a run to Databricks — the affordance is removed rather
than discouraged. `tests/experiment_tracking/test_endpoint.py` proves it.

## What every run carries

`skill.md` §15 states the requirement in one sentence:

> log every backtest with its config, data hash, code commit, **and the count of
> trials** (essential for Deflated Sharpe).

`RunProvenance` is those four fields **with no defaults**, so a run cannot be
recorded without them.

| field | refused when |
|---|---|
| `config_hash` | not a SHA-256 hexdigest |
| `data_hash` | not a SHA-256 hexdigest |
| `code_commit` | not a git object name — a branch or tag *moves* |
| `trial_count` | below 1 |
| `trial_digest` | not a SHA-256 hexdigest |

### Why the trial count arrives with a digest

`ROADMAP.md` P8.3a built a trial ledger precisely so a Deflated Sharpe could
never be computed against a count somebody remembered. Recording a run without
one would put that defect back **through a different door**: the number reaches
the store, the store is later read to reconstruct a result, and the deflation is
applied against a count nothing verified.

So the count travels with the sealed ledger's head digest. The pair is checkable
against the ledger that produced it; a bare integer is not.

### Identity is content-derived

```python
run_identity(name, provenance, parameters) -> sha256
```

Not a clock, not a counter, and **not MLflow's run id**. A tracking store exists
partly to answer *has this already been tried?*, and an identity that changed
between two identical runs cannot answer it. Parameters and metrics are sorted
on construction, so two runs carrying the same pairs in a different order are
the same run.

### Metrics are written twice, on purpose

MLflow stores a metric as a **double**. This platform computes in `Decimal`, and
a Sharpe that round-trips through binary floating point comes back differing in
the last places — so a run recorded and then read would compare unequal for a
reason that has nothing to do with the research.

Each metric is therefore logged as a float, so MLflow's own querying and
plotting work, **and** tagged as an exact decimal string, which is what `read()`
returns. The float is the convenience; the tag is the record.

## The transport, and the guard that does not see it

**Measured, not assumed.** A full round trip — create experiment, create run,
log parameters, log metrics, terminate, read back — was run against the live
server with `urllib.request.urlopen` instrumented:

```
recorded run id      : 5e2dbf2145a94b82a50c809df7fa4e9c
urlopen interceptions: 0
```

The MLflow client uses `requests`. `tests/conftest.py`'s `refuse_network` guard
patches `urllib.request.urlopen`, so **it does not observe the MLflow client at
all.** Its own docstring anticipates exactly this:

> a future dependency bringing its own transport would not be caught here, and
> this fixture would need extending.

That extension is **ADR-0027**, which is **Tier 4 and Proposed** and also amends
`GOVERNANCE.md` §8.4. It is not available without a signature and was not taken.

**The guard is not weakened or exempted.** The exposure is closed from the other
side:

1. `TrackingEndpoint` refuses every non-HTTP scheme.
2. `tests/architecture/test_tracking_endpoints_are_loopback.py` makes a
   non-loopback tracking endpoint **unrepresentable in the suite** — it walks the
   AST of every test module, constructs each literal through the real type, and
   refuses any that both constructs *and* resolves outside loopback.

The gate is deliberately narrow. It says nothing about `requests` in general and
claims nothing about transports other than the one P12.4 introduced.
Overclaiming would be the same defect as a gate reporting green while measuring
something else.

## MLflow prints to your stdout

`MlflowClient.set_terminated` writes two `View run at …` lines straight to
`sys.stdout`, with emoji, and offers no switch to disable them. Two problems:

- `CLAUDE.md` forbids `print` in library code; a library writing to a caller's
  stdout corrupts structured log output.
- On a console using a non-UTF-8 code page — **cp1252 is the Windows default,
  and this platform's primary development host** — the write raises
  `UnicodeEncodeError` and the run never terminates. Measured, not anticipated:
  it failed on the first live call.

`MlflowTrackingClient._terminate` captures that text and re-emits it through the
platform logger at debug level, so the URLs remain available. Only stdout is
redirected; exceptions propagate normally.

## The registry is somewhere else

`ARCHITECTURE.md` §3.1 puts *"MLflow integration, trial registry"* in
`experiment_tracking/` and the **registry client** in `ml/`. This package writes
**no registry alias**, and that is not tidiness: `ARCHITECTURE.md` §18.1 forbids
the Learning plane from writing one at all, and the narrower this package's
rights, the smaller the surface that guarantee rests on.

## Running it

```bash
docker compose up -d mlflow
```

Then export `QRP_MLFLOW_URL=http://localhost:5000`. The live tests skip without
it, the same posture as the Postgres, ClickHouse, MinIO and Redpanda suites.
Each uses its **own experiment**, named with a UUID, so a run left behind by one
cannot be read by another.

### The registry's database

The MLflow registry lives on the ratified Postgres, in **its own database**, not
in the system-of-record schema. MLflow migrates its own ~19 tables with Alembic,
on its own release cadence, and would otherwise be creating and migrating them
beside `schema_version` — the ledger `scripts/migrate.py` owns. **Two runners
over one schema is the condition under which neither can be reasoned about.**

`docker/postgres/initdb/01-mlflow-database.sql` creates it on a fresh volume. An
existing volume needs it once, by hand — there is no `IF NOT EXISTS` form of
`CREATE DATABASE`, and a script that silently did nothing on a populated volume
would be worse than one an operator runs knowingly.
