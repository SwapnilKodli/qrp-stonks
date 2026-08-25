"""Tearsheets, DSR/PBO reports, and immutable audit exports.

M-RUNTIME.1 U3. `skill.md` §13's panel, rendered as Markdown — and **nothing
computed here**.

Rendering is not computing
--------------------------

A statistic computed in this package would be a second implementation of one
that already lives in :mod:`qrp.optimization` or :mod:`qrp.analytics`, and the
two would disagree the first time either changed. The copy a *reader* sees
would be the wrong one, so the disagreement would surface as a number in a
report rather than as a failing test.

``tests/architecture/test_reporting_computes_nothing.py`` walks this package's
AST and refuses arithmetic operators, the aggregating builtins, ordering
comparisons and the numeric libraries. Markdown is what makes that affordable:
a Markdown table needs no column widths, so the renderer needs no arithmetic at
all. It also needs no dependency.

Every figure carries its trial count and its blind spot
--------------------------------------------------------

:class:`~qrp.optimization.PanelMetric` cannot exist without a non-blank blind
spot, and every function here takes a
:class:`~qrp.optimization.TrialUniverse` as a required argument with no default.
There is no signature through which a number reaches a reader without the size
of the search behind it.

`.importlinter` contract 5 makes ``dashboard | reporting | monitoring |
analytics`` independent siblings, so this package **cannot import**
:mod:`qrp.analytics`; an attribution arrives as panel metrics handed in by a
caller that can see both.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

from qrp.reporting.tearsheet import (
    RULE,
    render_attribution,
    render_gates,
    render_metric_rows,
    render_panel,
    render_report,
)

__all__ = [
    "RULE",
    "render_attribution",
    "render_gates",
    "render_metric_rows",
    "render_panel",
    "render_report",
]
