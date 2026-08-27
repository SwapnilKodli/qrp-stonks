# The bitemporal point-in-time historical store

The first concrete adapter behind `HistoricalDataPort`: ArcticDB on MinIO,
versioned, bitemporal, survivorship-free, with corporate actions applied as-of.

Its job is to make look-ahead **structurally impossible** rather than
discouraged. `skill.md` §8 calls the point-in-time trap — *timestamp when YOU
could have received it* — the leading cause of backtests that look brilliant and
lose money. Every downstream milestone (P4 features, P8 backtesting, P12 the
learning loop) reads history through this port, so a leak here voids every
validation result built on it.

## The three invariants

1. **No read without an `asof`.** No default, no overload, no "latest" method, no
   wrapper that supplies one. Asserted *reflectively* over the adapter's public
   surface, so a read method added by a future milestone is covered the moment it
   appears.
2. **`available_ts > asof` is never returned.** Enforced in the adapter, not left
   to callers, and stated as a Hypothesis property over arbitrary `asof`.
3. **Corporate actions are applied as-of and never destructively.** Raw prices are
   immutable; factors are versioned facts applied at read time.

## The two temporal axes

This is the part that is easy to get wrong, and it fails in **both** directions.

| Dimension | Question | Mechanism |
|---|---|---|
| **Valid time** — `event_ts` | When was it true in the world? | Stored column |
| **Knowability** — `available_ts` | When could we first have known it? | Stored column, filtered by `filter_knowable` against `asof` |
| **Transaction time** — `tx_ts` / ArcticDB versions | When did we record it? What did we believe then? | Stored column, plus ArcticDB `as_of` driven by the separate `tx_asof` argument |

**ArcticDB's `as_of` is transaction-time travel, not knowability.** It answers
"which version was latest at that write timestamp". A row can sit inside a version
written long before `asof` while describing something nobody could have known
until after it — a restatement, a backfill, a filing whose dissemination lagged
its period of report. Reading with `as_of` alone returns that row, and the
resulting backtest trades on information nobody had. It passes every test that is
not looking for it.

**And the converse.** Driving ArcticDB's `as_of` from the *decision instant*
silently discards data. ArcticDB stamps a version with the **physical** time of
the write, which cannot be backdated. A backfill loaded today legitimately carries
`available_ts` values years in the past, but its version is stamped today — so a
historical decision instant matches no version and returns nothing at all.

So the axes stay separate:

```python
store.read(instrument, asof, adjusted=False)                  # current beliefs
store.read(instrument, asof, adjusted=False, tx_asof=review)  # beliefs as of `review`
```

`asof` bounds **knowability** and is mandatory. `tx_asof` selects **which version
of our beliefs** and defaults to "now" — safe to default precisely because it
cannot weaken the leakage guard.

`qrp.core` already modelled this split: `EdgeLogPort.replay_asof(asof, tx_asof)`
takes both as distinct parameters.

> **Round-trip note.** ArcticDB stores through pandas, and that round trip returns
> **naive nanosecond** timestamps even when UTC-aware values went in.
> `normalise_temporal_columns` restores awareness at the storage edge. Without it
> Polars refuses to compare a naive column against an aware `asof`, so the guard
> raises rather than filtering — loud, but broken.

## Observations vs announcements

`available_ts >= event_ts` holds for **observations**: a price cannot be observed
before it traded. It is enforced on the price path by `validate_observation`.

It does **not** hold for **announcements**. A split is published weeks before its
ex-date; an index reconstitution is announced before it takes effect. For those,
`available_ts` legitimately *precedes* `event_ts`, and applying the observation
invariant would refuse exactly the data the store exists to hold. Those paths use
`validate_schema`, which checks columns and UTC only.

Knowability is unaffected either way: the guard is `available_ts <= asof`, which
never requires the two timestamps to be ordered relative to each other.

## Library layout

```
<namespace>.prices     one symbol per instrument FIGI
<namespace>.universe   one symbol, "membership", holding the whole append-only log
<namespace>.actions    one symbol per instrument FIGI
```

`namespace` comes from settings, so `dev`, `paper` and `live` can share a bucket
without reading each other's data. Nothing is hardcoded: the endpoint, bucket and
namespace are configuration, and the credentials are a `vault://` reference
resolved at runtime and never written into a URI that could reach a log.

## Survivorship-free universes

Membership is an append-only **assert/retract history**, never a mutable
current-members list. That is what makes a past universe answerable: delisted and
renamed names are still present at the dates they were tradable.

A reconstruction applies both bounds — an event counts only if it was knowable
(`available_ts <= asof`) *and* had taken effect (`event_ts <= asof`). A
reconstitution announced ahead is knowable but not yet effective; a change
effective before publication is the reverse.

A symbol change is modelled as a retract of the old identifier and an assert of
the new.

## Corporate actions

Stored as versioned facts with their own bitemporal triple. A bar is adjusted by
every action that was knowable by `asof` **and** whose ex-date falls after the
bar; actions before the bar are already in the price as it traded.

Factors are exact `Decimal` and compound in `Decimal`, converted to float exactly
once immediately before the vectorised multiply — a factor multiplies through an
entire price history, so compounding in binary would accumulate error across every
bar.

Volume is deliberately **not** scaled: a split multiplies share count, so it does
not scale like a price.

Both adjusted and unadjusted reads are available, and `adjusted` is a **required**
keyword. Defaulting it either way silently decides for the caller, and returning
adjusted prices where unadjusted were meant surfaces months later as an
unexplained performance discrepancy rather than an error.

## Audit

Every write appends an immutable record — symbol, library, version, row count,
event-time span — and every read records the `asof` it was made against, both
carrying `run_id`, `config_hash` and `correlation_id`. Corrections are **new
versions, never overwrites**.

Auditing reads matters as much as writes: `asof` is the most consequential
parameter in the platform, and a recorded read makes it provable after the fact
which decision instant a result was computed against.

## The storage boundary, and why it is load-bearing

`tech_stack.md` §3.7 records that ArcticDB is source-available under a BSL-style
agreement and that **production use requires a paid licence**, at *Confidence:
Medium*, with **Apache Iceberg + Parquet on S3 via DuckDB/Polars** as the approved
alternative. That question is **open** under the reserved ADR-0003 and is not
resolved by this milestone — this is development and evaluation use, and no claim
is made that the licence is satisfied for production.

The seam is therefore built to be swapped:

- ArcticDB is imported in **exactly one package**, asserted by an AST scan over
  the whole source tree;
- **no ArcticDB type appears on the public surface**, asserted over every public
  annotation;
- failures surface as `qrp.core` exceptions, never `ArcticException`.

A caller cannot tell which store is behind the port. That is what keeps the
Iceberg fallback a bounded adapter swap rather than a rewrite.

## Testing

Everything except the MinIO integration runs against ArcticDB's **LMDB** backend
in `tmp_path`: real ArcticDB, real versioning, real as-of semantics, hermetic and
container-free. `test_minio_integration.py` exercises the S3 path and **skips**
when the container is absent — skipped, never retried, because a container test
that flakes is a defect (`contributing.md` §17).

The golden master pins a canonical as-of read and, more importantly, asserts that
**writing new later-dated data does not change an earlier as-of read**. That is
the property that lets a backtest validated months ago be re-run today and produce
the same answer.
