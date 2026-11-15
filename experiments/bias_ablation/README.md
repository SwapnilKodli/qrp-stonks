# Bias ablation — how much do backtesting shortcuts inflate a Sharpe ratio?

M-FYP.1. The final-year project's results chapter.

## The question

A naive backtest and a careful one, run on the same data with the same strategy
ideas, report very different numbers. This experiment measures **how much each
common shortcut inflates the Sharpe ratio a pipeline reports**, and whether QRP's
guarded pipeline removes the inflation.

## Data

ECB euro foreign-exchange reference rates, every currency the ECB has ever
quoted, January 1999 to the latest fixing. Read through `qrp.data.market.ecb`,
the adapter ADR-0045 adopts. *Source: European Central Bank (ECB) euro foreign
exchange reference rates.* As the ECB's terms require, the modification is
stated: daily fixings are resampled to the last fixing of each ISO week and
converted to returns of holding each currency against the euro.

Twelve currencies stop being quoted inside the sample. Nine joined the euro (CYP,
EEK, LTL, LVL, MTL, SIT, SKK, HRK, BGN), two were redenominated (ROL, TRL), and
RUB was suspended on 1 March 2022. A universe built from today's quotes cannot
see any of them.

## The search

25 configurations, fixed before any result was seen:

| Family | Configurations |
|---|---|
| Time-series momentum | lookback 1, 2, 4, 8, 13, 26, 52 weeks |
| Short-term reversal | lookback 1, 2, 4, 8, 13 weeks |
| Cross-sectional momentum | lookback 4, 13, 26, 52 weeks × 3 or 5 names per side |
| Moving-average crossover | 4/13, 8/26, 13/52, 4/52 weeks |
| Random forest | 4-week forward return from 1/4/13/52-week trailing returns |

Equal-weight buy-and-hold of every quoted currency is the benchmark. It is
reported, never selected.

## The stages

Cumulative: each stage fixes one shortcut on top of the one before, re-runs all
25 configurations, and records the Sharpe the pipeline would report for its best.

| Stage | Shortcut removed | Replaced by |
|---|---|---|
| Naive | — | same-bar fills, no costs, today's currencies, shuffled k-fold, best of 25 |
| Timing | Same-bar fills | Enter at the fixing **after** the decision's publication |
| Costs | No costs | QRP's converter → Rust event engine → nine-component cost model → `net_of_cost` |
| Universe | Today's currencies only | Every currency quoted at each decision |
| Purged CV | Shuffled k-fold for the ML model | QRP's `PurgedKFold`, 4-week horizon, 1% embargo |
| Selection | Report the in-sample winner | CSCV out-of-sample Sharpe, Deflated Sharpe, PBO, go/no-go gates |

The naive arms live here, outside `qrp/`, because the platform makes them
inexpressible: there is no plain k-fold in `qrp.ml.validation`, and the converter
refuses a prediction knowable before its bar closed.

## Assumptions, stated

- **Costs.** Half-spread 1 bp for G10 and deep crosses (USD, JPY, GBP, CHF, AUD,
  CAD, NZD, SEK, NOK, DKK, HKD, SGD), 5 bp otherwise; 0.2 bp commission; 1 bp
  slippage; square-root impact against an assumed weekly volume of €10 bn (liquid)
  or €0.5 bn (other); capital €1 m.
- **No carry.** The ECB file has no interest rates, so neither the income from
  nor the cost of holding a currency is modelled. Real FX returns include carry;
  these do not.
- **Unchanged positions.** A week whose weight did not change still needs an
  event to carry its return through the event-driven tier. It is booked as a
  one-unit ticket, costing under 1e-8 of capital.
- **Portfolio series.** One event-driven run per currency, because spreads differ
  by currency. The weekly portfolio return is the sum of that week's per-event
  net returns, every one of which came out of `net_of_cost`.
- **A discontinued currency** is valued at its last fixing for the period it
  stops in, so the loss a holder took on suspension is kept rather than dropped.

## Running it

The cost stages need the compiled event engine (a full `uv sync`, which needs a
Rust toolchain and, on Windows, the MSVC build tools).

```bash
uv sync --locked
uv run python -m experiments.bias_ablation.run --out results/bias_ablation
```

`--no-costs` runs only the naive and timing stages, without the engine. The
`Bias ablation` GitHub Actions workflow runs the full experiment on a push that
touches `experiments/` and uploads `results.json` as an artifact.

If Python cannot verify the ECB's certificate (standalone interpreters on Windows
do not read the system store), download
`https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip` and extract its CSV
to `data/ecb/eurofxref-hist.csv`; the run reads the cache first.
