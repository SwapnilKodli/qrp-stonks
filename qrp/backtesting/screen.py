"""The vectorized fast screen — triage only, and structurally unable to decide.

`architecture.md` §8.1 describes two tiers and the relationship between them:

1. **Vectorized fast screen** — Polars, *coarse costs*, for rapid hypothesis
   triage. **NEVER used for go/no-go.**
2. **Event-driven high-fidelity engine** — *"the only engine whose results feed
   DSR/PBO gates"*.

`roadmap.md` M8.1 T7 marks the screen **never for go/no-go** in the same words.

Why the type is distinct
------------------------

`skill.md` §11: the screen exists to filter the search space; the engine exists
to decide. Confusing the two is how a cheap approximation acquires the authority
of an expensive one — and it does not happen by anyone deciding to do it. It
happens because both tiers produce "a number per candidate", someone writes a
function taking "the results", and a year later nobody remembers which tier fed
it.

So :class:`ScreenResult` and :class:`~qrp.backtesting.golden.ReferenceRun` are
**separate types sharing no base**. They cannot be passed to the same function,
cannot be compared, and cannot be mixed in a collection without a type error.
``tests/architecture/test_screen_cannot_decide.py`` asserts by AST walk that no
callable resembling a validation gate accepts a :class:`ScreenResult`, and runs
that rule against a planted consumer so it is not a probe that has only ever seen
clean code.

The validation gates do not exist yet — P8.3 builds DSR, PBO and the t > 3.0
hurdle. That is exactly why the guarantee has to be structural now: a rule that
fails when someone wires a screen result into a gate is worth more than a note
saying not to.

Coarse costs, and saying so
---------------------------

The screen applies a **single blended cost rate**, not the nine-component model.
That is the point of it being cheap, and it is why its output may not decide
anything: `skill.md` §11 names cost omission the most common way a backtest lies,
and a blended rate omits the square-root impact term whose whole significance is
that it grows super-linearly with size. The screen will therefore be **optimistic
about large orders**, systematically, and no amount of care in reading it fixes
that.

What the screen *does* guarantee is direction: a candidate the screen prices as
worse is worse under the full model too, all else equal. That is enough to
triage and not enough to decide.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

import polars as pl

from qrp.core.exceptions import InvariantViolationError


@dataclass(frozen=True, slots=True)
class CoarseCostRate:
    """A single blended cost rate, configured with no default.

    Attributes:
        rate: Total friction as a fraction of notional, blending spread,
            commission, fees, tax and a flat allowance for impact.

    Raises:
        InvariantViolationError: If the rate is negative, or at least one, which
            would price every trade as a total loss.
    """

    rate: Decimal

    def __post_init__(self) -> None:
        """Validate the blended rate.

        Raises:
            InvariantViolationError: If outside ``[0, 1)``.
        """
        if not (Decimal(0) <= self.rate < Decimal(1)):
            raise InvariantViolationError(
                f"a coarse cost rate must lie in [0, 1); got {self.rate}. At or "
                f"above one every trade costs its whole notional, which is not a "
                f"triage screen, it is a refusal."
            )


@dataclass(frozen=True, slots=True)
class ScreenResult:
    """One candidate's **triage** result. Deliberately not a decision.

    Shares no base with :class:`~qrp.backtesting.golden.ReferenceRun` and carries
    no verdict field. There is nothing on this type a gate could read as a
    ruling, which is the guarantee — not the docstring.

    Attributes:
        candidate: The hypothesis identifier.
        gross_edge: Modelled gross edge before frictions.
        coarse_cost: The blended cost applied.
        coarse_net_edge: ``gross_edge - coarse_cost``. **An approximation**, and
            named so a reader cannot mistake it for the engine's net EV.
    """

    candidate: str
    gross_edge: Decimal
    coarse_cost: Decimal
    coarse_net_edge: Decimal


def screen(candidates: pl.DataFrame, cost: CoarseCostRate) -> tuple[ScreenResult, ...]:
    """Price a candidate set cheaply, for triage.

    Polars, vectorized, one blended rate. The result is **sorted by candidate
    name**, not by the frame's row order: a triage result whose ordering depended
    on how the frame happened to be assembled would give two callers different
    shortlists from the same data.

    Args:
        candidates: A frame with ``candidate`` (string), ``gross_edge`` and
            ``notional`` columns.
        cost: The blended cost rate.

    Returns:
        One result per candidate, ordered by candidate name.

    Raises:
        InvariantViolationError: If a required column is missing, or the frame is
            empty. An empty screen is not a finding that nothing survived; it is
            no screening.
    """
    required = {"candidate", "gross_edge", "notional"}
    missing = sorted(required - set(candidates.columns))
    if missing:
        raise InvariantViolationError(
            f"the candidate frame is missing {missing}. A screen that silently "
            f"skipped a missing column would report a shortlist drawn from data "
            f"it never read."
        )
    if candidates.height == 0:
        raise InvariantViolationError(
            "the candidate frame is empty. That is not a finding that nothing "
            "survived triage; it is no triage."
        )

    priced = candidates.with_columns(
        (pl.col("notional") * float(cost.rate)).alias("coarse_cost")
    ).with_columns(
        (pl.col("gross_edge") - pl.col("coarse_cost")).alias("coarse_net_edge")
    )
    rows = priced.select(
        "candidate", "gross_edge", "coarse_cost", "coarse_net_edge"
    ).sort("candidate")
    return tuple(
        ScreenResult(
            candidate=str(row["candidate"]),
            gross_edge=Decimal(str(row["gross_edge"])),
            coarse_cost=Decimal(str(row["coarse_cost"])),
            coarse_net_edge=Decimal(str(row["coarse_net_edge"])),
        )
        for row in rows.iter_rows(named=True)
    )


def survivors(results: Sequence[ScreenResult]) -> tuple[str, ...]:
    """Return the candidates worth sending to the event-driven engine.

    `skill.md` Core Axiom 1: if expected value is not positive after realistic
    costs there is no trade. The screen's costs are **not** realistic — they are
    coarse and optimistic about size — so a survivor here is a candidate that has
    not yet been ruled out, never one that has been ruled in.

    Args:
        results: A screen's output.

    Returns:
        The surviving candidate names, ordered.

    Raises:
        InvariantViolationError: If no results are supplied.
    """
    if not results:
        raise InvariantViolationError(
            "cannot select survivors from zero screen results; an empty input is "
            "an absent screening rather than a shortlist of nothing."
        )
    return tuple(
        sorted(result.candidate for result in results if result.coarse_net_edge > 0)
    )
