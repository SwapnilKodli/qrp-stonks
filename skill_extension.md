# EXTENSION TO skill.md — Adaptive Intelligence, Market Intelligence, and the Learning Loop

## Placement & Insertion Map

All new top-level sections continue the existing numbering (§18–§22) and are inserted **as a contiguous block between the existing `## 17. Coding Standards & Philosophy` and the existing `## Cross-Cutting Contested-Findings Register (state uncertainty explicitly)`**. Rationale: §1–§17 build the static discipline (how to find and validate an edge once); the Adaptive Intelligence block describes how that discipline is exercised repeatedly over time. It therefore belongs after the engineering chapters and immediately before the register, because it introduces the newly contested findings (register entries 6–9) that the amendment then appends.

Two surgical AMENDMENTS (to Core Axioms and to the Contested-Findings Register) and one to the Final Directive are given at the end, each showing only added lines and their exact anchor.

| Insertion | Anchor immediately BEFORE | Anchor immediately AFTER |
|---|---|---|
| §18 Adaptive Intelligence | `## 17. Coding Standards & Philosophy` (end) | §19 |
| §19 The Learning Loop | §18 | §20 |
| §20 Market Intelligence | §19 | §21 |
| §21 Outcome Analysis | §20 | §22 |
| §22 Research Memory | §21 | `## Cross-Cutting Contested-Findings Register` |
| AMENDMENT A (Core Axioms) | within `## Core Axioms`, after axiom 5 | — |
| AMENDMENT B (Register 6–9) | within register, after item 5 | — |
| AMENDMENT C (Final Directive) | within `### Final directive`, appended | — |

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

The platform **accumulates knowledge**; it does not merely retrain models. Research Memory is a structured, queryable, versioned knowledge base — *symbolic and relational*, not a bag of neural-network weights — in which every claim carries provenance and a confidence. It is the institutional answer to the central failure mode of pure parametric learning: **catastrophic forgetting**, whereby a neural network overwrites prior knowledge when trained on new tasks (McCloskey & Cohen 1989; the modern treatment and the EWC remedy in Kirkpatrick et al., "Overcoming catastrophic forgetting in neural networks," *PNAS* 114(13):3521–3526, 2017). A trading platform that forgets 2008 or 2020 because it retrained on calm data is not adaptive — it is amnesiac.

**What the memory holds:** relationships between companies; sectors; macro events; recurring patterns (including recurring *drift*, §19.1); historical evidence (every experiment, §5); confidence attached to each claim; and the supporting experiments themselves. Company/supply-chain relationships are represented as a **financial knowledge graph** — entities and typed relations (Operates_In, Depends_On, Supplier_Of, Peer_Of) extracted from SEC filings via NER + relation extraction. A concrete example of scale is FinReflectKG (Arun, Dimino, Agarwal, Sarmah & Pasquali, "FinReflectKG: Agentic Construction and Evaluation of Financial Knowledge Graphs," *Proc. 6th ACM ICAIF*, 2025; arXiv:2508.17906), which extracts 17.51 million normalized triplets from S&P 500 companies' 10-K filings spanning 2014–2024, using a schema of 24 entity types and 27 relationship types. The economic charter for using these links to trade is Cohen & Frazzini (2008, §20).

**Why symbolic/structured, not purely parametric:** a knowledge graph is *queryable, auditable, and versioned with provenance* — you can ask "why did the platform believe X supplies Y, and when did it learn that, and how confident is it?" and get a sourced answer. Weights cannot answer that. Structured memory also lets negative results persist without being averaged away by the next gradient step. (Even KG embeddings suffer forgetting under sequential updates — one KG link-prediction study reduced forgetting from 12.6% to 6.9% using EWC — which is a further argument for keeping the *authoritative* store symbolic and treating any learned embedding as a derived, rebuildable view.)

**Knowledge is never discarded.** Negative results (experiments that failed the §11 gate) and retired strategies (§14 retirement, §19.5 alpha-decay retirement) are **preserved with their evidence and the reason for retirement**. This is not sentimentality: a negative result prevents the loop from re-running a doomed experiment (saving trial budget, §11/§13), and a retired strategy is a candidate for revival if its regime recurs (§19.1 recurring drift). Retirement moves a strategy from "production" to "memory," never to "deleted."

**How the memory feeds hypothesis generation (§5):** the idea-generation stage of the §5 workflow queries Research Memory first — for relationships not yet exploited, for recurring patterns whose regime may be returning, and, crucially, for the graveyard of negative results so that no researcher (human or automated) re-proposes a hypothesis already falsified. Every new hypothesis must still carry its own economic rationale (Axiom 2); the memory constrains and informs the prior, it does not replace falsification.

**Assumptions:** relationships extracted from filings are correct and correctly dated (PIT, §20); confidence scores are maintained honestly. **Limitations:** knowledge-graph relationships are *not stable* — supply-chain and peer links churn, and extraction is imperfect (see register entry 9). **Failure modes:** stale graph edges traded as current; over-trusting a high-confidence claim whose underlying regime has ended; letting the graph imply spurious relationships from co-mention. **Stops working when:** relationship churn outpaces the platform's ability to re-date edges. **Validation:** back-test any relationship-derived signal under PIT graph snapshots (the graph as-of the decision date, never the latest graph), and monitor edge-stability over time.

**Anti-patterns:** deleting failed experiments; retraining a model and throwing away the prior model's knowledge (Axiom 6); trading the latest knowledge graph against historical dates (look-ahead via the graph, §11); treating extracted relationships as permanent ground truth.

---

## AMENDMENT A — to `## Core Axioms (read before anything else)`

*Attach immediately after existing axiom 5. Adds one axiom; existing axioms 1–5 are unchanged.*

> **6. The platform learns continuously but never trusts itself.** Every prediction and every decision becomes evidence (§18, §21); every learned improvement must pass the full validation gauntlet (§11) via the non-bypassable Learning Loop (§19) before deployment; the production system never modifies itself directly (SR 11-7 / SR 26-2 change-control precedent); live performance is evidence, never proof; and knowledge — including negative results — is accumulated, never discarded (§22). The platform MUST NEVER automatically overwrite production models, retrain in reaction to a few losses, chase noise, optimize directly on live performance, or discard previous knowledge.

---

## AMENDMENT B — to `## Cross-Cutting Contested-Findings Register`

*Attach as new numbered entries after existing item 5. Existing items 1–5 unchanged.*

> **6. Is online/continual learning ever safe in finance?** *Contested.* Continual-learning methods (experience replay; elastic weight consolidation, Kirkpatrick et al., *PNAS* 2017) demonstrably reduce catastrophic forgetting in stationary-task streams. But financial series are low-SNR and non-stationary, and no method claims to *validate* an online update against look-ahead the way CPCV does offline. **Our position:** periodic full retraining under CPCV (§11), gated by §19, is safer than online weight updates for capital-bearing models; online learning is admissible only for auxiliary, non-veto components (e.g., execution micro-timing, §12) with bounded downside. Uncertainty: high.
>
> **7. Do drift detectors add value net of false alarms?** *Contested.* ADWIN offers bounded error rates (Bifet & Gavaldà 2007), yet trigger-happy detectors inflate the effective trial count (§13) and can discard valid models into transients. Under structural label delay (Bayram et al. 2022) supervised detectors are inapplicable and unsupervised P(X) monitoring is only a proxy for the P(y|X) drift that actually matters. **Our position:** detectors are early-warning requests for experiments, never triggers for production change; their value is real but only when their false-alarm cost is explicitly budgeted. Uncertainty: medium-high.
>
> **8. Do alternative-data / options / analyst / insider signals survive costs and decay?** *Contested.* Each has peer-reviewed support (Pan & Poteshman 2006; Womack 1996; Lakonishok & Lee 2001; Cohen & Frazzini 2008) and each has a deflating counter-literature — options predictability may be a borrow-fee artifact or transient MM hedging pressure; published anomalies decay post-publication (McLean & Pontiff 2016, §1); alt-data alpha erodes as datasets commoditize (industry consensus, e.g. Deloitte). **Our position:** admit a source only on incremental IC/EV net of impact (§20), and treat decay as the null. Uncertainty: medium.
>
> **9. Are knowledge-graph relationships stable enough to trade?** *Contested.* Economic-link predictability is documented (Cohen & Frazzini 2008), but supply-chain and peer relationships churn, disclosure is incomplete, and extraction from filings is imperfect. **Our position:** relationships are tradable only under strict point-in-time graph snapshots (§22) with continuous edge-stability monitoring; a relationship is a decaying hypothesis, not a permanent fact. Uncertainty: medium-high.

---

## AMENDMENT C — to `### Final directive to Claude Code`

*Append the following clause to the existing directive; existing clauses unchanged.*

> …and: learn continuously but never trust yourself — make every prediction evidence, validate every improvement before it touches capital, let the production system be changed only through the Learning Loop and never by itself, preserve every result including the failures, and remember that a good live week is a sample of size one.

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

### Author's notes on sourcing and uncertainty (for the maintainer; delete before publishing if desired)

- **Regulatory currency:** SR 11-7 (2011) was the canonical model-risk precedent for a decade and a half; it was **superseded on April 17, 2026 by SR 26-2** (Federal Reserve/OCC/FDIC, "Revised Guidance on Model Risk Management," Fed SR letter 26-2). SR 26-2 preserves the three pillars (development, independent validation, governance) but is explicitly risk-based/proportional, drops de-facto-mandatory annual revalidation in favour of risk-tiered cadence, and places generative/agentic AI outside its scope. Both are cited so the constitution remains correct regardless of which an institution's auditors reference.
- **Figures verified via targeted enrichment:** the 7.4% insider-purchase small-cap abnormal return (Lakonishok & Lee 2001), Womack's +2.4%/−9.1% drift asymmetry (1996), Cohen & Frazzini's ">150 bps/month" (2008), and FinReflectKG's 17.51M triplets / 24 entity / 27 relationship schema (arXiv:2508.17906) are quoted from primary or authoritative sources.
- **Honestly flagged weak spots:** the "expected underwater duration ≈ 1/S²" heuristic is a Brownian-approximation rule of thumb, not a theorem for real (fat-tailed, autocorrelated) return streams — the Magdon-Ismail et al. (2004) closed form assumes Brownian motion; in leptokurtic markets drawdown-duration estimators imply *lower* effective Sharpe (Challet 2015), so treat the heuristic as a floor on "unsurprising," not a precise threshold. The "12.6%→6.9% forgetting reduction via EWC" is from a single KG link-prediction study and is illustrative, not a general guarantee. The claim that "ECE is not a proper scoring rule" is well established in the calibration literature but is asserted in secondary/survey sources rather than in Naeini et al. (2015) or Guo et al. (2017) themselves; the proper-scoring-rule primary reference is Gneiting & Raftery (2007).