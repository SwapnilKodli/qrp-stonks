"""Count every fit a baseline search performed, through the one ledger.

`skill.md` §18's anti-pattern is counting the final experiment and ignoring the
search that found it. A grid of ``C`` candidates over ``F`` purged folds performs
``C x F`` fits and one refit, and **every one of them is a look at the data**. A
ledger holding one entry for the selected model understates the multiple-testing
exposure by a factor of ``C x F``, and understates it in the direction that makes
a result look better.

Why this lives here and not in `qrp/ml`
--------------------------------------

`architecture.md` §3.2 contract 5 places ``optimization`` **outside**
``backtesting``, which is outside ``ml``. So ``optimization`` may import both and
neither may import it. `qrp.ml.baselines.select` therefore *cannot* count its own
fits — not as an oversight, but because counting needs the ledger and the ledger
is outward. That is why :class:`~qrp.ml.baselines.UncountedSearch` exists and why
it is still correct on a selection that has not passed through this module.

There is exactly one counting path
----------------------------------

:meth:`~qrp.optimization.trials.TrialLedger.evaluate` is the only place a trial
is recorded here. Nothing in this module appends to a ledger by another route,
constructs a :class:`~qrp.optimization.returns.NetReturnSeries` by another route,
or relaxes either signature. A fit reaches the ledger by being converted into an
event stream, replayed, and netted through the provenance seam — the same path a
strategy's returns take.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from qrp.backtesting.conversion import Prediction, convert, gross_returns
from qrp.backtesting.golden import run_reference
from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Money
from qrp.ml.baselines import BaselineFamily, Selection
from qrp.optimization.returns import net_of_cost
from qrp.optimization.trials import TrialLedger, TrialRecord

#: Separator inside a configuration name. A ledger row has to be reproducible
#: from its name alone, so the name carries every field that distinguishes one
#: fit from another.
_FIELD_SEPARATOR = "|"


class PredictionSource(Protocol):
    """Supplies the predictions one fitted configuration produced.

    Typed as a Protocol **in the consumer**, the idiom this repository uses for
    every port-like seam. It keeps ``optimization`` from depending on whatever
    produced the predictions, and it keeps this module from growing a model
    runner it has no business owning.
    """

    def __call__(self, configuration: str) -> Sequence[Prediction]:
        """Return the predictions for one configuration.

        Args:
            configuration: The configuration name, as
                :func:`configuration_name` builds it.

        Returns:
            That configuration's predictions.
        """
        ...


@dataclass(frozen=True, slots=True)
class CountedSearch:
    """A search whose every fit reached the ledger.

    The counterpart to :class:`~qrp.ml.baselines.UncountedSearch`, and
    deliberately a **different type** rather than a flag on the same one. A
    boolean would be settable by a consumer, which is the affordance
    `roadmap.md` M-BASELINE.1 forbids; a distinct type can only be obtained by
    calling :func:`count_baseline_search`, which cannot return without having
    appended to a ledger.

    Attributes:
        fits: How many fits were counted.
        candidates: How many configurations the grid held.
        records: The ledger records, in the order they were appended.
        head_digest: The ledger's head after counting, so a report can show
            which chain these trials belong to.
    """

    fits: int
    candidates: int
    records: tuple[TrialRecord, ...]
    head_digest: str

    def __post_init__(self) -> None:
        """Refuse a counted search that counted nothing.

        Raises:
            InvariantViolationError: If no records were appended. An empty
                counted search is an uncounted one wearing the other type.
        """
        if not self.records:
            raise InvariantViolationError(
                "a counted search holds no ledger records. skill.md 18 makes "
                "the ledger the record of what the search actually looked at, "
                "so a CountedSearch with nothing in it asserts a count that "
                "never happened."
            )
        if len(self.records) != self.fits:
            raise InvariantViolationError(
                f"a counted search reports {self.fits} fit(s) but holds "
                f"{len(self.records)} record(s). The two cannot disagree: the "
                f"ledger is what makes the count true."
            )


def configuration_name(
    family: BaselineFamily,
    strength: str,
    l1_ratio: str,
    stage: str,
) -> str:
    """Build the stable name one fit is recorded under.

    Args:
        family: The baseline family.
        strength: The regularization strength.
        l1_ratio: The L1 fraction.
        stage: Which fold, or ``refit`` for the final whole-sample fit.

    Returns:
        The name.
    """
    return _FIELD_SEPARATOR.join(
        (str(family), f"strength={strength}", f"l1={l1_ratio}", f"stage={stage}")
    )


def _count_one(
    ledger: TrialLedger,
    configuration: str,
    predictions: Sequence[Prediction],
    capital: Money,
) -> TrialRecord:
    """Convert, replay, net and record one fit.

    Args:
        ledger: The ledger.
        configuration: The fit's name.
        predictions: That fit's predictions.
        capital: The capital base.

    Returns:
        The appended record.
    """
    stream = convert(predictions)
    run = run_reference(stream.events)
    series = net_of_cost(gross_returns(run, stream), run, capital)
    return ledger.evaluate(configuration, series)


def count_baseline_search(
    ledger: TrialLedger,
    selection: Selection,
    family: BaselineFamily,
    source: PredictionSource,
    capital: Money,
) -> CountedSearch:
    """Record every fit a baseline search performed, not only the selected one.

    Each of ``selection.scores`` is one fit on one fold, and the chosen model is
    one further fit on the whole sample. All of them are recorded, because all of
    them looked at the data.

    Args:
        ledger: The ledger to append to. The only one.
        selection: The search to count.
        family: The family the search was over.
        source: Supplies each configuration's predictions.
        capital: The capital base returns and costs are fractions of.

    Returns:
        The counted search.

    Raises:
        InvariantViolationError: If the selection reports no fold scores, which
            would mean a selection made without evaluating anything.
    """
    if not selection.scores:
        raise InvariantViolationError(
            "a selection carries no fold scores, so there is nothing to count. "
            "A strength selected without evaluating a candidate was not "
            "selected, it was chosen."
        )

    records: list[TrialRecord] = []
    for score in selection.scores:
        configuration = configuration_name(
            family, str(score.strength), str(score.l1_ratio), str(score.fold)
        )
        records.append(
            _count_one(ledger, configuration, source(configuration), capital)
        )

    refit = configuration_name(
        family,
        str(selection.chosen.strength),
        str(selection.chosen.l1_ratio),
        "refit",
    )
    records.append(_count_one(ledger, refit, source(refit), capital))

    return CountedSearch(
        fits=len(records),
        candidates=len({(s.strength, s.l1_ratio) for s in selection.scores}),
        records=tuple(records),
        head_digest=ledger.head_digest,
    )
