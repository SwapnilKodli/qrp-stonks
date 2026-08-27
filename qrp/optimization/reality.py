"""White's Reality Check and Hansen's SPA, over the whole search universe.

`skill.md` §11 names both and states the preference:

* **White's Reality Check (2000)** — a bootstrap test that the best of many
  strategies beats a benchmark, *accounting for the full search universe*.
* **Hansen's SPA (2005)** — refines White by **re-centring**, is less sensitive
  to the inclusion of poor models, and is **generally preferred**.

**SPA is the preferred test here.** The reason, so a reader choosing between them
does not have to find the paper: the Reality Check centres every configuration's
bootstrap distribution at its own sample mean, so a configuration that lost money
consistently still contributes a large positive deviation to the bootstrapped
maximum. Its null distribution is therefore inflated by models nobody would ever
have selected, the p-value is too large, and the test fails to reject edges that
are real. SPA sets the centring to zero for configurations that are far enough
below the benchmark that they cannot plausibly be the best, so irrelevant models
stop shifting the null. **Adding a hopeless configuration to a study moves the
Reality Check's p-value and leaves SPA's approximately unchanged**, which is the
whole difference and is what
``tests/optimization/test_reality.py`` measures.

A deliberate deviation from White (2000), stated
-------------------------------------------------

White's statistic is **not studentised**; Hansen's is. Implementing each exactly
as published would make the two differ in *two* ways at once, and a reader
comparing the outputs could not tell which difference produced the gap. So both
are computed **studentised, on the same bootstrap resamples**, and the only thing
that differs between them is the centring vector. That is a departure from
White's paper and it is recorded here rather than discovered later; the
consequence is that this module's "Reality Check" is Hansen's ``l = 0`` case
rather than White's original ``V̄``.

**This choice was nearly abandoned for the wrong reason.** On first measurement
the two tests returned identical p-values on every fixture, which looked like
evidence that studentising the Reality Check had removed the very effect the
comparison exists to show. It had not. The cause was
:class:`~qrp.ml.validation.BlockBootstrap`, whose affine block placement capped
the number of *distinct* resamples at the series length: 200 requested over 40
observations produced 40 distinct ones, each a rotation of a single layout, and
the null distribution was too coarse to separate the tests. P8.3b corrected the
placement, after which the difference is plain — see
:attr:`RealityCheckResult.distinct_resamples`, reported so the same masking can
never happen silently again.

The bootstrap is the block bootstrap, and only the block bootstrap
-------------------------------------------------------------------

`skill.md` §3 names *assuming IID* an anti-pattern and §11 asks for block
bootstrap specifically. This module **reuses**
:class:`~qrp.ml.validation.BlockBootstrap` from `roadmap.md` M8.2 rather than
writing a second one, which carries M8.2's stated bound forward unchanged: the
resamples are a **deterministic enumeration** of the resample space, not a
uniform random draw from it. For a p-value over a few hundred resamples the
difference is not material; for a claim about the extreme tail of the resample
distribution itself it would be, and this is the wrong tool for that.

The correction is over the **whole** universe
----------------------------------------------

Both tests take a :class:`~qrp.optimization.trials.TrialUniverse` and refuse a
return matrix that does not match it. A multiple-testing correction computed over
a hand-picked subset is not a correction; it is the defect the trial count exists
to prevent, re-entering through a different door. See :func:`aligned_returns`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import BlockBootstrap
from qrp.optimization.returns import NetReturnSeries, sharpe_ratio
from qrp.optimization.trials import TrialUniverse

#: The fewest configurations a reality check is meaningful over. **Two.** With
#: one there is no search to correct for, and the test degenerates into a
#: one-sided bootstrap of a single mean wearing a multiple-testing name.
MIN_CONFIGURATIONS: Final = 2


@dataclass(frozen=True, slots=True)
class Benchmark:
    """What the configurations are being tested *against*.

    Required, and with no zero default. `skill.md` §1 makes *"the null is no
    edge"* the platform's prior, and a caller who wants that null writes a series
    of zeros — which is a claim about the alternative (holding cash, costlessly)
    rather than a value that arrived because nobody chose one. The same reasoning
    P8.2 applied to a zero embargo.

    Attributes:
        name: What the benchmark is. Required and non-blank; it appears in every
            report the test feeds.
        returns: Per-period benchmark returns, aligned with the configurations'.

    Raises:
        InvariantViolationError: If the name is blank or the series is empty.
    """

    name: str
    returns: tuple[Decimal, ...]

    def __post_init__(self) -> None:
        """Refuse an unnamed or empty benchmark.

        Raises:
            InvariantViolationError: If the name is blank or there are no
                returns.
        """
        if not self.name.strip():
            raise InvariantViolationError(
                "a benchmark needs a name. 'The best of many strategies beats a "
                "benchmark' is only a claim if the benchmark is identified: "
                "beating cash and beating a buy-and-hold index are different "
                "results and get reported the same way if nobody wrote down "
                "which one was used."
            )
        if not self.returns:
            raise InvariantViolationError(
                "a benchmark needs at least one period of returns."
            )


@dataclass(frozen=True, slots=True)
class ReturnMatrix:
    """Per-period net returns for **every** configuration a study evaluated.

    Constructed only by :func:`aligned_returns`, which is where the agreement
    with the trial ledger is established.

    Attributes:
        names: The configurations, sorted. Sorted rather than in insertion order
            for the reason P8.1d recorded: an ordering that derives from how a
            mapping was built is stable within a process and unstable across
            them.
        excess: For each configuration, its per-period performance **relative to
            the benchmark**. This is White's ``f_k,t``.
        benchmark: What they were measured against.
        observations: The common series length.
    """

    names: tuple[str, ...]
    excess: tuple[tuple[Decimal, ...], ...]
    benchmark: Benchmark
    observations: int


@dataclass(frozen=True, slots=True)
class RealityCheckResult:
    """One test's outcome, with everything needed to reproduce and read it.

    Attributes:
        test: ``"reality-check"`` or ``"superior-predictive-ability"``.
        p_value: The bootstrap p-value.
        statistic: The studentised maximum.
        best: Which configuration produced it.
        resamples: How many bootstrap resamples were requested.
        distinct_resamples: How many of them were **distinct**. The bootstrap
            enumerates rather than draws, so the two can differ — and when they
            do, the p-value's resolution is one over *this* number rather than
            one over the requested count. Reported because P8.3b found them
            diverging by a factor of five, which silently flattened this test
            against SPA.
        recentred: How many configurations SPA re-centred to zero. Always zero
            for the Reality Check, which is the difference between the two.
        universe: Every trial the study ran. **Required**, as for every other
            statistic in this package.
    """

    test: str
    p_value: Decimal
    statistic: Decimal
    best: str
    resamples: int
    distinct_resamples: int
    recentred: int
    universe: TrialUniverse


def aligned_returns(
    series: Mapping[str, NetReturnSeries],
    universe: TrialUniverse,
    benchmark: Benchmark,
) -> ReturnMatrix:
    """Check a return matrix against the trial ledger and build the excess matrix.

    **This is the load-bearing check.** A matrix supplied alongside a universe can
    disagree with it — wrong configurations, a subset, or series that are not the
    ones the trials were scored on. Any of those turns a multiple-testing
    correction into a correction over whatever the caller chose to hand it, which
    is exactly what the trial count exists to prevent.

    So every configuration the ledger recorded must be present, no extras are
    allowed, and **each supplied series is re-scored and its Sharpe required to
    equal the ledger's recorded value**. The arithmetic is exact decimal, so the
    comparison is exact equality rather than a tolerance.

    Args:
        series: One net-of-cost return series per configuration.
        universe: Every trial the study ran.
        benchmark: What to measure the configurations against.

    Returns:
        The excess-return matrix.

    Raises:
        InvariantViolationError: If the universe repeats a configuration name; if
            the supplied configurations are not exactly the recorded ones; if a
            series does not reproduce its recorded Sharpe; if the series differ
            in length; or if the benchmark does not align with them.
    """
    recorded = [trial.configuration for trial in universe.trials]
    if len(set(recorded)) != len(recorded):
        repeated = sorted({name for name in recorded if recorded.count(name) > 1})
        raise InvariantViolationError(
            f"this study evaluated these configurations more than once: "
            f"{repeated}. A return matrix is keyed by configuration name, so two "
            f"different series recorded under one name cannot both be supplied "
            f"and the check below could not say which one it verified. Refusing "
            f"is the honest outcome: re-run the reality check over a study whose "
            f"configuration names are distinct."
        )
    expected = set(recorded)
    supplied = set(series)
    if supplied != expected:
        raise InvariantViolationError(
            f"the return matrix does not describe this study. Recorded as trials "
            f"but not supplied: {sorted(expected - supplied)}. Supplied but never "
            f"recorded: {sorted(supplied - expected)}. A multiple-testing "
            f"correction computed over a subset of the search corrects for a "
            f"search that did not happen -- which is the inflation "
            f"architecture.md 4.15 calls SILENT multiple testing, arriving "
            f"through the matrix instead of through the count."
        )
    if len(expected) < MIN_CONFIGURATIONS:
        raise InvariantViolationError(
            f"a reality check needs at least {MIN_CONFIGURATIONS} configurations; "
            f"this study evaluated {len(expected)}. With one there is no search "
            f"to correct for."
        )
    for trial in universe.trials:
        recomputed = sharpe_ratio(series[trial.configuration]).value
        if recomputed != trial.sharpe:
            raise InvariantViolationError(
                f"the series supplied for {trial.configuration!r} does not "
                f"reproduce the Sharpe the ledger recorded for it: the ledger "
                f"holds {trial.sharpe} and this series scores {recomputed}. The "
                f"matrix and the trial count describe different runs, so any "
                f"correction computed from them would deflate by one search and "
                f"resample another."
            )
    lengths = {series[name].observations for name in expected}
    if len(lengths) != 1:
        raise InvariantViolationError(
            f"the supplied series differ in length: {sorted(lengths)}. The "
            f"bootstrap resamples one shared time axis, so configurations of "
            f"different lengths cannot be ranked against each other."
        )
    observations = lengths.pop()
    if len(benchmark.returns) != observations:
        raise InvariantViolationError(
            f"the benchmark {benchmark.name!r} has {len(benchmark.returns)} "
            f"periods and the configurations have {observations}. Excess returns "
            f"computed from misaligned series subtract one period's benchmark "
            f"from another period's strategy."
        )
    names = tuple(sorted(expected))
    return ReturnMatrix(
        names=names,
        excess=tuple(
            tuple(
                value - reference
                for value, reference in zip(
                    series[name].values, benchmark.returns, strict=True
                )
            )
            for name in names
        ),
        benchmark=benchmark,
        observations=observations,
    )


def _means(matrix: ReturnMatrix) -> tuple[float, ...]:
    """Return each configuration's mean excess return.

    Args:
        matrix: The excess matrix.

    Returns:
        One mean per configuration, in :attr:`ReturnMatrix.names` order.
    """
    size = float(matrix.observations)
    return tuple(float(sum(row, Decimal(0))) / size for row in matrix.excess)


def _resampled_means(
    matrix: ReturnMatrix, bootstrap: BlockBootstrap
) -> tuple[tuple[float, ...], ...]:
    """Return each resample's mean excess return per configuration.

    Args:
        matrix: The excess matrix.
        bootstrap: The block bootstrap. Reused from M8.2, never re-implemented.

    Returns:
        One tuple of per-configuration means per resample.
    """
    size = float(matrix.observations)
    draws = bootstrap.indices(matrix.observations)
    rows = tuple(tuple(float(value) for value in row) for row in matrix.excess)
    return tuple(
        tuple(sum(row[position] for position in draw) / size for row in rows)
        for draw in draws
    )


def _deviations(
    matrix: ReturnMatrix, bootstrap: BlockBootstrap
) -> tuple[tuple[float, ...], tuple[float, ...], tuple[tuple[float, ...], ...]]:
    """Return the sample means, the studentising scales, and the resample means.

    The scale is the bootstrap standard deviation of ``√T · mean``, which is the
    studentisation Hansen (2005) uses. Estimating it from the same block
    resamples is what makes it respect the autocorrelation `skill.md` §3 says is
    there; a plain sample standard error would not.

    Args:
        matrix: The excess matrix.
        bootstrap: The block bootstrap.

    Returns:
        ``(means, scales, resampled)``.

    Raises:
        InvariantViolationError: If a configuration's bootstrap scale is zero, in
            which case its studentised statistic is a division by zero. That
            happens when every resample produces the identical mean, which means
            the series is constant.
    """
    means = _means(matrix)
    resampled = _resampled_means(matrix, bootstrap)
    root = math.sqrt(matrix.observations)
    count = float(len(resampled))
    scales: list[float] = []
    for position, name in enumerate(matrix.names):
        centred = [root * (draw[position] - means[position]) for draw in resampled]
        average = sum(centred) / count
        variance = sum((value - average) ** 2 for value in centred) / count
        if variance <= 0.0:
            raise InvariantViolationError(
                f"configuration {name!r} has zero bootstrap dispersion, so its "
                f"studentised statistic is undefined. Every resample produced "
                f"the same mean, which means the excess return series is "
                f"constant -- a series with no variation is not an infinitely "
                f"significant strategy, it is a series the bootstrap has nothing "
                f"to resample."
            )
        scales.append(math.sqrt(variance))
    return means, tuple(scales), resampled


def _test(
    matrix: ReturnMatrix,
    bootstrap: BlockBootstrap,
    universe: TrialUniverse,
    *,
    recentre: bool,
    label: str,
) -> RealityCheckResult:
    """Run one of the two tests. They differ only in the centring vector.

    Args:
        matrix: The excess matrix.
        bootstrap: The block bootstrap.
        universe: Every trial the study ran.
        recentre: Whether to apply Hansen's re-centring.
        label: The test's reported name.

    Returns:
        The result.
    """
    means, scales, resampled = _deviations(matrix, bootstrap)
    root = math.sqrt(matrix.observations)
    studentised = [
        root * mean / scale for mean, scale in zip(means, scales, strict=True)
    ]
    statistic = max(0.0, max(studentised))
    best = matrix.names[studentised.index(max(studentised))]
    # Hansen (2005) equation 9: a configuration is re-centred to zero when its
    # studentised mean sits below -sqrt(2 log log T). Below that threshold it is
    # too poor to plausibly be the best, and leaving it centred at its own mean
    # is what inflates the Reality Check's null distribution.
    threshold = -math.sqrt(2.0 * math.log(math.log(max(matrix.observations, 3))))
    centres = [
        0.0 if recentre and value < threshold else mean
        for value, mean in zip(studentised, means, strict=True)
    ]
    recentred = sum(
        1 for original, used in zip(means, centres, strict=True) if used != original
    )
    exceeded = 0
    for draw in resampled:
        value = max(
            root * (draw[position] - centres[position]) / scales[position]
            for position in range(len(matrix.names))
        )
        if max(0.0, value) >= statistic:
            exceeded += 1
    return RealityCheckResult(
        test=label,
        p_value=Decimal(exceeded) / Decimal(len(resampled)),
        statistic=Decimal(str(statistic)),
        best=best,
        resamples=len(resampled),
        distinct_resamples=len(set(bootstrap.indices(matrix.observations))),
        recentred=recentred,
        universe=universe,
    )


def reality_check(
    matrix: ReturnMatrix, bootstrap: BlockBootstrap, universe: TrialUniverse
) -> RealityCheckResult:
    """Run White's Reality Check over the whole search universe.

    **Prefer :func:`superior_predictive_ability`.** `skill.md` §11 says SPA is
    generally preferred, and this module's docstring says why: the Reality Check
    centres every configuration at its own mean, so poor models inflate the null
    distribution and the p-value comes out too large.

    Args:
        matrix: The excess-return matrix, from :func:`aligned_returns`.
        bootstrap: The block bootstrap. Reused from M8.2.
        universe: Every trial the study ran.

    Returns:
        The result, with ``recentred`` always zero.
    """
    return _test(matrix, bootstrap, universe, recentre=False, label="reality-check")


def superior_predictive_ability(
    matrix: ReturnMatrix, bootstrap: BlockBootstrap, universe: TrialUniverse
) -> RealityCheckResult:
    """Run Hansen's SPA over the whole search universe -- **the preferred test**.

    Hansen (2005) refines White by re-centring configurations that are too far
    below the benchmark to plausibly be the best. `skill.md` §11: *"less
    sensitive to inclusion of poor models -- less conservative, generally
    preferred."*

    Args:
        matrix: The excess-return matrix, from :func:`aligned_returns`.
        bootstrap: The block bootstrap. Reused from M8.2.
        universe: Every trial the study ran.

    Returns:
        The result, with ``recentred`` counting how many configurations the
        re-centring set to zero.
    """
    return _test(
        matrix,
        bootstrap,
        universe,
        recentre=True,
        label="superior-predictive-ability",
    )
