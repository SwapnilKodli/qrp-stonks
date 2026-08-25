"""Brinson allocation/selection, and the identity it refuses to fake."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

import pytest

from qrp.analytics.brinson import (
    MIN_SEGMENTS,
    BrinsonAttribution,
    Segment,
    SegmentedBook,
    brinson_attribution,
)
from qrp.core.exceptions import InvariantViolationError

AT: Final = datetime(2026, 8, 25, tzinfo=UTC)
BASIS: Final = "equal-weight two-sector benchmark, fixed before the period."


def segment(
    name: str,
    portfolio_weight: str,
    benchmark_weight: str,
    portfolio_return: str,
    benchmark_return: str,
) -> Segment:
    """Return one segment.

    Args:
        name: The bucket.
        portfolio_weight: The book's weight.
        benchmark_weight: The benchmark's weight.
        portfolio_return: The book's return in it.
        benchmark_return: The benchmark's return in it.

    Returns:
        The segment.
    """
    return Segment(
        name=name,
        portfolio_weight=Decimal(portfolio_weight),
        benchmark_weight=Decimal(benchmark_weight),
        portfolio_return=Decimal(portfolio_return),
        benchmark_return=Decimal(benchmark_return),
    )


def book() -> SegmentedBook:
    """Return a two-segment book that over-weights the winner.

    Returns:
        The book.
    """
    return SegmentedBook(
        segments=(
            segment("tech", "0.70", "0.50", "0.10", "0.08"),
            segment("staples", "0.30", "0.50", "0.02", "0.01"),
        ),
        basis=BASIS,
        asof=AT,
    )


def test_the_three_components_reconstruct_the_active_return() -> None:
    """The identity, exactly and in Decimal.

    This is the whole reason the decomposition is trustworthy: three numbers
    that do not add up to the whole are not an explanation of it.
    """
    result = brinson_attribution(book())

    assert (
        result.allocation + result.selection + result.interaction
        == result.active_return
    )


def test_the_active_return_is_the_difference_of_the_two_returns() -> None:
    """Measured against the arithmetic written out by hand.

    `governance.md` §8.8 -- a self-consistency check would pass for any
    decomposition that merely summed to whatever it called the active return.
    """
    subject = book()
    portfolio = Decimal("0.70") * Decimal("0.10") + Decimal("0.30") * Decimal("0.02")
    benchmark = Decimal("0.50") * Decimal("0.08") + Decimal("0.50") * Decimal("0.01")

    result = brinson_attribution(subject)

    assert subject.portfolio_return == portfolio
    assert subject.benchmark_return == benchmark
    assert result.active_return == portfolio - benchmark


def test_each_component_matches_the_bhb_formula() -> None:
    """Allocation, selection and interaction, per segment, by hand."""
    result = brinson_attribution(book())
    benchmark_total = Decimal("0.50") * Decimal("0.08") + Decimal("0.50") * Decimal(
        "0.01"
    )
    tech = next(item for item in result.per_segment if item.name == "tech")

    assert tech.allocation == (Decimal("0.70") - Decimal("0.50")) * (
        Decimal("0.08") - benchmark_total
    )
    assert tech.selection == Decimal("0.50") * (Decimal("0.10") - Decimal("0.08"))
    assert tech.interaction == (Decimal("0.70") - Decimal("0.50")) * (
        Decimal("0.10") - Decimal("0.08")
    )
    assert tech.total == tech.allocation + tech.selection + tech.interaction


def test_the_totals_are_the_sums_of_the_segments() -> None:
    """Nothing appears at the top that is not attributable to a bucket."""
    result = brinson_attribution(book())

    assert result.allocation == sum(
        (item.allocation for item in result.per_segment), Decimal(0)
    )
    assert result.selection == sum(
        (item.selection for item in result.per_segment), Decimal(0)
    )
    assert result.interaction == sum(
        (item.interaction for item in result.per_segment), Decimal(0)
    )


def test_a_book_identical_to_its_benchmark_attributes_nothing() -> None:
    """No decision, no contribution — in all three components."""
    identical = SegmentedBook(
        segments=(
            segment("tech", "0.50", "0.50", "0.08", "0.08"),
            segment("staples", "0.50", "0.50", "0.01", "0.01"),
        ),
        basis=BASIS,
        asof=AT,
    )

    result = brinson_attribution(identical)

    assert result.allocation == Decimal(0)
    assert result.selection == Decimal(0)
    assert result.interaction == Decimal(0)
    assert result.active_return == Decimal(0)


def test_pure_weighting_produces_allocation_and_no_selection() -> None:
    """Over-weighting a segment you tracked exactly is a weighting decision."""
    weighting_only = SegmentedBook(
        segments=(
            segment("tech", "0.80", "0.50", "0.08", "0.08"),
            segment("staples", "0.20", "0.50", "0.01", "0.01"),
        ),
        basis=BASIS,
        asof=AT,
    )

    result = brinson_attribution(weighting_only)

    assert result.selection == Decimal(0)
    assert result.interaction == Decimal(0)
    assert result.allocation > Decimal(0)


def test_pure_stock_picking_produces_selection_and_no_allocation() -> None:
    """Beating the benchmark at benchmark weights is a within-segment decision."""
    picking_only = SegmentedBook(
        segments=(
            segment("tech", "0.50", "0.50", "0.12", "0.08"),
            segment("staples", "0.50", "0.50", "0.01", "0.01"),
        ),
        basis=BASIS,
        asof=AT,
    )

    result = brinson_attribution(picking_only)

    assert result.allocation == Decimal(0)
    assert result.interaction == Decimal(0)
    assert result.selection > Decimal(0)


def test_a_market_neutral_book_is_refused_rather_than_silently_wrong() -> None:
    """The finding this module exists to prevent.

    §19.3 asks for Brinson *adapted to systematic books*, and the honest
    adaptation is a refusal. The three-way identity needs both vectors to sum to
    one; a market-neutral book sums to about zero. Running it anyway returns
    three components that fail to reconstruct the active return, with nothing
    anywhere saying so.
    """
    with pytest.raises(InvariantViolationError, match="weights sum to"):
        SegmentedBook(
            segments=(
                segment("long", "0.50", "0.50", "0.10", "0.08"),
                segment("short", "-0.50", "0.50", "0.02", "0.01"),
            ),
            basis=BASIS,
            asof=AT,
        )


def test_a_negative_weight_that_still_nets_to_one_is_accepted() -> None:
    """Negative weights are not the problem; the *sum* is.

    A 130/30 book nets to one and the identity holds over it exactly. Refusing
    every short would have been a restriction dressed as a guard, and this is
    the measurement that says which one the refusal above is.
    """
    levered = SegmentedBook(
        segments=(
            segment("long", "1.30", "0.50", "0.10", "0.08"),
            segment("short", "-0.30", "0.50", "0.02", "0.01"),
        ),
        basis=BASIS,
        asof=AT,
    )

    result = brinson_attribution(levered)

    assert (
        result.allocation + result.selection + result.interaction
        == result.active_return
    )


def test_the_refusal_is_not_theatre_the_identity_really_fails() -> None:
    """Measured, not asserted: the components genuinely miss the active return.

    Constructed by hand from the same formulas, over weights that sum to 1.0 on
    the benchmark side and 1.2 on the book's. If the identity held anyway, the
    refusal above would be an arbitrary restriction rather than a guard.
    """
    rows = (
        ("long", Decimal("0.90"), Decimal("0.50"), Decimal("0.10"), Decimal("0.08")),
        ("short", Decimal("0.30"), Decimal("0.50"), Decimal("0.02"), Decimal("0.01")),
    )
    benchmark_total = sum((wb * rb for _, _, wb, _, rb in rows), Decimal(0))
    portfolio_total = sum((wp * rp for _, wp, _, rp, _ in rows), Decimal(0))
    components = sum(
        (
            (wp - wb) * (rb - benchmark_total) + wb * (rp - rb) + (wp - wb) * (rp - rb)
            for _, wp, wb, rp, rb in rows
        ),
        Decimal(0),
    )

    assert sum((wp for _, wp, _, _, _ in rows), Decimal(0)) == Decimal("1.20")
    assert components != portfolio_total - benchmark_total


def test_a_decomposition_that_does_not_add_up_cannot_be_constructed() -> None:
    """The guard is on the type, so no other producer can bypass it."""
    with pytest.raises(InvariantViolationError, match="does not reconstruct"):
        BrinsonAttribution(
            allocation=Decimal("0.01"),
            selection=Decimal("0.01"),
            interaction=Decimal(0),
            active_return=Decimal("0.05"),
            per_segment=(),
            basis=BASIS,
            asof=AT,
        )


def test_a_blank_benchmark_basis_is_refused() -> None:
    """Allocation measures a decision against something. Say what."""
    with pytest.raises(InvariantViolationError, match="stated benchmark basis"):
        SegmentedBook(
            segments=(
                segment("tech", "0.50", "0.50", "0.08", "0.08"),
                segment("staples", "0.50", "0.50", "0.01", "0.01"),
            ),
            basis="  ",
            asof=AT,
        )


def test_a_single_segment_book_is_refused() -> None:
    """With one bucket the weighting decision was never available to make."""
    with pytest.raises(InvariantViolationError, match=f"at least {MIN_SEGMENTS}"):
        SegmentedBook(
            segments=(segment("everything", "1", "1", "0.08", "0.08"),),
            basis=BASIS,
            asof=AT,
        )


def test_a_repeated_segment_name_is_refused() -> None:
    """Two buckets under one name cannot be matched to the benchmark's."""
    with pytest.raises(InvariantViolationError, match="repeats a segment name"):
        SegmentedBook(
            segments=(
                segment("tech", "0.25", "0.25", "0.08", "0.08"),
                segment("tech", "0.25", "0.25", "0.08", "0.08"),
                segment("staples", "0.50", "0.50", "0.01", "0.01"),
            ),
            basis=BASIS,
            asof=AT,
        )


def test_an_unnamed_segment_is_refused() -> None:
    """A contribution nobody can attribute to a bucket is not an attribution."""
    with pytest.raises(InvariantViolationError, match="segment needs a name"):
        segment(" ", "0.5", "0.5", "0.08", "0.08")


def test_a_naive_asof_is_refused() -> None:
    """Every instant in this system is UTC."""
    with pytest.raises(InvariantViolationError):
        SegmentedBook(
            segments=(
                segment("tech", "0.50", "0.50", "0.08", "0.08"),
                segment("staples", "0.50", "0.50", "0.01", "0.01"),
            ),
            basis=BASIS,
            asof=AT.replace(tzinfo=None),
        )


def test_the_panel_carries_a_blind_spot_on_every_figure() -> None:
    """`skill.md` §13, and the benchmark named on the allocation row."""
    metrics = brinson_attribution(book()).panel()

    assert {metric.name for metric in metrics} == {
        "brinson-allocation",
        "brinson-selection",
        "brinson-interaction",
        "brinson-active-return",
    }
    for metric in metrics:
        assert metric.blind_spot.strip()
    allocation = next(m for m in metrics if m.name == "brinson-allocation")
    assert BASIS in allocation.blind_spot


def test_the_panel_reports_the_computed_values() -> None:
    """The rendering path carries the numbers, it does not re-derive them."""
    result = brinson_attribution(book())
    metrics = {metric.name: metric.value for metric in result.panel()}

    assert metrics["brinson-allocation"] == result.allocation
    assert metrics["brinson-selection"] == result.selection
    assert metrics["brinson-interaction"] == result.interaction
    assert metrics["brinson-active-return"] == result.active_return


def test_interaction_is_a_field_of_its_own_and_not_folded_into_selection() -> None:
    """Structural, not tested-for: there is no way to ask for the folded form.

    Folding interaction into selection is the common silent choice and it
    flatters selection whenever over-weighting and out-performing coincide. The
    type has no such field and no such method, so a caller who wants it has to
    add the two together in the open.
    """
    names = set(BrinsonAttribution.__dataclass_fields__)
    methods = {
        name
        for name, _ in inspect.getmembers(BrinsonAttribution, inspect.isfunction)
        if not name.startswith("_")
    }

    assert "interaction" in names
    assert not {name for name in names | methods if "combined" in name}
    assert not {name for name in names | methods if "folded" in name}
