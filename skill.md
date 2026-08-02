# skill.md — The Quantitative Trading & Investment Research Platform Constitution

> **Purpose.** This document teaches Claude Code *how to think* while architecting an institutional-grade quantitative research and trading platform. It is not a strategy. It is a constitution: a body of enduring engineering, statistical, and risk principles that constrain and guide every design decision. Optimize for **evidence and expected value**, never for hype.
>
> **Citation convention.** Cross-document citations are prefixed: `ARCH §N` refers to `ARCHITECTURE.md`. A bare `§N` always refers to this document.

## Core Axioms (read before anything else)
1. **The objective is not to predict prices. It is to identify statistically repeatable market inefficiencies that retain positive expected value (EV) net of all frictions** — brokerage, taxes, spread, slippage, market impact, latency, financing, position sizing, risk, and operator psychology.
2. **Every strategy must state WHY an edge exists** — a structural, behavioral, or risk-premium rationale — *before* any backtest is trusted. A backtest curve is not a rationale.
3. **EV is primary; accuracy is secondary.** A 40%-accurate system with asymmetric payoffs beats a 60%-accurate system with negative EV.
4. **The system must NEVER:** rely on luck; chase historical profits; overfit; use future information; leak test data; optimize solely for CAGR or solely for Sharpe; ignore drawdowns; ignore transaction costs; ignore liquidity; ignore regime change.
5. **Every recommendation must carry:** assumptions, statistical justification, limitations, failure modes, the conditions under which it stops working, and a validation methodology.
6. **The platform learns continuously but never trusts itself.** Every prediction and every decision becomes evidence (§18, §21); every learned improvement must pass the full validation gauntlet (§11) via the non-bypassable Learning Loop (§19) before deployment; the production system never modifies itself directly (SR 11-7 / SR 26-2 change-control precedent); live performance is evidence, never proof; and knowledge — including negative results — is accumulated, never discarded (§22). The platform MUST NEVER automatically overwrite production models, retrain in reaction to a few losses, chase noise, optimize directly on live performance, or discard previous knowledge. Generative models may propose — hypotheses, extractions, literature triage — but may never dispose: no LLM sits in validation, promotion, sizing, or the risk veto, because a non-deterministic component cannot bear decision authority.

---

## 1. Philosophy — How Quantitative Researchers Think

Quantitative research is applied science under adversarial, low signal-to-noise conditions. The market is a non-stationary, partially adversarial system in which discovered edges decay as they are exploited. The mindset is that of a skeptical experimentalist, not a believer.

**Enduring principles (extracted from the institutional canon):**
- **Science over narrative.** Renaissance Technologies' culture is described by its leadership around principles of *science, collaboration, infrastructure, no interference, and time*; its edge was never a single algorithm but a vast ecosystem of thousands of weak signals whose combination, weighting, and risk management is the true secret. Encode this: **many diversified weak signals, rigorously combined, beat one "genius" signal.**
- **Falsification, not confirmation.** A researcher's job is to *kill* their own hypothesis. If it survives honest attempts at destruction, only then does it deserve capital.
- **The null is "no edge."** Markets are approximately efficient. The burden of proof is on the strategy. Adopt a t-statistic hurdle of ≥ 3.0 (not 2.0) for any newly "discovered" factor. Per Harvey, Liu & Zhu (2016), "…and the Cross-Section of Expected Returns," *Review of Financial Studies* 29(1): 5–68: "a newly discovered factor needs to clear a much higher hurdle, with a t-ratio greater than 3.0… we argue that most claimed research findings in financial economics are likely false."
- **Economic priors constrain data mining.** A hypothesis with a plausible economic mechanism (risk premium, behavioral bias, structural/regulatory constraint, liquidity provision) requires less statistical evidence than a pattern found by blind search, because the prior probability of it being real is higher.
- **Everything decays.** Treat every edge as perishable. McLean & Pontiff (2016), "Does Academic Research Destroy Stock Return Predictability?", *Journal of Finance* 71(1): 5–31, studying 97 predictors, found: "Portfolio returns are 26% lower out-of-sample and 58% lower post-publication… We estimate a 32% (58%–26%) lower return from publication-informed trading." Design for retirement from day one.
- **Research as a meta-strategy.** Per López de Prado, treat the *research process itself* as the product: a factory that produces many independent, weakly-correlated discoveries, not a single monolith. Each discovery gets the same skeptical pipeline.

**Anti-patterns:** falling in love with a strategy; reasoning from the equity curve backwards; "the backtest says so"; treating in-sample Sharpe as truth; confusing a bull market for skill; ignoring the number of trials that produced a "winner."

**Decision framework — should this idea proceed?**
```mermaid
flowchart TD
    A[Idea] --> B{Economic/structural rationale?}
    B -- No --> X[Reject or demote to blind-search bucket with harsher stats]
    B -- Yes --> C{Data available point-in-time, survivorship-free?}
    C -- No --> X
    C -- Yes --> D{Survives purged CV + cost model?}
    D -- No --> X
    D -- Yes --> E{Deflated Sharpe > 0 given # trials?}
    E -- No --> X
    E -- Yes --> F[Paper trade, then size small]
```

---

## 2. Market Structure

You cannot model cost and impact without understanding *where and how* trades happen. This section extracts durable principles from Harris (*Trading and Exchanges*) and Johnson (*Algorithmic Trading and DMA*) in original wording.

**Core objects:**
- **Order book & the continuous double auction.** Limit orders supply liquidity and populate the book; market orders demand liquidity and cross the spread. Price-time priority governs most lit venues.
- **Bid/ask spread** compensates the liquidity provider for (a) order-processing cost, (b) inventory risk, and (c) **adverse selection** — the risk of trading against someone better informed. Adverse selection is the deepest of the three and the one quants most often underestimate.
- **Liquidity** is multi-dimensional: tightness (spread), depth (size at each level), resilience (how fast the book refills). A strategy that assumes infinite depth is already broken.
- **Hidden & iceberg (reserve) orders.** Harris's insight: *the art of trading lies in knowing when and how to expose trading interest.* Iceberg orders display only a small tip; hidden size refills as the tip fills. Exposing large interest invites front-running and adverse price movement.
- **VWAP / TWAP** — volume- and time-weighted average price benchmarks and the scheduling algorithms that target them. Both are *self-influenceable* benchmarks (the trade can move its own benchmark), which is why implementation shortfall (arrival price) is often the more honest yardstick.
- **Auction mechanisms.** Opening/closing call auctions aggregate liquidity at single-price crossings; they concentrate volume and are structurally important for large size and for mark-to-market prices.
- **Dark pools & crossing networks.** These screen out informed flow to reduce impact for large uninformed traders (e.g., index funds), analogous to traditional upstairs block markets. **Adverse selection in the dark** is subtle: a dark fill often executes *just before* an adverse price move — i.e., you get filled exactly when you least want to be. Model dark fills as informationally negative.
- **Market making** is the business of quoting two-sided prices and earning the spread while managing inventory and adverse selection. Understanding it is essential even for takers, because the maker's economics determine *your* cost.

**Table — venue/order-type trade-offs**

| Mechanism | Primary benefit | Primary cost/risk | When to use |
|---|---|---|---|
| Lit limit order | Earn spread, price control | Non-execution / adverse selection | Passive, patient flow |
| Lit market order | Certainty of fill | Pay spread + impact | Urgent, small relative to depth |
| Iceberg/reserve | Hide size | Slower fill, still detectable | Medium size on lit book |
| Dark pool | Minimize impact/info leakage | Adverse selection, uncertain fill | Large, uninformed, patient |
| Closing auction | Deep liquidity, benchmark price | Concentrated, less control | End-of-day rebalancing |

**Anti-patterns:** assuming the mid is achievable; ignoring queue position; treating quoted size as available size; assuming dark fills are "free."

---

## 3. Statistical Foundations

The platform is a statistics engine. Treat these as the mathematical substrate.

- **Probability & distributions.** Financial returns are fat-tailed, negatively skewed, and volatility-clustered — *not* Gaussian. Any method assuming normality (naive Sharpe, Gaussian VaR) understates tail risk. Use Student-t, empirical, or EVT tails where tails matter.
- **Bayesian statistics.** The natural framework for updating beliefs under uncertainty and for shrinkage (pulling noisy estimates toward priors). Bayesian methods underpin Black-Litterman and are a principled defense against overfitting in the "factor zoo": Jensen, Kelly & Pedersen argue a hierarchical Bayesian approach shows most factors replicate, in direct tension with the frequentist multiple-testing view.
- **Regression.** OLS is the workhorse but assumes homoskedasticity and independence — both violated in finance. Use Newey-West / HAC standard errors for serial correlation; be wary of spurious regression between non-stationary series.
- **Time series.** ARIMA, VAR for the mean; ARCH/GARCH for time-varying volatility (Engle's Nobel-winning contribution). Volatility is far more forecastable than returns — exploit that asymmetry.
- **Stationarity.** Most ML/statistical methods assume stationarity, but prices are non-stationary (integrated, I(1)). Differencing to returns achieves stationarity but *destroys memory*. **Fractional differentiation** (López de Prado) finds the minimum differencing order d* that achieves stationarity while preserving maximum memory — a continuum between prices (d=0) and returns (d=1).
- **Cointegration.** Two non-stationary series can share a stationary linear combination (a long-run equilibrium). This — not correlation — is the correct basis for pairs/relative-value trading. Correlation is a short-run co-movement of returns; cointegration is a long-run tethering of prices. **Do not use correlation on prices.** Test via Engle-Granger (two-step: cointegrating regression, then ADF on residuals) or Johansen (multivariate, multiple cointegrating vectors). **Caveat:** cointegrating relationships are unstable and frequently transient; most empirically "cointegrated" pairs break down out of sample.
- **PCA / dimensionality reduction.** Decorrelate features, extract latent risk factors, denoise covariance matrices. In low signal-to-noise regimes, dimension reduction (averaging correlated predictors) beats variable selection.
- **Hidden Markov Models.** Model latent regimes (e.g., risk-on/risk-off, high/low volatility). Fit with Baum-Welch; the Renaissance lineage (via Baum, a co-founder collaborator) traces directly to HMMs applied to market states. Useful but fragile: regime labels are only identifiable in hindsight and can whipsaw.
- **Kalman filters.** Recursive Bayesian estimation of a hidden state (e.g., a time-varying hedge ratio or dynamic beta) under noise. Superior to rolling-window OLS because it adapts smoothly and needs no arbitrary window length.
- **Entropy & information theory.** Quantify predictability, dependence beyond linear correlation (mutual information), and the information content of a signal. Shannon's framework connects directly to optimal betting via Kelly.

**Anti-patterns:** assuming IID; assuming normality; running regressions on non-stationary levels; over-differencing and destroying signal; trusting HMM regime labels in real time as if they were known.

---

## 4. Financial Mathematics

- **Expected Value** is the atom. Every position reduces to `EV = Σ p_i · outcome_i − costs`. If EV ≤ 0 after realistic costs, there is no trade, regardless of win rate.
- **Variance & covariance** quantify risk and diversification. The covariance matrix Σ is the central object of portfolio math — and its estimation error is the central problem (see §9).
- **Portfolio mathematics.** Portfolio variance `σ_p² = wᵀΣw`; diversification benefit comes from off-diagonal (covariance) terms. Correlations rise toward 1 in crises — the diversification you counted on disappears exactly when you need it.
- **Risk metrics.** Volatility, VaR, CVaR, drawdown, beta, tracking error (see §10, §13 for definitions and critique).
- **Factor models.** Returns decomposed into systematic factor exposures plus idiosyncratic residual: `r = α + Σβₖfₖ + ε`. CAPM (one factor) → Fama-French 3/5-factor → the "factor zoo." Factor models are the language of risk attribution, hedging, and performance decomposition.
- **The Fundamental Law of Active Management (Grinold & Kahn):** `IR ≈ IC · √Breadth`, where IC is skill (correlation of forecast with realized return) and Breadth is the number of *independent* bets per period. **This is the most important strategic equation in the document:** you can win with modest skill if you have enormous breadth (Renaissance's model), or with high skill and few bets (concentrated value). The √ reflects diminishing returns and the *independence* requirement is the catch — correlated bets inflate nominal breadth without adding real breadth. The transfer coefficient (how well the implemented portfolio reflects the ideal forecast, after constraints and costs) further deflates the realizable IR.

---

## 5. Quantitative Research Workflow

The pipeline is a one-way ratchet toward increasing rigor and decreasing degrees of freedom.

```mermaid
flowchart LR
    A[Idea + Economic Rationale] --> B[Hypothesis + pre-registration]
    B --> C[Feature Engineering]
    C --> D[Data Cleaning / Point-in-Time]
    D --> E[Backtest - vectorized screen]
    E --> F[Purged/Embargoed CV + CPCV]
    F --> G[Walk-Forward - event-driven]
    G --> H[Stress Test + Monte Carlo]
    H --> I[Deflated Sharpe / PBO gate]
    I --> J[Paper Trading]
    J --> K[Live - small size]
    K --> L[Monitoring]
    L --> M[Retirement]
    L -->|degradation| M
```

**Rules for each stage:**
- **Idea → Hypothesis:** Write the economic rationale, the universe, the features, the cost assumptions, and the success metrics *before* running anything. Pre-registration prevents post-hoc rationalization.
- **Feature Engineering:** Use information-driven bars (tick/volume/dollar bars) over fixed-time bars to reduce heteroskedasticity and serial correlation. Apply fractional differentiation for stationarity-with-memory. Label with the **triple-barrier method** (profit-take, stop-loss, time barriers scaled by local volatility) rather than fixed-horizon sign, because it reflects realistic trade outcomes.
- **Data Cleaning:** Point-in-time discipline is non-negotiable — know *when each datum became knowable*. Beware adjusted prices that leak future dividends/splits. Track vendor-availability lags for alternative and fundamental data.
- **Backtest:** Fast vectorized pass to screen; then event-driven for realism (see §11).
- **Walk-Forward & CV:** Purged k-fold with embargo; CPCV for multiple backtest paths.
- **Stress Test:** Historical crises + synthetic Monte Carlo + parameter perturbation.
- **Deflated Sharpe / PBO gate:** Adjust for the number of trials before believing anything.
- **Paper Trading:** Validates data plumbing, latency, and execution assumptions against live markets with no capital at risk.
- **Live (small):** Deploy at minimum size to measure real slippage vs. modeled slippage.
- **Monitoring & Retirement:** Predefine the degradation thresholds that trigger de-sizing and retirement *before* going live.

**Checklist — before any strategy earns capital:**
- [ ] Economic rationale documented and independently plausible
- [ ] Point-in-time, survivorship-free data
- [ ] Costs (spread, commission, slippage, impact, financing) modeled
- [ ] Purged/embargoed validation, no leakage
- [ ] Number of trials counted; Deflated Sharpe > 0
- [ ] PBO < 50%
- [ ] Capacity estimated (how much AUM before impact kills edge)
- [ ] Drawdown and risk-of-ruin acceptable at intended sizing
- [ ] Pre-defined kill switch and retirement criteria

---

## 6. Machine Learning — Where It Helps and Where It Hurts

ML is a tool, not a religion. In finance it operates at signal-to-noise ratios orders of magnitude worse than in vision or NLP.

**Where ML HELPS:**
- **Non-linearities and interactions** among many features (tree ensembles: Random Forest, Gradient Boosting, XGBoost, LightGBM, CatBoost). Gu, Kelly & Xiu (2020), "Empirical Asset Pricing via Machine Learning," *Review of Financial Studies* 33(5): 2223–2273, found ML forecasts can materially beat regression baselines: a neural-network market-timing strategy achieved an out-of-sample Sharpe of 0.77 versus 0.51 for buy-and-hold, and a value-weighted long-short neural-net decile spread earned an annualized OOS Sharpe of 1.35, "in some cases doubling the performance of leading regression-based strategies." Much of the gain is concentrated in hard-to-arbitrage segments (small, illiquid, high-idiosyncratic-vol, speculative stocks).
- **Volatility and covariance forecasting** (more signal than returns).
- **Meta-labeling** (López de Prado): a secondary ML model decides *whether and how much* to act on a primary signal's side. Separating side from size improves precision and position sizing.
- **Regime detection, NLP on news/filings, execution optimization.**

**Where ML HURTS:**
- **Return-level prediction in low-SNR regimes.** With few independent observations and near-zero SNR, flexible models overfit noise. Multiple studies find differences between ridge/LASSO and complex ML are often small; regularized linear models remain remarkably competitive.
- **Non-stationarity / concept drift.** Yesterday's learned relationship expires. Models must be retrained and monitored for drift.
- **Interpretability and debugging.** Black boxes hide look-ahead leakage and spurious features.

**Model menu with honest trade-offs**

| Model | Strength | Weakness / failure mode |
|---|---|---|
| Random Forest | Robust, low-tuning, feature importance | Weak extrapolation; can miss weak linear signal |
| GBM / XGBoost / LightGBM / CatBoost | State-of-art tabular; handles interactions | Overfits noise; sensitive to leakage; needs careful CV |
| LSTM | Sequence memory | Data-hungry, unstable, overfits on short financial series |
| Transformer / Temporal CNN | Long-range dependencies, parallelism | Very data-hungry; often no OOS gain vs simpler models in finance |
| Reinforcement Learning | Sequential decisions, execution/sizing | Sample-inefficient; reward hacking; sim-to-real gap |
| Online learning | Adapts to drift | Can chase noise; stability-plasticity dilemma |

**Mandatory ML disciplines:**
- **Purged, embargoed CV / CPCV** (see §11) — standard k-fold *leaks* because financial labels overlap in time.
- **Sample-weighting** by uniqueness (overlapping triple-barrier labels are not IID; weight by average uniqueness; use sequential bootstrap in bagging).
- **Feature selection & importance:** prefer MDA (mean-decrease-accuracy) and SHAP with purged CV; beware MDI bias toward high-cardinality features. Watch for redundancy (§7).
- **Concept-drift monitoring:** track rolling feature distributions and performance; trigger retraining/retirement on drift.

**Anti-patterns:** tuning hyperparameters on the test set; random-shuffle CV on time series; feeding non-stationary levels; ignoring label overlap; chasing deep nets when a ridge regression captures 95% of the signal.

---

## 7. Technical Indicators — As Measurements, Not Magic

Indicators are noisy *estimators of latent market states*, not spells. Treat each as a feature with a hypothesis about what it measures.

| Indicator family | What it attempts to measure | When it works | When it fails |
|---|---|---|---|
| Moving averages / MACD | Trend / drift persistence | Trending, autocorrelated regimes | Choppy/mean-reverting markets; lag at turns |
| RSI / stochastics | Short-term over-extension | Range-bound mean reversion | Strong trends (stays "overbought" for weeks) |
| Bollinger Bands | Volatility-normalized deviation | Stable-vol mean reversion | Vol regime shifts; breakouts |
| ATR | Realized volatility | Position sizing, stop placement | — (a measurement, not a signal) |
| OBV / volume | Order-flow conviction | Confirming moves | Fragmented/dark-venue volume distorts |

**Critical engineering points:**
- **Information redundancy.** Most indicators are deterministic transforms of price; they are *highly mutually correlated* and carry little independent information. Ten momentum indicators ≈ one momentum factor. Measure the correlation/mutual-information matrix among indicators and collapse redundant ones (PCA) before feeding a model — otherwise you inflate apparent breadth and mislead feature-importance.
- **Regime dependence.** An indicator's edge is conditional on regime; its unconditional edge is often ~0.
- **Indicators are features, not strategies.** Their value is as inputs to an EV-positive, cost-aware system, never as standalone "buy when RSI < 30" rules — which are the archetype of data-snooped retail failure.

---

## 8. Fundamental Analysis & Alternative Data

Systematic fundamentals and macro provide *lower-frequency, higher-capacity* signals that diversify microstructure/technical alphas.

- **Macroeconomics & cycles.** Growth, inflation, and policy regimes drive cross-asset risk premia (Ilmanen, *Expected Returns*): premia are compensation for bearing bad-times risk, and they are *time-varying* and correlated with the business cycle.
- **Rates & inflation.** The discount rate is the gravitational constant of asset pricing; duration, curve shape, and real vs. nominal rates reprice everything.
- **Earnings & valuation.** Post-earnings-announcement drift and value spreads are among the most-studied anomalies; treat with post-publication-decay skepticism (§11).
- **Sentiment & news.** NLP on filings, transcripts, and news; sentiment is strongest exactly where arbitrage is hardest (speculative, high-idiosyncratic-vol names).
- **Alternative data** (card transactions, satellite, web-scrape, shipping): potential edge, but **the point-in-time trap is lethal** — you must timestamp when *you* could have received it (e.g., card data occurs Monday, aggregated Wednesday, delivered Thursday; using it "as of Monday" is severe look-ahead). Also weigh cost, capacity, legal/privacy, and vendor survivorship.

**Decision framework — is an alt-data set worth it?** Point-in-time integrity → incremental IC over free data → capacity vs. cost → legal/ToS → vendor stability. Fail any gate → reject.

---

## 9. Portfolio Construction

The transition from signals to positions is where most theoretical edge is lost to estimation error.

- **Modern Portfolio Theory (Markowitz).** Elegant and foundational, but mean-variance optimization is an *error-maximizer*: tiny changes in estimated means produce wildly different, concentrated weights. **"Markowitz's curse":** the more correlated the assets (the more you need diversification), the more ill-conditioned Σ becomes and the more unstable the inverse. Expected returns are the least estimable and most damaging input.
- **Defenses against estimation error:**
  - **Drop expected-return forecasts** and use risk-only methods (minimum-variance, risk parity) when you cannot forecast means credibly.
  - **Risk Parity** equalizes risk contributions; robust but ignores correlation structure and can require leverage.
  - **Hierarchical Risk Parity (HRP, López de Prado 2016).** Uses hierarchical clustering + recursive bisection instead of inverting Σ; needs no positive-definite matrix, produces more stable, diversified weights, and in the author's Monte Carlo experiments delivers lower out-of-sample variance than Markowitz's own minimum-variance objective. Antonov, Lipton & López de Prado (2024) derive analytical formulas confirming HRP allocation weights are less noisy (more robust) to covariance estimation error than classical Markowitz. **Preferred default** for many-asset, unstable-covariance settings.
  - **Black-Litterman.** Bayesian blend of CAPM-implied equilibrium returns (the prior) with the investor's views, producing stable, well-diversified tilts. Output is *posterior expected returns*, which must still be fed to a constrained optimizer — not final weights. Sensitive to the τ (prior-uncertainty scalar) and Ω (view-confidence) parameters, which are notoriously "very difficult to specify."
  - **Shrinkage (Ledoit-Wolf)** of Σ toward structured targets; **factor-model** covariance for high dimensions.
- **Position Sizing — Kelly Criterion.** Maximizes long-run log-growth: bet proportional to edge/odds. **In practice, never full Kelly.** Full Kelly assumes *known* probabilities; with estimation error it over-bets catastrophically (overestimating edge by ~10% can nearly double the recommended bet). Standard practice is **fractional Kelly (½ or ¼)**: per Thorp, half-Kelly captures roughly 75% of the growth rate while cutting volatility and drawdown by about half — an exceptional trade-off under parameter uncertainty; betting at twice-Kelly drives excess growth to zero, and beyond that growth turns negative despite a positive per-bet edge. Cap any single position (e.g., 15–20% of portfolio) regardless of what Kelly computes.
- **Volatility targeting.** Scale gross exposure inversely to forecasted volatility to stabilize risk; improves Sharpe and tail behavior because volatility is persistent and forecastable. Beware feedback/deleveraging in crises.
- **Correlation management & exposure limits.** Hard caps per name, sector, factor, and net/gross exposure. Monitor correlation regime; assume correlations → 1 in stress.

**Anti-patterns:** naive MVO on sample means; ignoring transaction costs in the optimizer (turnover explodes); full Kelly; treating Black-Litterman output as weights; assuming stable correlations.

---

## 10. Risk Management

Risk management is not a module; it is a veto power that overrides every other module.

- **Maximum Drawdown (MDD):** largest peak-to-trough loss; the number that actually gets funds redeemed and traders fired. Full-Kelly strategies routinely exceed 50% drawdowns.
- **Expected Drawdown & duration:** the typical, not just worst, underwater experience; the Ulcer Index captures depth × duration.
- **VaR** (quantile loss threshold) — widely used but **not coherent**: it violates sub-additivity (a portfolio's VaR can exceed the sum of its parts), penalizing diversification, and says nothing about losses *beyond* the threshold. Rockafellar & Uryasev note it "has a bias toward optimism instead of the conservatism that ought to prevail in risk management."
- **CVaR / Expected Shortfall** (average loss beyond VaR) — **coherent** (sub-additive, per Artzner, Delbaen, Eber & Heath 1999 and Acerbi & Tasche 2002), captures tail severity, and is superior in optimization (Rockafellar-Uryasev 2000 showed it minimizes via convex/linear programming and yields VaR as a by-product). **Prefer CVaR to VaR** for both limits and optimization.
- **Stress testing:** replay historical crises (1987, 1998, 2008, 2020) and construct scenario shocks; do not rely on the estimated covariance in the tail.
- **Monte Carlo:** simulate return paths (block bootstrap to preserve autocorrelation) to build drawdown and risk-of-ruin distributions rather than trusting a single historical path.
- **Tail risk:** returns are fat-tailed; use EVT or empirical tails; hedge convex tail exposures explicitly where they threaten survival.
- **Risk of Ruin:** the probability of hitting an unrecoverable loss. This is the master constraint. **Survival dominates growth** — a blown-up account has zero future EV. Size so that ruin probability is negligible under pessimistic parameter assumptions.

**Risk standards (hard rules):**
- [ ] Pre-trade risk checks (size, exposure, liquidity) block non-compliant orders
- [ ] Real-time position, exposure, and P&L limits with automatic kill switch
- [ ] CVaR-based limits at strategy and book level
- [ ] Correlation/regime monitor; de-gross on regime break
- [ ] Independent risk engine (not the strategy) owns the veto

---

## 11. Backtesting — The Discipline of Not Fooling Yourself

Most backtests are wrong. The default assumption is that a good-looking backtest is overfit until proven otherwise. Bailey & López de Prado: analysts backtest *millions* of configurations, so the best result is inflated by selection.

**The catalog of biases (and defenses):**
- **Look-ahead bias:** using data not yet knowable. *Defense:* event-driven architecture where data arrives as a time-stamped stream, making look-ahead structurally impossible; strict point-in-time stores.
- **Survivorship bias:** testing only surviving securities. *Defense:* survivorship-free universes with delisted names and delisting returns.
- **Data leakage:** test information contaminating training. *Defense:* purging + embargo.
- **Curve fitting / overfitting:** too many parameters/trials. *Defense:* minimize degrees of freedom; count trials; Deflated Sharpe; PBO.
- **Cost/impact omission:** the most common way retail-grade backtests lie. *Defense:* realistic cost + square-root impact model; sensitivity to cost assumptions.

**Validation methodology (institutional standard):**
- **Walk-forward** (expanding/rolling, chronological only — never shuffle).
- **Purged k-fold CV with embargo (López de Prado):** *purge* training observations whose labels overlap the test set in time; *embargo* a buffer after each test set to kill leakage from serial correlation. Standard k-fold fails in finance because labels are not IID and overlap.
- **Combinatorial Purged CV (CPCV):** generate many train/test path combinations to produce a *distribution* of OOS performance and to estimate PBO — reducing reliance on a single fragile OOS path.
- **Out-of-sample & true hold-out** kept untouched until the end.
- **Bootstrapping / block bootstrap** for confidence intervals that respect autocorrelation.

**Reality-check / multiple-testing gates:**
- **White's Reality Check (2000):** bootstrap test that the best of many strategies beats a benchmark, accounting for the full search universe.
- **Hansen's SPA (2005):** refines White by re-centering, less sensitive to inclusion of poor models — less conservative, generally preferred.
- **Deflated Sharpe Ratio (Bailey & López de Prado):** corrects the Sharpe for selection bias under multiple testing, non-normality (skew/kurtosis), and sample length. **Report DSR, not raw Sharpe, for any strategy selected from many trials.**
- **PBO via CSCV:** the probability that the in-sample best is below-median out-of-sample. Reject if PBO is high.

**Backtesting anti-patterns:** optimizing on the full sample; re-using the hold-out; reporting the max Sharpe over a grid without deflation; ignoring turnover and capacity; adjusting prices in a way that leaks corporate actions.

---

## 12. Execution

Execution is where modeled EV meets reality. For many medium-frequency strategies, execution quality determines whether a real edge survives.

- **Latency:** the time from signal to fill. Matters more the higher the frequency; for HFT it is the edge itself. Budget and measure every hop.
- **Slippage:** realized minus decision price. Must be *measured live* against the modeled assumption and fed back.
- **Spread & fees:** the certain, ever-present cost. Maker rebates vs. taker fees change the sign of some strategies.
- **Partial fills:** assume you will not get full size at the top of book; model fill probability and queue position.
- **Market impact — the square-root law.** Impact of a metaorder scales as `I ≈ Y·σ·√(Q/V)` — proportional to volatility times the *square root* of participation (order size / market volume). The empirical exponent varies within a range of ~0.4 to 0.7, with average observations (e.g., Almgren et al. 2005 ≈ 0.6; Kyle & Obizhaeva 2016 ≈ 0.6) close to 0.5, and Sato & Kanazawa's (2024) eight-year Tokyo Stock Exchange study confirms strict δ = 1/2 universality "across thousands of stocks and traders"; the coefficient Y is of order unity. This is one of the most robust regularities in finance, holding across equities, futures, options, and crypto, across decades and venues. **Consequence:** linear cost models drastically *underestimate* the cost of large orders; capacity is bounded by the √-law — total impact grows with the square root of size, so participation and horizon must be planned, not assumed away.
- **Order types & execution algorithms:**
  - **TWAP** — even over time; simple, predictable, ignores volume.
  - **VWAP** — track volume profile; the VWAP schedule is provably optimal for a risk-neutral trader under an Almgren-Chriss-type model with a volume process (Kato 2017).
  - **POV (percentage of volume)** — participate at a fixed fraction of market volume.
  - **Implementation Shortfall (Almgren-Chriss 2000)** — minimize `E[cost] + λ·Var[cost]`, trading off market impact (favor slow) against timing/volatility risk (favor fast). The risk-aversion λ sets the optimal trajectory (the closed-form solution is `X(t) = X₀·sinh(κ(T−t))/sinh(κT)` with `κ = √(λσ²/η)`); risk-neutral → back-loaded/VWAP-like, risk-averse → front-loaded. **Prefer arrival-price/IS benchmarking** because VWAP/TWAP benchmarks can be influenced by the trade itself.

**Anti-patterns:** assuming mid-price fills; linear impact for large size; ignoring queue position; benchmarking only to VWAP; not reconciling live slippage against the model.

---

## 13. Performance Metrics

No single number is trustworthy; report a *panel* and understand each metric's blind spot.

| Metric | Definition | Blind spot |
|---|---|---|
| **Sharpe** | Excess return / total volatility | Assumes normality; penalizes upside vol; inflated by selection & serial correlation |
| **Sortino** | Excess return / downside deviation (2nd-order lower partial moment) | Ignores upside; still needs enough downside observations |
| **Calmar** | Annualized return / \|MDD\| (≈3-yr window) | Driven by a single worst event; window-sensitive |
| **MAR** | Return / MDD over full track | Similar to Calmar, longer window |
| **Omega** | Prob-weighted gains / losses vs threshold (1st-order LPM) | Harder to compute/interpret; threshold-dependent |
| **Profit Factor** | Gross profit / gross loss | Ignores path, drawdown |
| **Win Rate** | % winning trades | Meaningless without payoff ratio (EV is what matters) |
| **Expected Value** | Mean P&L per trade net of costs | The primary metric — but needs distribution/variance context |
| **Recovery Factor** | Net profit / MDD | Ignores duration underwater |
| **Turnover** | Traded volume / capital | High turnover ⇒ costs dominate; capacity limited |
| **Ulcer Index** | RMS of drawdowns (depth×duration; Peter Martin, 1987) | Backward-looking |
| **Deflated Sharpe** | Sharpe adjusted for trials, skew, kurtosis, length | Requires honest trial count |

**Standards:** always report net-of-cost; always report the *distribution* (skew, kurtosis, worst month, longest drawdown), not just the mean; always report the metric alongside the number of trials that produced it. Prefer drawdown-based metrics (Calmar, Ulcer/Martin ratio) for communicating investor pain; prefer Deflated Sharpe for go/no-go decisions.

---

## 14. Trading Psychology & Operational Discipline

Even fully automated systems have human operators whose discretionary interventions are the most common cause of failure. Encode discipline as *immutable operational rules*, not aspirations.

- **The system's rules are law.** Discretionary overrides are forbidden except via the pre-defined kill switch. Every override is logged and reviewed.
- **Loss aversion & the disposition effect** cause operators to cut winners and hold losers — the exact inverse of most edges. Automation exists to remove this.
- **Pre-commitment.** De-sizing and retirement thresholds are set *before* deployment, when the operator is calm, and cannot be relaxed while a strategy is losing.
- **Drawdown protocol.** A written, pre-agreed response to each drawdown band (e.g., −X% → halve size; −Y% → halt and review). No improvisation.
- **Separation of duties.** The person who researches a strategy should not be the sole person who can disable its risk limits.
- **Avoid overfitting-by-narrative:** post-hoc stories explaining why a losing strategy will recover are a psychological trap; only pre-registered criteria decide.

**Immutable operator rules checklist:**
- [ ] No manual override except documented kill switch
- [ ] Position/exposure limits cannot be widened intraday
- [ ] Every intervention logged with timestamp and rationale
- [ ] Retirement criteria fixed pre-deployment
- [ ] Post-mortem required after any limit breach

---

## 15. Software Engineering

Build a research *platform*, not a script. The platform's job is to make correct research easy and incorrect research hard.

- **Design principles:** separation of concerns; deterministic, reproducible pipelines; immutability of raw data; single source of truth for point-in-time data.
- **Testing:** unit tests for every calculation (a wrong Sharpe or leaked label is a silent, expensive bug); property-based tests for statistical functions; golden-master tests for backtests; explicit **leakage tests** that assert no future data reaches a decision.
- **Modularity:** clean interfaces so components (data, features, strategy, execution) are swappable and independently testable.
- **Versioning:** version *everything* — code (git), data (content-addressed snapshots), models, configs, and results. A result you cannot reproduce did not happen.
- **Experiment tracking:** log every backtest with its config, data hash, code commit, **and the count of trials** (essential for Deflated Sharpe). Tools: MLflow / Weights & Biases or equivalent.
- **Configuration management:** declarative configs (YAML), no magic numbers in code; configs are versioned and tied to results.
- **Logging & monitoring:** structured logs of every fill (timestamp, price, qty, slippage, commission) for TCA; system health, data-freshness, and drift dashboards.
- **CI/CD:** automated tests + linting on every commit; staged promotion research → paper → live; no manual deploy to live.

**Anti-patterns:** notebooks as production; hard-coded paths/params; no data versioning; backtests that cannot be reproduced; "it worked on my machine."

---

## 16. System Architecture Principles

Design a **modular research platform**, not a monolithic bot. Each module has one responsibility, a clean interface, and independent testability.

```mermaid
flowchart TB
    subgraph Ingest
      MD[Market Data Adapters] --> DS[(Point-in-Time Data Store)]
      ALT[Alt/Fundamental Data] --> DS
    end
    DS --> FE[Feature Engineering / Feature Store]
    FE --> SE[Strategy Engine - signals]
    SE --> PE[Portfolio Engine - sizing/optimization]
    PE --> RE[Risk Engine - VETO]
    RE --> EX{Router}
    EX --> BT[Backtesting Engine]
    EX --> PT[Paper Trading]
    EX --> LT[Live Trading / OMS]
    OPT[Optimization Engine] --> SE
    ML[ML Engine] --> FE
    ML --> SE
    BT --> MON[Monitoring]
    PT --> MON
    LT --> MON
    MON --> REP[Reporting / Visualization]
    RE --> MON
```

**Module contracts:**
- **Market Data:** normalized, timestamped, gap-audited; the *same code path* feeds backtest and live (single simulation/execution abstraction) so there is no research-vs-live skew.
- **Data Storage:** point-in-time, immutable, survivorship-free; columnar (Parquet/Arrow) + time-series DB; content-addressed snapshots.
- **Feature Engineering / Feature Store:** deterministic transforms; features are versioned and reusable; leakage tests enforced at the boundary.
- **Strategy Engine:** consumes features, emits *signals* (alphas) with confidence — never sizes or orders.
- **Portfolio Engine:** turns signals into target positions (HRP/BL/vol-targeting/Kelly-fraction), cost-aware.
- **Risk Engine:** independent veto; pre-trade checks, real-time limits (CVaR, exposure), kill switch.
- **Backtesting Engine:** event-driven, look-ahead-impossible; realistic cost/impact/fill models.
- **Optimization Engine:** hyperparameter/portfolio optimization *inside* purged CV, with trial counting.
- **ML Engine:** training with purged CV, sample weighting, drift monitoring, model registry.
- **Paper & Live Trading:** identical logic, different adapters; live adds OMS/SOR, reconciliation, TCA.
- **Monitoring / Reporting / Visualization:** health, drift, performance vs. expectation, TCA, drawdown alerts.

**Architectural rules:**
- **One execution abstraction** shared by backtest, paper, and live — the single most effective defense against research-to-production skew.
- **The Risk Engine can always say no** and is never in the strategy's code path.
- **Reproducibility by construction:** any live decision can be replayed from versioned data + code + config.

---

## 17. Coding Standards & Philosophy

- **Abstraction:** program to interfaces (a `DataSource`, a `Strategy`, an `ExecutionHandler`) so components are swappable and mockable. The backtester and live trader implement the same interfaces.
- **Dependency injection:** inject data sources, cost models, and clocks; never hard-wire. This makes leakage tests, time-travel tests, and mocking trivial.
- **Testing philosophy:** correctness > speed. Every metric, label, and transform has unit tests; every strategy has a leakage test; CI blocks merges on failure. In quant, a silent bug doesn't crash — it *loses money slowly and invisibly*.
- **Determinism & reproducibility:** seed all randomness; pin dependencies; content-hash data; a backtest run twice must be bit-identical.
- **Scalability & performance:** vectorize (NumPy/Polars) for research throughput; event-driven for fidelity; use compiled/parallel paths (Numba/Rust/C++) only where profiling proves a bottleneck (typically inner backtest loops and live hot paths). **Correctness first, then optimize the measured bottleneck.**
- **Maintainability:** small functions, explicit types, no magic numbers, config-driven, documented assumptions. Prefer boring, obvious code — clever code hides bugs and leakage.
- **Numerical robustness:** guard against ill-conditioned covariance inversion (prefer HRP/shrinkage); check for NaNs/look-ahead at module boundaries; fail loudly.

**Coding anti-patterns:** giant do-everything classes; state shared between backtest and live via globals; silent exception swallowing; premature optimization; untested "obvious" math; notebooks promoted directly to production.

---

## 18. Adaptive Intelligence — How the Platform Improves Without Fooling Itself

The platform is designed to improve indefinitely. It does so the way science improves: not by trusting its latest result, but by subjecting every result to the same falsification machinery already codified in §1 and §11. Adaptive Intelligence is the doctrine that the *research process itself* is a live, continuously-running strategy (§1's "research as a meta-strategy") whose inputs are the platform's own predictions and their realized outcomes.

**Eight principles (each a hard commitment):**

1. **Every prediction becomes future training evidence.** A forecast emitted at time *t* is, once its outcome realizes at *t+h*, a labeled datum. Predictions are logged with full context (§21) precisely so they can re-enter the research corpus.
2. **Every decision becomes research data.** Sizing, vetoes (§10), execution fills (§12), and skips are recorded as first-class observations, not disposable operational exhaust.
3. **The platform never "trusts itself."** Live performance is *evidence*, never *proof*. A profitable month is a sample of size ~1 from a heavy-tailed distribution and updates a posterior; it does not license a change.
4. **Every learned improvement must be statistically validated before deployment** through the full gauntlet of §5 and §11 (purged/embargoed CV, CPCV, walk-forward, Deflated Sharpe/PBO). Learning does not exempt a candidate from the t ≥ 3.0 hurdle (Harvey, Liu & Zhu 2016) or the trial-count accounting (§13).
5. **The production system never modifies itself directly.** Research proposes; an independent governance gate disposes. This mirrors the institutional model-risk precedent: the Federal Reserve/OCC *Supervisory Guidance on Model Risk Management* (SR 11-7, April 4, 2011), now superseded by the interagency *Revised Guidance on Model Risk Management* (SR 26-2, issued jointly by the Federal Reserve, OCC and FDIC on April 17, 2026), which requires independent validation, conceptual-soundness review, ongoing outcomes analysis, and change control by parties organizationally separate from model development.
6. **Live performance is only evidence.** See §19 for the exact evidentiary bar at each gate.
7. **Markets evolve, therefore models must evolve** — everything decays (McLean & Pontiff 2016; §1). A model that never changes is guaranteed to expire; a model that changes without control is guaranteed to overfit. The resolution is *controlled* evolution.
8. **Improvement is monotone in knowledge, not in parameters.** The platform accumulates knowledge (§22); it does not simply overwrite weights. Retraining that discards prior evidence is prohibited (§18 anti-patterns, Axiom 6).

**Assumptions:** outcomes are eventually observable; the meta-process has enough independent, weakly-correlated discoveries (§1, Fundamental Law §4) that aggregate improvement is detectable above noise. **Limitations:** if labels never realize (a strategy that is never allowed to trade cannot learn) the loop starves; if the meta-process itself is run at too high a trial count, it becomes the largest source of overfitting in the entire platform. **Failure modes:** learning-by-narrative (§14) dressed up as "adaptation"; silent self-modification; optimizing on live PnL. **Stops working when:** the market's data-generating process changes faster than the label-realization horizon (the platform cannot learn a regime that is already gone). **Validation methodology:** the meta-process is itself backtested — replay the historical stream, let the loop propose changes under CPCV at each point, and measure whether loop-driven changes improved *out-of-sample* forward performance net of costs versus a frozen baseline.

**Anti-patterns:** "the model retrained itself overnight and is now live"; treating a good live week as confirmation; counting only the trials in the final experiment while ignoring the hundreds the adaptive loop silently ran; adapting to noise because the alternative (doing nothing) "feels passive."

---

## 19. The Learning Loop — A Hard, Non-Bypassable Pipeline

The learning lifecycle is a pipeline with gates. **Bypassing any stage is forbidden.** No human and no automated component may promote a candidate to production except by walking every gate in order and producing the required evidence artifact at each. This is the operational embodiment of §18.5 and extends the promotion ladder of §5 and §15 (research → paper → live).

```mermaid
flowchart TD
    A[Prediction emitted + logged with context §21] --> B[Outcome Observation<br/>await label realization]
    B --> C[Outcome Attribution §21<br/>features / events / regime]
    C --> D[Performance Measurement §13<br/>net-of-cost, calibrated, trial-counted]
    D --> E{Concept Drift Detection §19.1<br/>data / concept / label drift}
    E -->|no drift, in-band| B
    E -->|drift or structural break| F[Research Experiment §5<br/>hypothesis + economic rationale]
    F --> G{Validation Gate §11<br/>CPCV + Walk-Forward<br/>DSR / PBO}
    G -->|fail| K[Retire to Research Memory §22<br/>negative result preserved]
    G -->|pass| H[Paper Trading §5<br/>shadow / champion-challenger]
    H --> I{Governance Gate §19.2<br/>independent review, no self-mod}
    I -->|fail| K
    I -->|pass| J[Production Promotion<br/>staged, canary, rollback armed]
    J --> A
```

**Evidence required at each gate, who may advance, and failure behavior:**

| Stage | Evidence required to advance | Who/what may advance | On failure |
|---|---|---|---|
| Outcome Observation | Realized label with correct point-in-time timestamp (§8: timestamp when the platform *could* have known) | Automated, deterministic | Label withheld until realized; no premature scoring |
| Outcome Attribution | Feature-contribution record (SHAP/MDA §19.3), event overlay, regime label (§3 HMM, hindsight-only) | Automated | Attribution logged as "unresolved"; flagged for human review |
| Performance Measurement | Net-of-cost metrics (§13), calibration score (§19.4), trial count | Automated | — |
| Concept Drift Detection | Drift statistic exceeding pre-registered threshold AND survival of the false-alarm filter (§19.1) | Automated detector; human confirms | No drift → return to monitoring; a single detector firing is not sufficient to touch production |
| Research Experiment | Pre-registered hypothesis + economic rationale (§1, Axiom 2) | Human researcher | Rejected experiments are archived (§22) |
| Validation Gate | Pass CPCV distribution of OOS paths, Deflated Sharpe > 0, PBO below threshold (§11), t ≥ 3.0 | Automated gate | Candidate retired to Research Memory as a negative result (§22); never silently retried |
| Paper Trading | Shadow-mode live tracking error within tolerance; challenger matches or beats champion on pre-agreed metric over pre-agreed horizon | Automated + human sign-off | Return to research or retire |
| Governance Gate | Independent review sign-off; documented change record; rollback plan armed (SR 26-2 / SR 11-7 change-control precedent) | Independent reviewer (NOT the proposing researcher) | Blocked; recorded |
| Production Promotion | Canary at small size (§5), kill-switch wired (§14), monitoring live | Governance owner | Automated rollback to prior champion |

### 19.1 Concept Drift Detection — what it is, and why detectors must not be trigger-happy

Drift is decomposed into three formally distinct phenomena, and the platform monitors all three separately:

- **Data drift** (covariate shift): P(X) changes while P(y|X) is stable.
- **Concept drift** (real drift): P(y|X) changes — the input→outcome relationship itself moves. This is the one that destroys edges.
- **Label drift**: P(y) changes.

Drift is further classified by *temporal profile* — **sudden/abrupt**, **gradual**, **incremental**, and **recurring/seasonal** (Gama, Žliobaitė, Bifet, Pechenizkiy & Bouchachia, "A Survey on Concept Drift Adaptation," *ACM Computing Surveys* 46(4):1–37, 2014). Recurring drift is why regime models (§3) whipsaw: the concept returns, and a detector that discarded the old model must relearn it.

**Detector menu:**

| Method | Monitors | Supervised? | Notes / primary source |
|---|---|---|---|
| ADWIN (adaptive windowing) | Mean of an error/statistic stream; variable window auto-shrinks on change | Yes (needs labels/error) | Rigorous false-positive/false-negative bounds via a confidence δ (Bifet & Gavaldà, "Learning from Time-Changing Data with Adaptive Windowing," *SIAM Int'l Conf. on Data Mining*, 2007) |
| DDM / EDDM | Classifier error rate / spacing between errors | Yes | DDM (Gama et al. 2004); EDDM more reactive to gradual drift but over-alarms early in learning |
| Page-Hinkley / CUSUM | Cumulative deviation of a signal from its running mean | Yes | Sequential-analysis lineage (Page 1954) |
| KSWIN | Kolmogorov-Smirnov two-window test on a sliding window | Distribution-based | Non-parametric |
| PSI (Population Stability Index) | Binned distributional shift vs a reference | Unsupervised | Credit-scoring origin; PSI < 0.1 no drift, 0.1–0.25 moderate, ≥ 0.25 significant |
| KS / Wasserstein distance | Full input distribution shift | Unsupervised | Univariate tests per feature; multivariate via reconstruction error |
| BOCPD (Bayesian online changepoint) | Posterior over run-length since last changepoint | Unsupervised | Exact online inference via message passing (Adams & MacKay, "Bayesian Online Changepoint Detection," arXiv:0710.3742, 2007) |

**The delayed-label problem is the defining constraint in finance.** Supervised detectors (DDM, EDDM, ADWIN in its error-monitoring form) require near-immediate labels; in finance labels take days to weeks (a triple-barrier label, §5, only resolves when a barrier is touched). The literature is explicit that performance-based detectors are inapplicable in their original form under structural label delay (Bayram, Ahmed & Kassler, "From concept drift to model degradation," *Knowledge-Based Systems* 245:108632, 2022). The platform therefore runs **unsupervised** detectors on P(X) as an *early-warning* proxy and reserves supervised confirmation for when labels realize; a student–teacher mimicking approach (STUDD; Cerqueira et al.) is one admissible label-free design.

**Why detectors must not be trigger-happy:** every false alarm that triggers a research experiment or a retrain burns trial budget (inflating the effective trial count of §13 and the overfitting probability of §11) and risks discarding a still-valid model into a transient. ADWIN's value is precisely its *bounded* false-positive rate at confidence δ. A drift signal is a request for an experiment, never a license to modify production (§18.5). **A single detector firing is necessary but not sufficient;** promotion requires the full §19 gauntlet.

### 19.2 Governance Gate — champion/challenger, shadow, canary, rollback

Production models are never modified in place. New candidates run in **shadow mode** (fed live features, predictions logged, not traded) and as **challengers** against the incumbent **champion**; only a challenger that beats the champion on a pre-agreed metric over a pre-agreed horizon is eligible, and promotion is a **canary** (small size, §5) with an **armed rollback**. The champion is archived, never deleted (§22). This is the MLOps operationalization of the SR 11-7 / SR 26-2 requirement that model change be independently reviewed and controlled; the reviewer must be organizationally separate from the proposer.

**Assumptions:** shadow environment is feature-identical to production (one execution abstraction, §16); the challenger's evaluation horizon is long enough to be statistically meaningful (§19.5). **Limitations:** shadow mode cannot capture market impact the challenger *would* have caused (§12) — impact is counterfactual and must be modeled. **Failure modes:** train-serve skew; a challenger that "wins" on an underpowered horizon. **Stops working when:** the champion and challenger are so correlated that no horizon distinguishes them. **Validation:** replay the challenger on held-out history under CPCV before it is even allowed into shadow.

### 19.3 Attribution methods

Attribution answers §21's "which features contributed / failed." Methods and their limits:

- **SHAP** — additive game-theoretic feature attribution. **Limitation, stated plainly:** under correlated features SHAP is unreliable — KernelSHAP's independence assumption samples off-manifold points, and correlated features can be assigned near-equal importance even when the model uses only one (Christoph Molnar, *Interpretable Machine Learning*; and the interventional-vs-conditional distinction, Janzing et al. 2020). In finance, where features are deterministic transforms of the same price (§7: ten momentum indicators ≈ one factor), this is the *common* case, not the exception. SHAP must be paired with a correlation/clustering pre-step.
- **Permutation / MDA importance** — must be computed under **purged, embargoed CV** (§11) or it leaks.
- **Counterfactual / ablation analysis** — retrain-with-feature-removed to measure marginal contribution; expensive but causal.
- **Performance attribution** — Brinson-style allocation/selection decomposition adapted to systematic books, and factor-based return attribution (§4 factor models): decompose realized PnL into factor exposures × factor returns plus a residual (specific) term, so that a drawdown can be diagnosed as *factor* (beta you were paid to hold, §8 Ilmanen) versus *alpha decay* (§19.5).

### 19.4 Probability calibration — why it matters more than accuracy for sizing

Position sizing (Kelly, §9) consumes *probabilities*, not classifications. A model that is 70% accurate but systematically overconfident will over-bet and court ruin (§10). Calibration is therefore a first-class gate metric, not an afterthought.

- **Brier score** (Brier 1950) — mean squared error of probabilistic forecasts; a strictly proper scoring rule. Its **Murphy decomposition** splits it into **reliability** (calibration — do 70%-forecasts happen 70% of the time), **resolution** (sharpness — does the forecast vary informatively), and **uncertainty** (irreducible base-rate variance) (Murphy 1973; generalized by Bröcker, "Reliability, sufficiency, and the decomposition of proper scores," *Q. J. R. Meteorol. Soc.*, 2009).
- **Reliability diagram** — plots empirical frequency against predicted probability; the diagonal is perfect calibration.
- **Expected Calibration Error (ECE)** — binned, size-weighted L1 gap between confidence and accuracy: ECE = Σₘ (|Bₘ|/N)·|acc(Bₘ) − conf(Bₘ)| (Naeini, Cooper & Hauskrecht, "Obtaining Well Calibrated Probabilities Using Bayesian Binning," *AAAI* 29(1):2901–2907, 2015; popularized for deep nets by Guo, Pleiss, Sun & Weinberger, "On Calibration of Modern Neural Networks," *ICML* 2017, PMLR 70:1321–1330). **ECE is NOT a proper scoring rule** — it can be driven near zero by a non-informative model that emits the base rate to everything, so it must always be reported alongside Brier/log-loss and a reliability diagram. The foundational reference for proper scoring rules is Gneiting & Raftery, "Strictly Proper Scoring Rules, Prediction, and Estimation," *JASA* 102(477):359–378, 2007.
- **Platt scaling** — fit a sigmoid mapping raw scores → probabilities (Platt, "Probabilistic Outputs for Support Vector Machines and Comparisons to Regularized Likelihood Methods," in *Advances in Large Margin Classifiers*, MIT Press, 1999, pp. 61–74). Temperature scaling (Guo et al. 2017) is the one-parameter special case.
- **Isotonic regression** — non-parametric monotone fit via pool-adjacent-violators (Zadrozny & Elkan, "Transforming Classifier Scores into Accurate Multiclass Probability Estimates," *KDD* 2002, pp. 694–699, DOI 10.1145/775047.775151).
- **Which to use:** the empirical comparison (Niculescu-Mizil & Caruana, "Predicting Good Probabilities with Supervised Learning," *ICML* 2005, pp. 625–632) found boosted trees and SVMs push mass away from 0/1 (sigmoid distortion), naive Bayes pushes toward 0/1, and neural nets/bagged trees are near-calibrated out of the box; **Platt scaling is preferable when calibration data is scarce, isotonic regression once data is plentiful (isotonic overfits on small samples).** In finance, calibration must itself be fit under purged CV to avoid leakage, and re-checked continuously because calibration drifts.

### 19.5 Alpha decay vs ordinary drawdown — the sample-size problem

The hardest question the loop must answer: *is this drawdown evidence that the edge is gone, or a run of bad luck a healthy strategy should expect?* Answering too early kills good strategies (and burns trials); answering too late bleeds capital.

**Statistical tools:**
- **Chow test** — structural break at a *known* date (Chow 1960).
- **CUSUM** — cumulative-sum monitoring for parameter instability at *unknown* dates.
- **Bai-Perron** — multiple structural breaks at *unknown* dates via dynamic-programming minimization of residual sum of squares, with confidence intervals on break dates (Bai & Perron, "Estimating and Testing Linear Models with Multiple Structural Changes," *Econometrica* 66(1):47–78, 1998; and *J. Applied Econometrics* 18(1):1–22, 2003).
- **SPRT** (Wald 1945) — sequential probability ratio test: accumulate evidence for "edge intact" vs "edge dead" and stop when a likelihood-ratio boundary is crossed.
- **BOCPD** (Adams & MacKay 2007) — Bayesian posterior over the changepoint.

**Quantifying "how long is a drawdown that shouldn't surprise us":** for a strategy with annualized Sharpe *S*, the expected time-to-recovery and expected maximum drawdown scale adversely as *S* falls. Under a Brownian approximation the expected maximum drawdown has closed form when drift is zero and a series representation otherwise (Magdon-Ismail, Atiya, Pratap & Abu-Mostafa, "On the Maximum Drawdown of a Brownian Motion," *J. Applied Probability* 41(1):147–161, 2004); the informal rule is that expected underwater duration is on the order of (1/S²) in units of the return interval, so a strategy with S = 1 (annual) can be expected to spend on the order of a year underwater as a matter of routine, and a drawdown must exceed that scale before it is *evidence* rather than *noise*. Drawdown depth alone is not the trigger; depth-and-duration jointly (Ulcer Index, §13; Challet, "Moment-Free Sharpe Ratio Estimation from Total Drawdown Durations," 2015) are. **Retirement criteria are fixed pre-deployment (§14); the loop is not permitted to move the goalposts during a drawdown.**

**Anti-patterns:** declaring alpha decay after a handful of losing trades; running structural-break tests repeatedly until one is significant (multiple-testing on your own survival); confusing a factor drawdown (§8) with alpha decay; never retiring anything because "it might come back."

---

## 20. Market Intelligence — Many Information Sources, One Question

The platform reasons over many information sources. For each, the governing question is **"Does this information historically improve expected value, net of all frictions (Axiom 1)?"** — never **"Is this information bullish?"** Bullishness is narrative (§14); incremental EV is science (§1). This section extends §8 (fundamental & alternative data) from a two-source treatment to the full multi-source reasoning surface.

**Admission protocol for any new information source (all gates must pass):**

1. **Point-in-time integrity (§8):** timestamp is when the platform *could* have received it, including vendor latency and restatement lag. Fails here → rejected outright, no exceptions.
2. **Incremental IC / EV over the existing feature set:** orthogonalize the candidate signal against current features and measure residual information coefficient and EV uplift; a signal that merely re-expresses momentum (§7) adds nothing.
3. **Capacity vs cost:** does the EV survive the market-impact of trading it at size (§12 square-root law) and the vendor fee?
4. **Decay:** how fast does the signal erode post-commercialization (see below)?
5. **Redundancy:** correlation/clustering against existing signals (the §7 lesson).
6. **Legal / ToS:** licensing, MNPI screening, web-scraping terms.
7. **Vendor stability:** methodology-change risk, survivorship in the vendor's own history.

**Signal source table** (what each measures, known failure modes, typical decay horizon, PIT hazards):

| Source | What it measures | Known failure modes | Typical decay horizon | PIT hazards |
|---|---|---|---|---|
| Price | Realized returns, momentum/reversal | Regime-dependent; crowded | Months–years (slow) | Splits/dividends adjustment |
| Volume | Participation, liquidity | Spoofing; index-rebalance noise | Slow | Consolidated vs venue tape timing |
| Order flow | Signed demand, informed pressure | Reverses via MM delta-hedging | Intraday–days (fast) | Signed-flow data often not public in real time |
| Options | Implied vol spread/skew, O/S ratio | Signal may reflect borrow fees, not information | Days–weeks | IV surface snapshot timing |
| News / sentiment | Attention, tone (§8) | Strongest where arbitrage hardest → hard to harvest | Hours–days | Publication vs ingestion timestamp |
| Earnings | Surprise, guidance | PEAD crowded; restatements | Weeks (drift) | Report vs consensus-vintage timestamp |
| SEC filings | Disclosed facts, relationships (§22) | Boilerplate; parsing error | Weeks–months | Filing-date vs event-date; amendments |
| Macro events | Growth/inflation surprises | Few independent observations | Slow | Release vs revision vintages |
| Central-bank decisions | Policy path, liquidity | Rare; reflexive | Event-driven | Embargo/lockup timing |
| Sector relationships | Co-movement, rotation | Correlations → 1 in crises (§4) | Regime-dependent | Classification revisions |
| Company relationships | Peer/competitor links | Relationship instability (§22, register 9) | Slow but unstable | Graph as-of dating |
| Supply chains | Customer-supplier links | Link churn; disclosure gaps | Weeks (spillover) | Relationship valid-from dating |
| Analyst changes | Revisions, dispersion | Herding; conflicts of interest | Weeks (drift) | Announcement timestamp |
| Insider transactions | Informed buying (§20 evidence) | Sales uninformative; routine trades noise | 6–12 months | Form 4 filing vs trade date |

**Evidence base for the four most-contested sources (both sides, honestly):**

- **Insider transactions:** insider *purchases* predict positive abnormal returns, concentrated in small caps; insider *sales* are largely uninformative (litigation risk drives selling). Lakonishok & Lee ("Are Insider Trades Informative?," *Review of Financial Studies* 14(1):79–111, 2001) find insider-bought small-cap stocks "earned abnormal returns of roughly 7.4% over the following twelve months," while insider sales showed no meaningful predictive content; Cohen, Malloy & Pomorski ("Decoding Inside Information," *Journal of Finance* 67(3):1009–1043, 2012) show only *opportunistic* (not routine) trades predict returns. Refuting/attenuating: the size gradient means large-cap information content is small; dollar profits per insider are modest.
- **Analyst revisions:** Womack ("Do Brokerage Analysts' Recommendations Have Investment Value?," *Journal of Finance* 51(1):137–167, 1996), studying 14 major U.S. brokerage firms, documents post-recommendation drift that is "modest (+2.4%) and short-lived" for added-to-buy ratings but "larger (−9.1%) and extends for six months" for added-to-sell ratings (the asymmetry is robust). Refuting: much of the event-day return is unharvestable after costs, and the effect is stronger in small/illiquid names.
- **Options order flow:** signed option order flow and the put/call ratio predict returns (Pan & Poteshman, "The Information in Option Volume for Future Stock Prices," *Review of Financial Studies* 19(3):871–908, 2006); implied-vol spread/skew predict the cross-section (Cremers & Weinbaum; Xing, Zhang & Zhao). Refuting/deflating: a 2025 study (*Journal of Financial Economics*) argues the abnormal returns largely vanish after adjusting for stock-borrow fees mechanically feeding into option prices; and much option order-imbalance predictability is temporary market-maker delta-hedging pressure that reverses in the subsequent period.
- **SEC filings & economic links:** Cohen & Frazzini ("Economic Links and Predictable Returns," *Journal of Finance* 63(4):1977–2011, 2008) show customer-supplier links generate predictable returns — "a long–short equity strategy based on this effect yields monthly alphas of over 150 basis points" (over 18% per year), attributed to limited investor attention. This is the empirical charter for the supply-chain graph in §22. Deflating: the effect has been widely published and is therefore a prime candidate for post-publication decay (§1, McLean & Pontiff).

**Assumptions:** sources are legally usable and PIT-honest. **Limitations:** most published edges decay post-publication (§1); crowding erodes options and analyst signals fastest — industry practitioners (e.g., Deloitte's alternative-data research) treat alpha decay as datasets commoditize as the default expectation. **Failure modes:** ingesting a source without the incremental-IC test (buying redundant data); mistaking a borrow-fee artifact for information. **Stops working when:** the source becomes commoditized (see decay). **Validation:** every admitted source is re-run through the §11 gauntlet and monitored for decay in the §19 loop.

**Anti-patterns:** "this dataset is clearly bullish"; ingesting data because a vendor's backtest looks good; skipping the orthogonalization step; ignoring borrow-fee/impact adjustments that kill the paper alpha.

---

## 21. Outcome Analysis — Mandatory Post-Prediction Forensics

For **every** prediction the platform emits, it must — once the outcome realizes — answer eight questions. This is not optional telemetry; it is the raw material the §19 loop consumes and the §22 memory accumulates. It extends §13 (metrics) and §15 (experiment tracking) to the *per-prediction* granularity.

**The eight mandatory questions:**
1. **Was direction correct?** (sign of realized vs predicted)
2. **Was timing correct?** (did the move happen in the predicted window, or right idea / wrong time)
3. **Was confidence calibrated?** (feed the (predicted p, realized outcome) pair into the running Brier/reliability tracker, §19.4)
4. **Which features contributed?** (SHAP/MDA under purged CV, §19.3, with the correlation caveat)
5. **Which features failed?** (attribution of the error, not just the win)
6. **Which external events mattered?** (overlay the event calendar — earnings, macro, central-bank, §20)
7. **Was the market in a different regime?** (regime label, §3, hindsight-only and possibly revised)
8. **Should this become new research?** (does the residual error exhibit exploitable structure → hypothesis for §5)

**Concrete artifacts and storage-schema implications (link to §13 and §15):** each prediction persists as an immutable record keyed by a prediction ID and carrying: emit-timestamp and PIT feature snapshot hash; model/champion version and code commit (§15); the predicted probability/return and confidence; realized outcome and realization timestamp; net-of-cost PnL (§13); the calibration contribution; per-feature attribution vector; event overlay; regime label (with a "revised" flag because HMM labels are hindsight-only, §3); and a "promote-to-research" boolean. Critically, the experiment-tracking store must log **the trial count** (§13, §15) so that adaptive-loop experiments are counted against the multiple-testing budget of §11. The schema is append-only and versioned; nothing is overwritten (§22).

**Assumptions:** outcomes realize; feature snapshots are reproducible (§16, §17). **Limitations:** attribution inherits SHAP's correlated-feature unreliability (§19.3); regime labels are revisable. **Failure modes:** logging only wins (survivorship inside your own telemetry); storing model outputs without the PIT feature snapshot (irreproducible). **Stops working when:** storage cost or latency tempts sampling only some predictions — forbidden; analyze all. **Validation:** periodically reconstruct historical predictions from the store and confirm bit-identical replay (§16 reproducibility-by-construction).

**Anti-patterns:** post-mortems only after big losses; attribution without the correlation pre-step; discarding "boring" correct predictions; failing to count adaptive experiments as trials.

---

## 22. Research Memory — A Permanent, Structured Knowledge Base

The platform **accumulates knowledge**; it does not merely retrain models. Research Memory is a structured, queryable, versioned knowledge base — *symbolic and relational*, not a bag of neural-network weights — in which every claim carries provenance and a confidence. Research Memory is a *logical* store; its physical realization may be several (see `ARCH §7`), provided provenance and confidence survive the split. It is the institutional answer to the central failure mode of pure parametric learning: **catastrophic forgetting**, whereby a neural network overwrites prior knowledge when trained on new tasks (McCloskey & Cohen 1989; the modern treatment and the EWC remedy in Kirkpatrick et al., "Overcoming catastrophic forgetting in neural networks," *PNAS* 114(13):3521–3526, 2017). A trading platform that forgets 2008 or 2020 because it retrained on calm data is not adaptive — it is amnesiac.

**What the memory holds:** relationships between companies; sectors; macro events; recurring patterns (including recurring *drift*, §19.1); historical evidence (every experiment, §5); confidence attached to each claim; and the supporting experiments themselves. Company/supply-chain relationships are represented as a **financial knowledge graph** — entities and typed relations (Operates_In, Depends_On, Supplier_Of, Peer_Of) extracted from SEC filings via NER + relation extraction. A concrete example of scale is FinReflectKG (Arun, Dimino, Agarwal, Sarmah & Pasquali, "FinReflectKG: Agentic Construction and Evaluation of Financial Knowledge Graphs," *Proc. 6th ACM ICAIF*, 2025; arXiv:2508.17906), which extracts 17.51 million normalized triplets from S&P 500 companies' 10-K filings spanning 2014–2024, using a schema of 24 entity types and 27 relationship types. The economic charter for using these links to trade is Cohen & Frazzini (2008, §20).

**Why symbolic/structured, not purely parametric:** a knowledge graph is *queryable, auditable, and versioned with provenance* — you can ask "why did the platform believe X supplies Y, and when did it learn that, and how confident is it?" and get a sourced answer. Weights cannot answer that. Structured memory also lets negative results persist without being averaged away by the next gradient step. (Even KG embeddings suffer forgetting under sequential updates — one KG link-prediction study reduced forgetting from 12.6% to 6.9% using EWC — which is a further argument for keeping the *authoritative* store symbolic and treating any learned embedding as a derived, rebuildable view.)

**Knowledge is never discarded.** Negative results (experiments that failed the §11 gate) and retired strategies (§14 retirement, §19.5 alpha-decay retirement) are **preserved with their evidence and the reason for retirement**. This is not sentimentality: a negative result prevents the loop from re-running a doomed experiment (saving trial budget, §11/§13), and a retired strategy is a candidate for revival if its regime recurs (§19.1 recurring drift). Retirement moves a strategy from "production" to "memory," never to "deleted."

**How the memory feeds hypothesis generation (§5):** the idea-generation stage of the §5 workflow queries Research Memory first — for relationships not yet exploited, for recurring patterns whose regime may be returning, and, crucially, for the graveyard of negative results so that no researcher (human or automated) re-proposes a hypothesis already falsified. Every new hypothesis must still carry its own economic rationale (Axiom 2); the memory constrains and informs the prior, it does not replace falsification.

**Assumptions:** relationships extracted from filings are correct and correctly dated (PIT, §20); confidence scores are maintained honestly. **Limitations:** knowledge-graph relationships are *not stable* — supply-chain and peer links churn, and extraction is imperfect (see register entry 9). **Failure modes:** stale graph edges traded as current; over-trusting a high-confidence claim whose underlying regime has ended; letting the graph imply spurious relationships from co-mention. **Stops working when:** relationship churn outpaces the platform's ability to re-date edges. **Validation:** back-test any relationship-derived signal under PIT graph snapshots (the graph as-of the decision date, never the latest graph), and monitor edge-stability over time.

**Anti-patterns:** deleting failed experiments; retraining a model and throwing away the prior model's knowledge (Axiom 6); trading the latest knowledge graph against historical dates (look-ahead via the graph, §11); treating extracted relationships as permanent ground truth.

---

## Cross-Cutting Contested-Findings Register (state uncertainty explicitly)

The document must never manufacture certainty. Flag these live debates wherever relevant:

1. **Factor "replication crisis."** Hou, Xue & Zhang ("Replicating Anomalies," NBER WP 23394) report that of 447 anomalies, "286 (64%) … are insignificant at the conventional 5% level. Imposing the cutoff t-value of three raises the number of insignificance to 380 (85%)," with liquidity factors hit hardest ("95 out of 102 liquidity variables (93%) are insignificant"); Harvey, Liu & Zhu argue "most claimed research findings in financial economics are likely false" and demand t ≥ 3. **Counter-view:** Jensen, Kelly & Pedersen ("Is There a Replication Crisis in Finance?", *Journal of Finance* 2023) find the *majority* of factors replicate, survive joint modeling, and hold up globally under a hierarchical Bayesian lens; AQR concurs the crisis is "overdone." **Stance for the platform:** demand t ≥ 3, economic priors, and OOS+global confirmation; treat single-study anomalies as unproven.
2. **Post-publication decay.** McLean & Pontiff (2016): "Portfolio returns are 26% lower out-of-sample and 58% lower post-publication" across 97 predictors, with returns "higher for portfolios concentrated in stocks with high idiosyncratic risk and low liquidity" — strong evidence edges decay as they are learned and arbitraged. **Design implication:** assume decay; monitor and retire.
3. **ML vs. linear models in low SNR.** Evidence is mixed: Gu, Kelly & Xiu show meaningful OOS gains (NN long-short decile Sharpe ~1.35), concentrated in hard-to-arbitrage segments, but many comparative studies find regularized linear models (ridge/LASSO/elastic net) within noise of complex ML on statistical error. **Stance:** default to parsimonious models; adopt ML only when it beats a regularized linear baseline under purged CV.
4. **Kelly sizing practicality.** Theoretically optimal for log-growth but dangerous under parameter uncertainty; consensus practice is fractional (½–¼) Kelly with hard caps.
5. **Cointegration stability.** Statistically appealing for pairs trading, but relationships are unstable/transient and break in stress; require ongoing re-testing and a break protocol.
6. **Is online/continual learning ever safe in finance?** *Contested.* Continual-learning methods (experience replay; elastic weight consolidation, Kirkpatrick et al., *PNAS* 2017) demonstrably reduce catastrophic forgetting in stationary-task streams. But financial series are low-SNR and non-stationary, and no method claims to *validate* an online update against look-ahead the way CPCV does offline. **Our position:** periodic full retraining under CPCV (§11), gated by §19, is safer than online weight updates for capital-bearing models; online learning is admissible only for auxiliary, non-veto components (e.g., execution micro-timing, §12) with bounded downside. Uncertainty: high.
7. **Do drift detectors add value net of false alarms?** *Contested.* ADWIN offers bounded error rates (Bifet & Gavaldà 2007), yet trigger-happy detectors inflate the effective trial count (§13) and can discard valid models into transients. Under structural label delay (Bayram et al. 2022) supervised detectors are inapplicable and unsupervised P(X) monitoring is only a proxy for the P(y|X) drift that actually matters. **Our position:** detectors are early-warning requests for experiments, never triggers for production change; their value is real but only when their false-alarm cost is explicitly budgeted. Uncertainty: medium-high.
8. **Do alternative-data / options / analyst / insider signals survive costs and decay?** *Contested.* Each has peer-reviewed support (Pan & Poteshman 2006; Womack 1996; Lakonishok & Lee 2001; Cohen & Frazzini 2008) and each has a deflating counter-literature — options predictability may be a borrow-fee artifact or transient MM hedging pressure; published anomalies decay post-publication (McLean & Pontiff 2016, §1); alt-data alpha erodes as datasets commoditize (industry consensus, e.g. Deloitte). **Our position:** admit a source only on incremental IC/EV net of impact (§20), and treat decay as the null. Uncertainty: medium.
9. **Are knowledge-graph relationships stable enough to trade?** *Contested.* Economic-link predictability is documented (Cohen & Frazzini 2008), but supply-chain and peer relationships churn, disclosure is incomplete, and extraction from filings is imperfect. **Our position:** relationships are tradable only under strict point-in-time graph snapshots (§22) with continuous edge-stability monitoring; a relationship is a decaying hypothesis, not a permanent fact. Uncertainty: medium-high.

---

### Final directive to Claude Code
When architecting from this document: prefer evidence to elegance, robustness to optimality, survival to growth, and reproducibility to speed. State every assumption, quantify every cost, count every trial, and design every strategy with its own retirement in mind. If a design choice cannot be justified on economic, statistical, and engineering grounds simultaneously, do not ship it. And: learn continuously but never trust yourself — make every prediction evidence, validate every improvement before it touches capital, let the production system be changed only through the Learning Loop and never by itself, preserve every result including the failures, and remember that a good live week is a sample of size one.

---

## Summary Cross-Reference Table — new sections → existing sections

| New section | Depends on / extends |
|---|---|
| §18 Adaptive Intelligence | Axioms 1–5; §1 (research as meta-strategy, decay); §5 (workflow); §11 (validation); §13 (trials); §14 (discipline) |
| §19 Learning Loop | §5 (promotion ladder); §11 (CPCV, DSR, PBO); §13 (metrics, trial count); §3 (regime/HMM); §8 (PIT); §9 (Kelly ↔ calibration); §10 (risk, ruin); §12 (impact); §14 (retirement, kill switch); §16 (one execution abstraction) |
| §20 Market Intelligence | §8 (fundamental/alt-data framework, PIT); §7 (redundancy); §4 (correlations → 1); §12 (impact/capacity); §11 (validation); §1 (decay) |
| §21 Outcome Analysis | §13 (metrics); §15 (experiment tracking, trials); §3 (regime labels); §16/§17 (reproducibility); §19.3–19.4 (attribution, calibration) |
| §22 Research Memory | §5 (hypothesis generation); §14 (retirement); §19.1 (recurring drift); §19.5 (alpha decay); §20 (economic links, PIT); §11/§13 (trial budget) |
| Amendment A (Axiom 6) | all of §18–§22 |
| Amendment B (Register 6–9) | §1, §11, §12, §13, §19, §20, §22 |
| Amendment C (Final Directive) | §18, §19, §22 |

---

### Appendix — Sourcing and uncertainty notes

- **Regulatory currency:** SR 11-7 (2011) was the canonical model-risk precedent for a decade and a half; it was **superseded on April 17, 2026 by SR 26-2** (Federal Reserve/OCC/FDIC, "Revised Guidance on Model Risk Management," Fed SR letter 26-2). SR 26-2 preserves the three pillars (development, independent validation, governance) but is explicitly risk-based/proportional, drops de-facto-mandatory annual revalidation in favour of risk-tiered cadence, and places generative/agentic AI outside its scope. Both are cited so the constitution remains correct regardless of which an institution's auditors reference.
- **Figures verified via targeted enrichment:** the 7.4% insider-purchase small-cap abnormal return (Lakonishok & Lee 2001), Womack's +2.4%/−9.1% drift asymmetry (1996), Cohen & Frazzini's ">150 bps/month" (2008), and FinReflectKG's 17.51M triplets / 24 entity / 27 relationship schema (arXiv:2508.17906) are quoted from primary or authoritative sources.
- **Honestly flagged weak spots:** the "expected underwater duration ≈ 1/S²" heuristic is a Brownian-approximation rule of thumb, not a theorem for real (fat-tailed, autocorrelated) return streams — the Magdon-Ismail et al. (2004) closed form assumes Brownian motion; in leptokurtic markets drawdown-duration estimators imply *lower* effective Sharpe (Challet 2015), so treat the heuristic as a floor on "unsurprising," not a precise threshold. The "12.6%→6.9% forgetting reduction via EWC" is from a single KG link-prediction study and is illustrative, not a general guarantee. The claim that "ECE is not a proper scoring rule" is well established in the calibration literature but is asserted in secondary/survey sources rather than in Naeini et al. (2015) or Guo et al. (2017) themselves; the proper-scoring-rule primary reference is Gneiting & Raftery (2007).
