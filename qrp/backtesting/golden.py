"""The locked reference backtest, and the tier that is allowed to decide.

`architecture.md` §12.2 requires *"a locked reference backtest whose net EV / DSR
/ PBO must reproduce **bit-for-bit**; any drift fails CI."* `skill.md` §17: a
backtest run twice must be bit-identical.

**No tolerance band.** A golden master with one is a golden master that agrees
with a range of answers, which is not a reference.

Reproduction across *processes*, not merely across calls
--------------------------------------------------------

This is the requirement most easily got wrong, and P8.1a and P8.1c did not meet
it: both hashed repeated replays **inside one process**. That is necessary and
not sufficient. CPython randomises ``str`` hashing per process, so any output
whose ordering derives from set or dict iteration over string keys is *stable
within a run and unstable across runs*. A master pinned under one
``PYTHONHASHSEED`` and verified under the same one is a test that cannot fail.

So :func:`canonical` derives every ordering from **sorted content**, never from
iteration order, and ``scripts/check_golden_master.py`` verifies across separate
subprocesses under several seeds. Pinning ``PYTHONHASHSEED`` to make a hash
stable would hide the dependency rather than remove it.

What the hash covers, and what it does not
------------------------------------------

**Covers:** the Rust event engine's delivery order and clock, the full nine-component
cost decomposition, and the fill model including its content-derived draw — so a
change in any of the three moves the hash.

**Does not cover, in this module:** the DSR and PBO `architecture.md` §12.2 also
requires. They are not absent from the reference — P8.3b added them — but they
**cannot live here**: contract 2 places ``optimization`` above ``backtesting``,
so this module may not import the layer that owns them. The composed form is
:func:`qrp.optimization.reference.extended_canonical`, which opens with
:func:`canonical` unchanged and appends a versioned statistics block, and it is
what ``scripts/check_golden_master.py`` hashes.

Neither form covers a change in CPython's ``decimal`` context defaults, which
would move every figure at once and is not something this repository can pin.

δ = 1/2 only
------------

P8.1b established that only the exact branch is golden-master-safe: at δ = 1/2 the
cost model reaches ``Decimal.sqrt``, which the General Decimal Arithmetic
specification requires to be correctly rounded, while any other exponent reaches
``Decimal.__pow__``, which it permits to be one ulp off. :func:`digest` **refuses**
a run whose cost path is marked inexact rather than pinning a number that may not
reproduce.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Final

from qrp._event_engine import EventEngine
from qrp.backtesting.costs import CostModel, CostSchedule, Side, TradeCost
from qrp.backtesting.fills import (
    BookDepth,
    FillPolicy,
    Latency,
    QueuePosition,
    SimulatedFill,
    simulate_fill,
)
from qrp.backtesting.impact import (
    LinearPermanentImpact,
    SquareRootImpact,
    TemporaryImpactExponent,
)
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency, Money
from qrp.core.order import ClientOrderId, Order, OrderSide, OrderType, TimeInForce

#: Separator for the canonical form. A character that cannot occur in a decimal
#: or an identifier, so two different rows cannot collapse to one line.
_FIELD_SEPARATOR: Final = "\x1f"

#: The canonical form's version. Bumped only when the *shape* of the record
#: changes, so a reader can tell a shape change from a value change.
CANONICAL_VERSION: Final = 1


@dataclass(frozen=True, slots=True)
class ReferenceEvent:
    """One event of the committed fixture stream.

    Attributes:
        event_ts: When it occurred, nanoseconds since epoch.
        available_ts: When it could first have been known.
        kind: Stable event name.
        instrument: The instrument traded.
        price: Decision price, as an exact decimal string.
        quantity: Order size.
        side: Buy or sell.
        depth: Quantity available at the touch.
        queue_ahead: Quantity resting ahead.
        volatility: σ over the horizon, as an exact decimal string.
        market_volume: V over the same horizon.
        financed_days: Financing period.
    """

    event_ts: int
    available_ts: int
    kind: str
    instrument: str
    price: str
    quantity: str
    side: str
    depth: str
    queue_ahead: str
    volatility: str
    market_volume: str
    financed_days: str


@dataclass(frozen=True, slots=True)
class ReferenceRun:
    """The **event-driven tier's** result — the only tier permitted to decide.

    `architecture.md` §8.1: the event-driven engine is *"the only engine whose
    results feed DSR/PBO gates"*. This type is what that sentence is about, and
    :class:`~qrp.backtesting.screen.ScreenResult` is deliberately **not** it and
    shares no base with it, so the two cannot be passed to the same function.

    Attributes:
        events_delivered: How many events the engine delivered.
        rows: One priced, filled row per event, in delivery order.
        golden_master_safe: Whether every cost on this run took the exact
            δ = 1/2 branch. A run with this unset may not be pinned.
    """

    events_delivered: int
    rows: tuple[ReferenceRow, ...]
    golden_master_safe: bool


@dataclass(frozen=True, slots=True)
class ReferenceRow:
    """One event's outcome: its delivery, its fill and its cost.

    Attributes:
        delivery_sequence: Position in the delivered stream.
        event_ts: Event time.
        instrument: The instrument.
        filled: Quantity filled.
        residual: Quantity left unfilled.
        filled_at: The latency-shifted fill instant.
        costs: The nine cost components, by name, as exact decimal strings.
        total_cost: Their sum, as an exact decimal string.
    """

    delivery_sequence: int
    event_ts: int
    instrument: str
    filled: str
    residual: str
    filled_at: int
    costs: Mapping[str, str]
    total_cost: str


def load_events(path: Path) -> tuple[ReferenceEvent, ...]:
    """Load the committed fixture stream.

    Args:
        path: The fixture file.

    Returns:
        The events, in the order the file lists them. **That order is not the
        delivery order** — the engine imposes its own, content-derived one — so
        reordering the file is a no-op the hash must survive.

    Raises:
        InvariantViolationError: If the file holds no events. A golden master
            over an empty run is a green light over an empty room.
    """
    payload = json.loads(path.read_text(encoding="utf-8"))
    events = tuple(ReferenceEvent(**row) for row in payload["events"])
    if not events:
        raise InvariantViolationError(
            f"{path} declares no events. A golden master over an empty run "
            f"reproduces perfectly and proves nothing."
        )
    return events


def reference_cost_model(exponent: Decimal = Decimal("0.5")) -> CostModel:
    """Build the reference cost model.

    Args:
        exponent: The temporary-impact exponent. **Defaults to δ = 1/2**, the
            only value whose arithmetic is correctly rounded; it is a parameter
            solely so a test can demonstrate that :func:`digest` refuses the
            inexact branch.

    Returns:
        The cost model.
    """
    return CostModel(
        temporary=SquareRootImpact(
            coefficient=Decimal("1"), exponent=TemporaryImpactExponent(exponent)
        ),
        permanent=LinearPermanentImpact(coefficient=Decimal("0.1")),
        schedule=CostSchedule(
            half_spread=Decimal("0.0005"),
            commission_rate=Decimal("0.0002"),
            exchange_fee_rate=Decimal("0.00003"),
            regulatory_fee_rate=Decimal("0.0000229"),
            tax_rate=Decimal("0.005"),
            tax_on_sells_only=False,
            financing_rate_annual=Decimal("0.05"),
            slippage_rate=Decimal("0.0001"),
        ),
    )


def reference_fill_policy() -> FillPolicy:
    """Build the reference fill policy.

    Returns:
        A policy that fills what the depth allows, capped at half of it.
    """
    return FillPolicy(
        latency=Latency(nanoseconds=250_000),
        marketable_fill_probability=Decimal("0.85"),
        participation_cap=Decimal("0.5"),
    )


def run_reference(
    events: Sequence[ReferenceEvent],
    model: CostModel | None = None,
    policy: FillPolicy | None = None,
) -> ReferenceRun:
    """Replay the fixture stream through engine, fills and costs.

    Every event is submitted to the Rust event engine, delivered in its
    content-derived order, filled against the supplied depth and priced through
    the full nine-component cost model. A change in **any** of the three moves
    the resulting hash, which is what makes this a reference rather than a
    smoke test.

    Args:
        events: The fixture stream. Submission order is irrelevant.
        model: The cost model. Defaults to the reference one.
        policy: The fill policy. Defaults to the reference one.

    Returns:
        The run.
    """
    costs = model if model is not None else reference_cost_model()
    fills = policy if policy is not None else reference_fill_policy()
    engine = EventEngine()
    by_payload = {_payload(event): event for event in events}
    for event in events:
        engine.submit(event.event_ts, event.available_ts, event.kind, _payload(event))

    rows: list[ReferenceRow] = []
    for delivered in engine:
        event = by_payload[delivered.payload]
        order = _order(event, delivered.delivery_sequence)
        fill = simulate_fill(
            order,
            BookDepth(
                price=Money.of(event.price, Currency("USD")),
                available=Decimal(event.depth),
            ),
            QueuePosition(Decimal(event.queue_ahead)),
            fills,
            delivered.event_ts,
        )
        cost = costs.evaluate(
            price=Money.of(event.price, Currency("USD")),
            quantity=Decimal(event.quantity),
            side=Side(event.side),
            volatility=Decimal(event.volatility),
            market_volume=Decimal(event.market_volume),
            financed_days=Decimal(event.financed_days),
        )
        rows.append(_row(delivered.delivery_sequence, event, fill, cost))

    return ReferenceRun(
        events_delivered=len(rows),
        rows=tuple(rows),
        golden_master_safe=costs.is_golden_master_safe,
    )


def _payload(event: ReferenceEvent) -> str:
    """Return the engine payload identifying one fixture event.

    The engine transports an opaque string, so the payload has to carry enough
    to recover the event on delivery. It is built from the fields that
    distinguish one event from another; two fixture rows identical in all of
    them are interchangeable by construction.

    Args:
        event: The fixture event.

    Returns:
        The payload.
    """
    return _FIELD_SEPARATOR.join(
        (event.instrument, event.side, event.quantity, event.price, str(event.event_ts))
    )


def _order(event: ReferenceEvent, sequence: int) -> Order:
    """Build the order one fixture event implies.

    Args:
        event: The fixture event.
        sequence: Delivery position, folded into the idempotency key so two
            events on one instrument do not collide.

    Returns:
        The order.
    """
    return Order(
        client_order_id=ClientOrderId(
            f"{event.instrument}-{sequence:04d}".ljust(64, "0")
        ),
        instrument=Instrument(
            figi=InstrumentId(f"BBG{event.instrument:0>9}"[:12]),
            symbol=event.instrument,
            asset_class=AssetClass.EQUITY,
            currency=Currency("USD"),
            tick_size=Decimal("0.01"),
            lot_size=Decimal(1),
        ),
        side=OrderSide(event.side),
        quantity=Decimal(event.quantity),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
    )


def _row(
    sequence: int, event: ReferenceEvent, fill: SimulatedFill, cost: TradeCost
) -> ReferenceRow:
    """Assemble one output row.

    Args:
        sequence: Delivery position.
        event: The fixture event.
        fill: Its simulated fill.
        cost: Its decomposed cost.

    Returns:
        The row.
    """
    return ReferenceRow(
        delivery_sequence=sequence,
        event_ts=event.event_ts,
        instrument=event.instrument,
        filled=str(fill.quantity),
        residual=str(fill.residual),
        filled_at=fill.filled_at,
        costs={name: str(value.amount) for name, value in cost.named_components()},
        total_cost=str(cost.total.amount),
    )


def canonical(run: ReferenceRun) -> str:
    """Render a run as deterministic text.

    **Every ordering here is derived from sorted content or from an integer
    sequence, never from set or dict iteration.** That is what makes the digest
    reproduce across processes: CPython randomises ``str`` hashing per process,
    so a line built by iterating a ``dict`` of string keys would be stable within
    a run and unstable between runs.

    Args:
        run: The run to render.

    Returns:
        One line per row, plus a header, newline-terminated.
    """
    lines = [
        f"canonical_version{_FIELD_SEPARATOR}{CANONICAL_VERSION}",
        f"events_delivered{_FIELD_SEPARATOR}{run.events_delivered}",
    ]
    for row in sorted(run.rows, key=lambda item: item.delivery_sequence):
        fields = [
            str(row.delivery_sequence),
            str(row.event_ts),
            row.instrument,
            row.filled,
            row.residual,
            str(row.filled_at),
            row.total_cost,
        ]
        # `sorted` on the component names, not `.items()` order: the mapping is
        # built from a fixed tuple today, and a future change to a `dict`
        # comprehension over an unordered source would otherwise reintroduce the
        # per-process instability this whole module exists to exclude.
        fields.extend(f"{name}={row.costs[name]}" for name in sorted(row.costs))
        lines.append(_FIELD_SEPARATOR.join(fields))
    return "\n".join(lines) + "\n"


def digest(run: ReferenceRun) -> str:
    """Return the run's content hash.

    Args:
        run: The run to hash.

    Returns:
        A hexadecimal SHA-256 digest of :func:`canonical`.

    Raises:
        InvariantViolationError: If the run's cost path is **not**
            golden-master-safe. P8.1b established that only δ = 1/2 reaches
            ``Decimal.sqrt``, which the specification requires to be correctly
            rounded; any other exponent reaches ``Decimal.__pow__``, which it
            permits to be one ulp off. Pinning such a run would lock in a number
            that is not guaranteed to reproduce, and the drift would be blamed on
            whatever changed next.
    """
    if not run.golden_master_safe:
        raise InvariantViolationError(
            "refusing to hash a run whose cost path is not golden-master-safe. "
            "P8.1b: only the delta = 1/2 branch reaches Decimal.sqrt, which the "
            "General Decimal Arithmetic specification requires to be correctly "
            "rounded. Any other temporary-impact exponent reaches "
            "Decimal.__pow__, which the same specification permits to be one ulp "
            "off -- so the number pinned might not reproduce, and the drift "
            "would be blamed on whatever changed next."
        )
    return hashlib.sha256(canonical(run).encode("utf-8")).hexdigest()


def first_difference(expected: str, actual: str) -> str:
    """Return a readable account of where two canonical forms diverge.

    A hash comparison tells a reader that something changed. This tells them
    **what**, which is the difference between a gate they can act on and one
    they regenerate out of frustration.

    Args:
        expected: The committed canonical form.
        actual: The canonical form just produced.

    Returns:
        A human-readable diff, or a note that the two agree.
    """
    if expected == actual:
        return "no difference"
    expected_lines = expected.splitlines()
    actual_lines = actual.splitlines()
    report: list[str] = []
    if len(expected_lines) != len(actual_lines):
        shared = min(len(expected_lines), len(actual_lines))
        agree = all(
            expected_lines[index] == actual_lines[index] for index in range(shared)
        )
        report.append(
            f"  line count changed: the reference holds {len(expected_lines)} "
            f"lines and this run produced {len(actual_lines)}."
        )
        verdict = (
            "AGREE, so the change is an addition or removal at the end"
            if agree
            else "do NOT agree, so this is not only a length change"
        )
        report.append(f"  the first {shared} lines {verdict}.")
        report.append(
            "  Causes, in order of likelihood: the canonical form gained or lost "
            "a section (P8.3b appended the DSR/PBO statistics block, whose shape "
            "is versioned as statistics_version); an event was added, removed or "
            "is no longer delivered; a cost component was added or dropped."
        )
        if agree:
            longer = (
                actual_lines
                if len(actual_lines) > len(expected_lines)
                else expected_lines
            )
            side = "added" if len(actual_lines) > len(expected_lines) else "removed"
            for line in longer[shared:][:12]:
                report.append(f"    {side}: {line.replace(_FIELD_SEPARATOR, ' | ')}")
            return "\n".join(report)
        expected_lines = expected_lines[:shared]
        actual_lines = actual_lines[:shared]
    for index, (was, now) in enumerate(zip(expected_lines, actual_lines, strict=True)):
        if was == now:
            continue
        report.append(f"  line {index}:")
        for field, (old, new) in enumerate(
            zip(was.split(_FIELD_SEPARATOR), now.split(_FIELD_SEPARATOR), strict=False)
        ):
            if old != new:
                report.append(f"    field {field}: {old!r} -> {new!r}")
        if len(report) > 30:
            report.append("  ... further differences suppressed")
            break
    return "\n".join(report)


def require_event_driven(result: object) -> ReferenceRun:
    """Return the result if it came from the event-driven tier, else refuse.

    **The seam every future validation gate must pass through.**
    `architecture.md` §8.1: the event-driven engine is the only engine whose
    results feed DSR/PBO gates, and P8.3 builds the first of those gates. The
    annotation is ``object`` deliberately — a caller that has lost track of which
    tier produced a result is exactly the caller this needs to stop, and a
    narrower annotation would only stop the ones who already knew.

    Args:
        result: Something claiming to be a backtest result.

    Returns:
        The run, unchanged.

    Raises:
        InvariantViolationError: If it is not a :class:`ReferenceRun`. A
            :class:`~qrp.backtesting.screen.ScreenResult` is priced with a single
            blended rate that omits the square-root impact term, so it is
            systematically optimistic about size. Letting one reach a gate would
            give a cheap approximation the authority of an expensive measurement.
    """
    if not isinstance(result, ReferenceRun):
        raise InvariantViolationError(
            f"a validation gate may only read an event-driven result; got "
            f"{type(result).__name__}. ARCHITECTURE.md 8.1: the vectorized fast "
            f"screen is NEVER used for go/no-go, and the event-driven engine is "
            f"the only engine whose results feed DSR/PBO gates. The screen's "
            f"blended cost rate omits the square-root impact term, so it is "
            f"systematically optimistic about large orders -- reading it as a "
            f"decision gives a cheap approximation the authority of an expensive "
            f"measurement."
        )
    return result
