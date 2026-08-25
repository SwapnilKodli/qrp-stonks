"""Markdown tearsheets — `skill.md` §13's panel, rendered and nothing else.

§13: *"No single number is trustworthy; report a panel and understand each
metric's blind spot."* And its standards line: *"always report the metric
alongside the number of trials that produced it."*

This module renders that. It **computes nothing.**

Rendering is not computing, and the difference is enforced
------------------------------------------------------------

A statistic computed here would be a second implementation of one that already
exists in :mod:`qrp.optimization` or :mod:`qrp.analytics`, and the two would
disagree the first time either changed. Worse, it would be the copy a *reader*
sees, so the disagreement would surface as a number in a report rather than as
a failing test.

So the rule is structural rather than a convention:
``tests/architecture/test_reporting_computes_nothing.py`` walks this package's
AST and refuses

* any arithmetic operator — ``+ - * / // % ** @`` — in an expression or an
  augmented assignment, and unary ``+``/``-``;
* any call to ``sum``, ``min``, ``max``, ``abs``, ``round``, ``pow`` or
  ``divmod``;
* any ordering comparison — ``< <= > >=`` — because comparing a figure to a
  level is a *decision*, and the decisions belong to
  :func:`~qrp.optimization.evaluate_gates`;
* any import of ``decimal``, ``fractions``, ``math``, ``statistics``,
  ``numpy``, ``polars`` or ``scipy``.

Markdown is what makes that affordable: a Markdown table needs no column
alignment, so the renderer needs no widths, so it needs no arithmetic at all.
It also needs no dependency — this module imports nothing outside the standard
library except the types it renders.

Every figure carries its trial count and its blind spot
--------------------------------------------------------

Structurally, not by discipline.
:class:`~qrp.optimization.PanelMetric` cannot be constructed without a
non-blank ``blind_spot``, and every function here takes a
:class:`~qrp.optimization.TrialUniverse` as a **required argument with no
default** — so there is no signature through which a number reaches a reader
without the size of the search that produced it.

What this module cannot see
---------------------------

`.importlinter` contract 5 makes ``dashboard | reporting | monitoring |
analytics`` **independent siblings**, so this package cannot import
:mod:`qrp.analytics`. It renders an attribution result **handed to it** as
:class:`~qrp.optimization.PanelMetric` values. That is the same asymmetry U1
relied on: the caller sees both layers, the renderer sees one.

No LLM. `skill.md` Axiom 6. A renderer that interpreted its figures would be
the thing §13 exists to prevent, with a language model doing the interpreting.
"""

from __future__ import annotations

from qrp.optimization import (
    GateOutcome,
    GoNoGo,
    MetricPanel,
    PanelMetric,
    TrialUniverse,
)

#: Separates the sections of a rendered report.
RULE = "---"


def _row(cells: tuple[str, ...]) -> str:
    """Render one Markdown table row.

    Args:
        cells: The cell contents, already rendered.

    Returns:
        The row, pipe-delimited.
    """
    body = " | ".join(cells)
    return f"| {body} |"


def _escape(text: str) -> str:
    """Make a string safe inside a Markdown table cell.

    A pipe inside a cell ends the cell, and a newline ends the row. Both occur
    in a blind spot written as prose, so both are neutralised rather than
    trusted.

    Args:
        text: The prose.

    Returns:
        The prose, with pipes escaped and newlines flattened.
    """
    flattened = " ".join(text.split())
    return flattened.replace("|", "\\|")


def render_metric_rows(
    metrics: tuple[PanelMetric, ...], universe: TrialUniverse
) -> tuple[str, ...]:
    """Render panel metrics as Markdown table rows, trial count on every one.

    Args:
        metrics: The figures. Each already carries a blind spot, because
            :class:`~qrp.optimization.PanelMetric` cannot be built without one.
        universe: The trials the study ran. **Required, no default** — `skill.md`
            §13's standards line makes the count part of the figure, and a
            signature that let it be omitted would make it part of the etiquette
            instead.

    Returns:
        The header, the delimiter, and one row per metric.
    """
    trials = f"{universe.count}"
    header = _row(("Metric", "Value", "Trials", "Blind spot"))
    delimiter = _row(("---", "---", "---", "---"))
    rows = tuple(
        _row(
            (
                _escape(metric.name),
                f"{metric.value}",
                trials,
                _escape(metric.blind_spot),
            )
        )
        for metric in metrics
    )
    return (header, delimiter, *rows)


def render_panel(panel: MetricPanel, universe: TrialUniverse) -> str:
    """Render `skill.md` §13's metric panel.

    Args:
        panel: The figures, which are never one number —
            :class:`~qrp.optimization.MetricPanel` refuses to be empty.
        universe: The trials the study ran.

    Returns:
        A Markdown section.
    """
    lines = (
        "## Performance panel",
        "",
        f"Resting on **{panel.path_count}** simulated paths and "
        f"**{universe.count}** trials. `skill.md` 13: no single number is "
        f"trustworthy, so read the blind spot beside every figure.",
        "",
        *render_metric_rows(panel.metrics, universe),
    )
    return "\n".join(lines)


def render_attribution(
    title: str, metrics: tuple[PanelMetric, ...], universe: TrialUniverse
) -> str:
    """Render an attribution result that was computed somewhere else.

    Contract 5 makes ``reporting`` and ``analytics`` independent siblings, so
    the decomposition arrives as panel metrics rather than as an attribution
    object this package could inspect — and there is nothing here that could
    recompute or second-guess it.

    Args:
        title: What the section is called.
        metrics: The decomposition, as panel metrics.
        universe: The trials the study ran.

    Returns:
        A Markdown section.
    """
    lines = (
        f"## {title}",
        "",
        *render_metric_rows(metrics, universe),
    )
    return "\n".join(lines)


def _gate_row(outcome: GateOutcome) -> str:
    """Render one gate outcome.

    Args:
        outcome: The gate's result, with the number, the level and the source
            of the level already attached.

    Returns:
        A Markdown table row.
    """
    verdict = "PASS" if outcome.passed else "REFUSED"
    return _row(
        (
            _escape(outcome.name),
            verdict,
            f"{outcome.observed}",
            f"{outcome.threshold}",
            _escape(outcome.basis),
        )
    )


def render_gates(verdict: GoNoGo) -> str:
    """Render the three go/no-go gates and the verdict they compose.

    :attr:`~qrp.optimization.GoNoGo.advances` is a property over the three
    outcomes, so this renders a decision that was already made. There is no
    override to render and no partial state to represent.

    Args:
        verdict: The verdict, which carries its own trial universe.

    Returns:
        A Markdown section.
    """
    advances = "ADVANCES" if verdict.advances else "DOES NOT ADVANCE"
    refused = ", ".join(outcome.name for outcome in verdict.refusals)
    reason = f" Refused by: {refused}." if verdict.refusals else ""
    lines = (
        "## Go / no-go",
        "",
        f"**{advances}.**{reason} Measured over **{verdict.universe.count}** trials.",
        "",
        _row(("Gate", "Verdict", "Observed", "Threshold", "Basis")),
        _row(("---", "---", "---", "---", "---")),
        *tuple(_gate_row(outcome) for outcome in verdict.outcomes),
    )
    return "\n".join(lines)


def render_report(
    title: str,
    panel: MetricPanel,
    verdict: GoNoGo,
    attributions: tuple[tuple[str, tuple[PanelMetric, ...]], ...],
) -> str:
    """Render a whole tearsheet.

    Args:
        title: What the report is called.
        panel: `skill.md` §13's metric panel.
        verdict: The go/no-go, which supplies the trial universe for every
            section — the report cannot render one search's figures beside
            another's count.
        attributions: ``(section title, metrics)`` for each attribution handed
            in from :mod:`qrp.analytics`. May be empty; a report without an
            attribution is still a report.

    Returns:
        The Markdown document.
    """
    sections = (
        f"# {title}",
        "",
        render_gates(verdict),
        "",
        RULE,
        "",
        render_panel(panel, verdict.universe),
        *tuple(
            line
            for section_title, metrics in attributions
            for line in (
                "",
                RULE,
                "",
                render_attribution(section_title, metrics, verdict.universe),
            )
        ),
        "",
    )
    return "\n".join(sections)
