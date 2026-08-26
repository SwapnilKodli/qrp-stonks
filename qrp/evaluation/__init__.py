"""Outcome Evaluation Engine tracking every prediction through to resolution.

`architecture.md` §21.1. M12.A U2 puts the **first code** in the learning plane,
and it is deliberately the smallest honest thing: a read-only observer that
compares a strategy's realised behaviour to the criteria it promised, and
proposes that a person look.

Propose, never dispose
----------------------

`skill.md` Axiom 6, `governance.md` §9.2 and `architecture.md` §18.1's plane
rights matrix: the Learning plane **may not** write to any model or registry
alias, place an order, or touch live capital.

**No path in this package retires, disables, resizes, promotes or deploys
anything.** The output is an assessment carrying its evidence, and at most a
proposal *requesting human review*. Enforced by an AST walk in
``tests/architecture/test_evaluation_proposes_never_disposes.py``, with every
rule run against a planted violation.

The gap it closes
-----------------

M5.1 built :class:`~qrp.strategies.lifecycle.RetirementCriteria` — frozen,
tighten-only, no ``relax`` — because the moment a human wants to move a
retirement threshold is the moment it is about to trigger. **Nothing had ever
evaluated against them.** :mod:`qrp.evaluation.retirement` does.

The criteria cannot be imported, so they arrive structurally: contract 9 forbids
``qrp.evaluation`` → ``qrp.strategies`` and contract 8 forbids the reverse, so
:class:`~qrp.evaluation.retirement.RetirementCriteriaLike` is a
:class:`~typing.Protocol` M5.1's type already satisfies. **No threshold is
declared here.**

The learning plane's first use of the knowability guard
---------------------------------------------------------

ADR-0013 Option B moved the guard to ``qrp/knowability`` so this plane — cut off
from ``qrp.data`` by contract 9 — could reach it.
:func:`~qrp.evaluation.retirement.observed_at` is the first code that does,
restricting the observations to what was knowable at the assessment instant.
Assessing a strategy as of 1 June on a figure that surfaced on the 15th is
hindsight, and it is the shape in which a retirement decision gets justified by
data nobody had.

What is not here
----------------

§21.1's prediction resolution, SHAP/MDA attribution and Brier/Murphy calibration
are **P12.2's** and need `prediction_history`, which needs the persistence
ADR-0032 has not ratified. Nothing here writes anything.

**No LLM**, asserted structurally.
"""

from __future__ import annotations

from qrp.evaluation.retirement import (
    ASSESSMENT_VERSION,
    OBSERVATION_COLUMNS,
    Assessment,
    Comparison,
    Direction,
    Proposal,
    ProposedAction,
    RealisedBehaviour,
    RetirementCriteriaLike,
    assess,
    canonical,
    digest,
    observed_at,
)

__all__ = [
    "ASSESSMENT_VERSION",
    "OBSERVATION_COLUMNS",
    "Assessment",
    "Comparison",
    "Direction",
    "Proposal",
    "ProposedAction",
    "RealisedBehaviour",
    "RetirementCriteriaLike",
    "assess",
    "canonical",
    "digest",
    "observed_at",
]
