"""The tearsheet renders every figure with its trial count and its blind spot."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

import pytest

from qrp.analytics.brinson import Segment, SegmentedBook, brinson_attribution
from qrp.optimization import GoNoGo, MetricPanel, PanelMetric, TrialUniverse
from qrp.reporting import (
    render_attribution,
    render_gates,
    render_metric_rows,
    render_panel,
    render_report,
)

PERIOD_END: Final = datetime(2026, 8, 1, tzinfo=UTC)


def test_every_metric_row_carries_the_trial_count(
    panel: MetricPanel, universe: TrialUniverse
) -> None:
    """`skill.md` §13's standards line, on every row rather than in a footer."""
    rows = render_metric_rows(panel.metrics, universe)
    body = rows[2:]

    assert len(body) == len(panel.metrics)
    for row in body:
        assert f"| {universe.count} |" in row


def test_every_metric_row_carries_its_blind_spot(
    panel: MetricPanel, universe: TrialUniverse
) -> None:
    """Structurally guaranteed upstream, and rendered rather than dropped."""
    rendered = "\n".join(render_metric_rows(panel.metrics, universe))

    for metric in panel.metrics:
        head = metric.blind_spot.split("|")[0].strip()
        assert head in rendered


def test_a_pipe_inside_a_blind_spot_does_not_break_the_table(
    panel: MetricPanel, universe: TrialUniverse
) -> None:
    """A pipe ends a Markdown cell, and blind spots are prose.

    Every row must have the same cell count as the header, or a reader's
    renderer silently shifts a value into the wrong column.
    """
    rows = render_metric_rows(panel.metrics, universe)
    # Count only the pipes that still delimit a cell: an escaped one is
    # literal text to a Markdown reader and must not be counted as a border.
    widths = {row.replace("\\|", "").count("|") for row in rows}

    assert any("|" in metric.blind_spot for metric in panel.metrics), (
        "no fixture blind spot contains a pipe, so this test proves nothing."
    )
    assert widths == {5}
    assert "\\|" in "\n".join(rows)


def test_a_newline_inside_a_blind_spot_is_flattened(
    universe: TrialUniverse,
) -> None:
    """A newline ends a Markdown row as surely as a pipe ends a cell."""
    metrics = (
        PanelMetric(
            name="planted",
            value=Decimal(1),
            blind_spot="first line\nsecond line",
        ),
    )

    rows = render_metric_rows(metrics, universe)

    assert len(rows) == 3
    assert "\n" not in rows[2]
    assert "first line second line" in rows[2]


def test_the_panel_names_its_path_count_and_its_trial_count(
    panel: MetricPanel, universe: TrialUniverse
) -> None:
    """Two different provenances, neither standing in for the other."""
    rendered = render_panel(panel, universe)

    assert "500" in rendered
    assert f"**{universe.count}** trials" in rendered
    assert universe.count == 3


def test_the_gates_section_renders_the_refusal_and_names_the_gate(
    verdict: GoNoGo,
) -> None:
    """The branch an operator reads under pressure."""
    rendered = render_gates(verdict)

    assert "DOES NOT ADVANCE" in rendered
    assert "Refused by: deflated-sharpe." in rendered
    assert "REFUSED" in rendered
    assert "PASS" in rendered
    assert "Harvey, Liu & Zhu (2016)" in rendered
    assert f"**{verdict.universe.count}** trials" in rendered


def test_the_gates_section_renders_an_advance_when_every_gate_passes(
    verdict: GoNoGo,
) -> None:
    """The other branch, so neither is rendered by an untested path."""
    passing = GoNoGo(
        t_statistic=verdict.t_statistic,
        deflated_sharpe=type(verdict.deflated_sharpe)(
            name="deflated-sharpe",
            passed=True,
            observed=Decimal("0.98"),
            threshold=Decimal("0.95"),
            basis="test fixture only; the real level is the Founder's",
        ),
        backtest_overfitting=verdict.backtest_overfitting,
        universe=verdict.universe,
    )

    rendered = render_gates(passing)

    assert "**ADVANCES.**" in rendered
    assert "Refused by" not in rendered


def test_the_gate_rows_carry_the_observed_the_threshold_and_the_basis(
    verdict: GoNoGo,
) -> None:
    """A gate that reports only pass or fail gets argued with."""
    rendered = render_gates(verdict)

    for outcome in verdict.outcomes:
        assert f"| {outcome.observed} |" in rendered
        assert f"| {outcome.threshold} |" in rendered
        assert outcome.basis in rendered


def test_an_attribution_is_rendered_from_metrics_handed_in(
    universe: TrialUniverse,
) -> None:
    """Contract 5: reporting cannot reach the attribution, only its result."""
    book = SegmentedBook(
        segments=(
            Segment(
                name="tech",
                portfolio_weight=Decimal("0.70"),
                benchmark_weight=Decimal("0.50"),
                portfolio_return=Decimal("0.10"),
                benchmark_return=Decimal("0.08"),
            ),
            Segment(
                name="staples",
                portfolio_weight=Decimal("0.30"),
                benchmark_weight=Decimal("0.50"),
                portfolio_return=Decimal("0.02"),
                benchmark_return=Decimal("0.01"),
            ),
        ),
        basis="equal-weight two-sector benchmark, fixed before the period.",
        asof=PERIOD_END,
    )
    result = brinson_attribution(book)

    rendered = render_attribution("Attribution", result.panel(), universe)

    assert "## Attribution" in rendered
    assert f"| {result.allocation} |" in rendered
    assert f"| {result.selection} |" in rendered
    assert f"| {result.interaction} |" in rendered
    assert rendered.count(f"| {universe.count} |") == 4


def test_the_whole_report_renders_every_section(
    panel: MetricPanel, verdict: GoNoGo
) -> None:
    """One document, in a fixed order, with the verdict first."""
    metrics = (
        PanelMetric(
            name="brinson-allocation",
            value=Decimal("0.006"),
            blind_spot="measured against a benchmark somebody chose.",
        ),
    )

    rendered = render_report(
        "Momentum candidate", panel, verdict, (("Attribution", metrics),)
    )

    assert rendered.startswith("# Momentum candidate\n")
    assert rendered.index("## Go / no-go") < rendered.index("## Performance panel")
    assert rendered.index("## Performance panel") < rendered.index("## Attribution")
    assert "---" in rendered


def test_a_report_without_an_attribution_is_still_a_report(
    panel: MetricPanel, verdict: GoNoGo
) -> None:
    """The empty branch, rendered rather than crashed on."""
    rendered = render_report("Momentum candidate", panel, verdict, ())

    assert "## Performance panel" in rendered
    assert "## Attribution" not in rendered


def test_the_render_is_deterministic(panel: MetricPanel, verdict: GoNoGo) -> None:
    """Two calls over the same state produce the identical document."""
    first = render_report("Momentum candidate", panel, verdict, ())
    second = render_report("Momentum candidate", panel, verdict, ())

    assert first == second


def test_no_render_function_lets_the_trial_count_be_omitted() -> None:
    """Structural: there is no signature through which a bare number escapes.

    Checked against the signatures, so a default added later fails here rather
    than being noticed in a report somebody had already circulated.
    """
    for function in (render_metric_rows, render_panel, render_attribution):
        parameters = inspect.signature(function).parameters
        assert "universe" in parameters, function.__name__
        assert parameters["universe"].default is inspect.Parameter.empty, (
            function.__name__
        )
    assert (
        inspect.signature(render_gates).parameters["verdict"].default
        is inspect.Parameter.empty
    )


def test_render_gates_takes_the_verdict_that_owns_its_own_trials(
    verdict: GoNoGo,
) -> None:
    """It cannot render one search's gates beside another search's count."""
    parameters = set(inspect.signature(render_gates).parameters)

    assert parameters == {"verdict"}
    assert verdict.universe.count == 3


def test_an_empty_panel_cannot_reach_the_renderer() -> None:
    """The guard is upstream, and the report inherits it.

    An empty panel is a report with nothing in it presented as a clean one, and
    :class:`~qrp.optimization.MetricPanel` refuses to be one -- so nothing here
    has to check.
    """
    from qrp.core.exceptions import InvariantViolationError

    with pytest.raises(InvariantViolationError, match="at least one metric"):
        MetricPanel(metrics=(), path_count=500)
