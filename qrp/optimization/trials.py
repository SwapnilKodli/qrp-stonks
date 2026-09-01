"""The trial counter — study-scoped, hash-chained, and never caller-supplied.

`architecture.md` §4.14 gives this package its purpose: *"orchestrate
walk-forward and parameter studies while counting every trial (needed for
DSR/PBO)"*, with §4.15 naming the failure mode it exists to prevent — **silent
multiple testing** — and requiring the trial count to be *"a first-class,
non-optional output"*.

`skill.md` §13: *"always report the metric alongside the number of trials that
produced it."* `contributing.md` §9 item 6 states the consequence of not doing
so: omitting the trial count **inflates** the Deflated Sharpe, because DSR
deflates by the number of configurations searched.

Why the count is not an integer parameter
------------------------------------------

`skill.md` §18's anti-patterns name the subtle version of this failure:
*"counting only the trials in the final experiment while ignoring the hundreds
the adaptive loop silently ran."* A caller who can pass the number can pass a
flattering one, and the flattering one is not a lie anybody has to tell out loud
— it is the number that felt like the real experiment.

So there is **no integer to pass**. :class:`TrialUniverse` has no ``count``
field; ``count`` is derived from the trials it holds. A trial enters only through
:meth:`TrialLedger.evaluate`, which computes the Sharpe from a
:class:`~qrp.optimization.returns.NetReturnSeries` rather than accepting one —
and that series has one constructor,
:func:`~qrp.optimization.returns.net_of_cost`, which refuses anything that did
not come from the event-driven engine. Recording a trial therefore requires
having actually run one.

What the chain guarantees, and what it does not
------------------------------------------------

Each record's digest covers its content and its predecessor's digest, the same
construction :class:`~qrp.risk.kill_switch.TransitionLog` uses and for the same
reason. :meth:`TrialUniverse.verify` re-derives the whole chain.

* **Detected:** amending a recorded trial, deleting one from the middle,
  reordering, or splicing two studies together. Every one of those breaks the
  chain at the point of the edit and at every point after it.
* **Not detected:** truncating the *tail*, or fabricating a short universe from
  nothing. A chain of the first five of five hundred trials is internally
  consistent, and no hash can tell that five hundred were run.

That limit is stated rather than papered over. What defends against it is not
this module: it is that the recording happens on the **evaluation** path, so
under-counting requires not evaluating, and `governance.md` §9 puts promotion in
front of a human who sees the count.

Every configuration counts, including the discarded ones
---------------------------------------------------------

A repeated configuration is a repeated trial and is recorded again. An optimiser
that evaluates the same point twice has searched twice, and §4.15's *silent*
multiple testing is precisely the accounting that treats the second look as free.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Final

from qrp.core.exceptions import InvariantViolationError
from qrp.optimization.returns import NetReturnSeries, sharpe_ratio

if TYPE_CHECKING:
    from qrp.optimization.store import TrialStore

#: Separator for the digest preimage. A character that cannot occur in a decimal
#: or a configuration name, so two different records cannot collapse to one
#: preimage by concatenation.
_FIELD_SEPARATOR: Final = "\x1f"

#: What the first record chains onto. Sixty-four zeros — a digest no content can
#: produce, so an empty chain is distinguishable from a chain whose first record
#: was removed.
GENESIS_DIGEST: Final = "0" * 64

#: The fewest trials a universe may describe. **One.** A study that evaluated one
#: configuration is a real, honest study with no selection to correct for; a
#: study that evaluated none has nothing to report a metric about.
MIN_TRIALS = 1

#: The fewest trials whose Sharpe ratios have a variance. **Two**, at ddof = 1.
MIN_TRIALS_FOR_VARIANCE = 2


def trial_digest(
    *,
    sequence: int,
    configuration: str,
    sharpe: Decimal,
    observations: int,
    events_delivered: int,
    previous_digest: str,
) -> str:
    """Return the chain digest for one trial.

    A pure function of the content and the predecessor's digest: no clock, no
    randomness, no process-local state, and **not** the built-in ``hash``, whose
    string seed is randomised per process. That is the reasoning
    :func:`~qrp.risk.kill_switch.transition_digest` records; this reuses the
    idiom rather than inventing a second one.

    Args:
        sequence: Position in the chain, from zero.
        configuration: The configuration evaluated.
        sharpe: The raw Sharpe it produced.
        observations: How many periods it was measured over.
        events_delivered: The event-driven run's event count.
        previous_digest: The preceding record's digest.

    Returns:
        A hexadecimal SHA-256 digest.
    """
    preimage = _FIELD_SEPARATOR.join(
        (
            str(sequence),
            configuration,
            str(sharpe),
            str(observations),
            str(events_delivered),
            previous_digest,
        )
    )
    return hashlib.sha256(preimage.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class TrialRecord:
    """One evaluated configuration, and its link in the chain.

    Attributes:
        sequence: Position in the study, from zero.
        configuration: What was evaluated. A stable name, not a display label:
            it is part of the digest preimage.
        sharpe: The raw Sharpe the configuration produced. Recorded because the
            Deflated Sharpe deflates by the **variance of the trial Sharpes**,
            not merely by their count.
        observations: The sample length the Sharpe was measured over.
        events_delivered: The event-driven run's event count, carried as the
            provenance stamp of which run this trial rests on.
        digest: This record's chain digest.
    """

    sequence: int
    configuration: str
    sharpe: Decimal
    observations: int
    events_delivered: int
    digest: str


class TrialLedger:
    """The study-scoped counter, whose only mutator is **append**.

    There is no ``amend``, no ``delete``, no ``truncate``, no ``set_count`` and
    no index assignment: :attr:`records` returns a ``tuple``, so a caller holding
    one cannot write through it. :meth:`seal` freezes the whole ledger and takes
    no subset argument, so there is no supported way to seal a chosen part of a
    study.

    The ledger is deliberately **not** a context manager and not reusable across
    studies. Two studies sharing a ledger would report each other's trials, and
    two ledgers for one study would report neither's.
    """

    __slots__ = ("_store",)

    def __init__(self, store: TrialStore | None = None) -> None:
        """Start a study over one store, anchored at :data:`GENESIS_DIGEST`.

        **The ledger keeps no records of its own.** M-LEDGER.1 replaced the
        backing list with a store rather than adding persistence beside it: a
        write-through cache would be a second source of truth that could
        disagree with the table, which is the one thing a trial count must not
        do. ``records`` and :attr:`head_digest` read from the store on every
        call, so an in-memory ledger and a persisted one differ in durability
        and in nothing else.

        Args:
            store: Where the trials live. Defaults to
                :class:`~qrp.optimization.store.InMemoryTrialStore`, which does
                **not** survive the process — pass a
                :class:`~qrp.optimization.store.PostgresTrialStore` for a study
                whose count must outlive the run that produced it (ADR-0046).
        """
        from qrp.optimization.store import InMemoryTrialStore

        self._store: TrialStore = store if store is not None else InMemoryTrialStore()

    def __len__(self) -> int:
        """Return how many configurations have been evaluated.

        Returns:
            The chain length.
        """
        return len(self._store.load())

    def __iter__(self) -> Iterator[TrialRecord]:
        """Iterate the trials in evaluation order.

        Yields:
            Each record, oldest first.
        """
        return iter(self._store.load())

    @property
    def records(self) -> tuple[TrialRecord, ...]:
        """Return every trial, oldest first.

        A ``tuple``, not the backing list.

        Returns:
            The chain.
        """
        return self._store.load()

    @property
    def head_digest(self) -> str:
        """Return the digest the next trial will chain onto.

        Returns:
            The last record's digest, or :data:`GENESIS_DIGEST` when empty.
        """
        recorded = self._store.load()
        return recorded[-1].digest if recorded else GENESIS_DIGEST

    def evaluate(self, configuration: str, series: NetReturnSeries) -> TrialRecord:
        """Record one evaluated configuration and return its trial record.

        **The Sharpe is computed here, not accepted here.** A caller supplying
        the ratio could supply a flattering one; a caller supplying the returns
        has already had to obtain them from
        :func:`~qrp.optimization.returns.net_of_cost`, which admits only
        event-driven results.

        Args:
            configuration: A stable name for what was evaluated. Repeats are
                recorded again — re-evaluating a point is searching twice.
            series: That configuration's net-of-cost returns.

        Returns:
            The appended record.

        Raises:
            InvariantViolationError: If the configuration name is blank. A trial
                nobody can identify cannot be reproduced, and an unnamed one is
                how two different searches become one row.
        """
        if not configuration.strip():
            raise InvariantViolationError(
                "a trial needs a configuration name. An anonymous trial cannot "
                "be reproduced, and skill.md 18 makes the trial ledger the "
                "record of what the search actually looked at."
            )
        sequence = len(self._store.load())
        diagnostic = sharpe_ratio(series)
        record = TrialRecord(
            sequence=sequence,
            configuration=configuration,
            sharpe=diagnostic.value,
            observations=diagnostic.observations,
            events_delivered=series.events_delivered,
            digest=trial_digest(
                sequence=sequence,
                configuration=configuration,
                sharpe=diagnostic.value,
                observations=diagnostic.observations,
                events_delivered=series.events_delivered,
                previous_digest=self.head_digest,
            ),
        )
        self._store.append(record)
        return record

    def seal(self) -> TrialUniverse:
        """Freeze the whole study into the immutable universe a metric requires.

        Takes **no arguments**. There is no ``seal(first=…)`` and no
        ``seal(matching=…)``: a subset of a study is not a study, and offering
        the affordance is offering the under-count.

        Returns:
            The universe over every trial recorded.

        Raises:
            InvariantViolationError: If nothing has been evaluated.
        """
        return TrialUniverse(trials=self.records)


@dataclass(frozen=True, slots=True)
class TrialUniverse:
    """Every trial a study ran — the input a performance metric cannot omit.

    **There is no** ``count`` **field.** :attr:`count` is derived from
    :attr:`trials`, so the number cannot be supplied independently of the trials
    that justify it.

    Attributes:
        trials: Every trial, in evaluation order.

    Raises:
        InvariantViolationError: If empty, or if the chain does not verify.
    """

    trials: tuple[TrialRecord, ...]

    def __post_init__(self) -> None:
        """Refuse an empty or tampered universe.

        Raises:
            InvariantViolationError: If fewer than :data:`MIN_TRIALS`, or if
                :meth:`verify` finds a broken link.
        """
        if len(self.trials) < MIN_TRIALS:
            raise InvariantViolationError(
                f"a trial universe needs at least {MIN_TRIALS} trial; got "
                f"{len(self.trials)}. architecture.md 4.15 makes the trial count "
                f"a first-class, non-optional output, and a universe of zero "
                f"would deflate a Sharpe by nothing at all -- which is exactly "
                f"the inflation contributing.md 9 item 6 warns about, wearing "
                f"the shape of a correction."
            )
        self.verify()

    def verify(self) -> None:
        """Re-derive every digest and refuse a broken chain.

        Detects amendment, deletion from the middle, and reordering. It **cannot**
        detect truncation of the tail — see this module's docstring, which states
        that limit rather than leaving it to be discovered.

        Raises:
            InvariantViolationError: At the first record whose digest does not
                match its content and predecessor.
        """
        previous = GENESIS_DIGEST
        for position, trial in enumerate(self.trials):
            expected = trial_digest(
                sequence=trial.sequence,
                configuration=trial.configuration,
                sharpe=trial.sharpe,
                observations=trial.observations,
                events_delivered=trial.events_delivered,
                previous_digest=previous,
            )
            if trial.digest != expected or trial.sequence != position:
                raise InvariantViolationError(
                    f"the trial chain breaks at position {position} "
                    f"(configuration {trial.configuration!r}, sequence "
                    f"{trial.sequence}): the recorded digest {trial.digest} is "
                    f"not the digest of this content chained onto "
                    f"{previous}. A trial ledger that has been amended, "
                    f"reordered or had a trial removed from the middle no longer "
                    f"describes the search that happened, and the Deflated "
                    f"Sharpe computed from it would deflate by the wrong number."
                )
            previous = trial.digest

    @property
    def count(self) -> int:
        """Return how many trials the study ran.

        **Derived, never supplied.** This is the ``N`` the Deflated Sharpe
        deflates by.

        Returns:
            The trial count.
        """
        return len(self.trials)

    @property
    def sharpes(self) -> tuple[Decimal, ...]:
        """Return every trial's raw Sharpe, in evaluation order.

        Returns:
            The trial Sharpes.
        """
        return tuple(trial.sharpe for trial in self.trials)

    @property
    def best(self) -> TrialRecord:
        """Return the highest-Sharpe trial, ties broken by configuration name.

        The tie-break is by content rather than by position, for the reason
        P8.1d recorded: an ordering derived from insertion order is stable
        within a process and unstable across them.

        Returns:
            The selected trial — *selected*, which is why the deflation exists.
        """
        return max(self.trials, key=lambda trial: (trial.sharpe, trial.configuration))

    @property
    def sharpe_variance(self) -> Decimal:
        """Return the sample variance of the trial Sharpes, at ddof = 1.

        This is ``V[SR̂ₙ]`` in Bailey & López de Prado's expected-maximum
        formula. It is what makes the deflation depend on how *dispersed* the
        search was and not merely on how long it ran: five hundred nearly
        identical configurations are less selection than five very different
        ones.

        Returns:
            The variance.

        Raises:
            InvariantViolationError: If fewer than
                :data:`MIN_TRIALS_FOR_VARIANCE` trials. One number has no
                dispersion, and returning zero would read as "the search found
                identical results" rather than "there was no search to measure".
        """
        if self.count < MIN_TRIALS_FOR_VARIANCE:
            raise InvariantViolationError(
                f"the variance of the trial Sharpes needs at least "
                f"{MIN_TRIALS_FOR_VARIANCE} trials; this universe has "
                f"{self.count}. A single trial has no dispersion to measure, and "
                f"a zero here would be read as a search that found identical "
                f"results rather than as no search at all."
            )
        values = self.sharpes
        size = Decimal(len(values))
        mean = sum(values, Decimal(0)) / size
        return sum(((value - mean) ** 2 for value in values), Decimal(0)) / (
            size - Decimal(1)
        )
