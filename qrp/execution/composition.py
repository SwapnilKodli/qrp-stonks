"""The decision path, composed: signal -> weights -> size -> Risk -> order.

Every piece of this has existed since P6.1b and none of them had ever run
together. `skill.md` §16 makes one execution abstraction shared by backtest,
paper and live the single most effective defence against research-to-production
skew, and P8.1c proved the four domain objects are shared. **This is the first
time they are composed**, and composing them is also the highest-value
integration test the platform can have.

Why it lives in ``qrp.execution``
----------------------------------

`architecture.md` §3.1 declares no composition package, so this goes in the
lowest existing layer that can see everything the path needs. ``execution`` sits
directly above ``strategies | portfolio | risk`` in `.importlinter` contract 2,
so it reaches all three, and it owns the order lifecycle the path ends in.

**The port-parameterisation is enforced by that placement, not by a convention.**
Contract 2 puts ``execution`` *below* ``backtesting``, so nothing here can import
:class:`~qrp.backtesting.execution.SimulatedBroker`, ``MarketSnapshot``,
``ReferenceRun`` or any other backtest type — the names do not exist in this
package's reach. A composition written for the backtest would fail
``lint-imports`` before it failed a test. P10 and P11 supply a different
:class:`~qrp.core.ports.trading.ExecutionPort` and change nothing else.

``tests/architecture/test_composition_is_port_parameterised.py`` probes that
anyway, on a planted violation, because a contract nobody has seen refuse
anything is a contract nobody knows works.

The bridge this layer exists to make
--------------------------------------

:class:`~qrp.core.sizing.RelativeAllocation`'s own docstring names the gap:
``TargetWeights`` lives in ``qrp.portfolio``, contract 2 makes ``strategies |
portfolio | risk`` independent siblings, and neither imports the other — so the
payload crossing the boundary is kernel-resident and *somebody above both* has
to carry it across. That somebody is this module, and it is the only conversion
it performs.

The float-to-decimal step is stated because it is real: ``Weights`` carries
``float`` values because HRP is computed in NumPy, and ``RelativeAllocation``
requires exact decimals. The conversion goes through ``Decimal(str(value))``, the
idiom P8.1b's cost model and P7.1a's EVT fit both use at the same boundary.

Knowability is a chain, and this is where it closes
-----------------------------------------------------

feature → signal → target weight → size → **price** → order. Every link takes
the **maximum** over its inputs, each enforced by the type that owns it:
:func:`~qrp.strategies.signals.signal_available_ts`,
:meth:`~qrp.portfolio.weights.TargetWeights.from_signals`,
:class:`~qrp.core.sizing.SizedAllocation`. This module adds the last link — the
reference price a quantity is computed from is an input like any other — and
asserts the whole chain never claims to have been actionable before its inputs
existed.

What this module does not do
-----------------------------

**It does not produce fills, and it does not price them.** The
:class:`~qrp.core.ports.trading.ExecutionPort` contract ends at an
acknowledgement; execution reports arrive from wherever the port came from and
are applied through :meth:`DecisionPipeline.apply_execution_report`. Pricing a
fill is P8.1b's cost model, which lives in ``qrp.backtesting`` and is
deliberately out of reach — a backtest wires the two together, and so will paper
and live.

**It computes no statistic, no weight and no risk figure.** HRP is
``qrp.portfolio``'s, sizing is ``qrp.risk.sizing``'s, the veto is the Risk
Engine's, and the order lifecycle is :mod:`qrp.execution.manager`'s. This module
calls them in order and carries the result forward.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import Instrument
from qrp.core.money import Money
from qrp.core.order import (
    Order,
    OrderIdentity,
    OrderSide,
    OrderState,
    OrderType,
    TimeInForce,
    derive_client_order_id,
)
from qrp.core.ports._payloads import PortfolioState
from qrp.core.ports.trading import (
    ExecutionPort,
    RiskDecision,
    RiskPort,
    RiskVerdict,
)
from qrp.core.sizing import RelativeAllocation, VolatilityForecast
from qrp.execution.journal import Journal
from qrp.execution.manager import OrderManager, Placement
from qrp.portfolio.weights import TargetWeights
from qrp.risk.engine import RiskEngine
from qrp.risk.limits import ControlStage
from qrp.risk.port import RiskEngineGate
from qrp.risk.sizing import SizedAllocation, SizedPosition, SizingPolicy, size
from qrp.strategies.signals import Signal

#: Separator for the canonical trace. A character that cannot occur in a rendered
#: field, so two different rows cannot collapse to one line.
_FIELD_SEPARATOR: Final = "\x1f"

#: The canonical trace's version. Bumped when the **shape** changes, so a reader
#: can tell a shape change from a value change — the discipline P8.1d's
#: ``CANONICAL_VERSION`` records.
TRACE_VERSION: Final = 1


@dataclass(frozen=True, slots=True)
class ReferencePrice:
    """The price a position's quantity is computed from, with its knowability.

    A price is an input to the decision like any other, so it carries an
    ``available_ts`` and joins the knowability chain. A quantity computed from a
    price that was not yet knowable is a look-ahead that no earlier link would
    have caught, because no earlier link sees a price.

    Attributes:
        instrument: The instrument, carrying its lot size.
        price: What one unit costs. Strictly positive.
        available_ts: When the platform could first have known this price.

    Raises:
        InvariantViolationError: If the price is not strictly positive or the
            timestamp is not UTC.
    """

    instrument: Instrument
    price: Money
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the quote.

        Raises:
            InvariantViolationError: If the price is not strictly positive.
        """
        if self.price.amount <= 0:
            raise InvariantViolationError(
                f"the reference price for {self.instrument.figi} is "
                f"{self.price}. Quantity is capital over price, so a "
                f"non-positive one is a division by zero or a negative position "
                f"nobody asked for."
            )
        require_utc(self.available_ts, "available_ts")


@dataclass(frozen=True, slots=True)
class DecisionInputs:
    """Everything one decision cycle consumes.

    Attributes:
        signals: What the strategies emitted. Non-empty: an allocation
            attributed to no signal has no knowability to inherit.
        weights: The relative risk allocation ``qrp.portfolio`` produced.
        prices: One :class:`ReferencePrice` per instrument in the allocation.
        edges: The full-Kelly edge estimate per instrument, as
            :func:`~qrp.risk.sizing.size` requires.
        forecast: The volatility forecast.
        policy: The configured sizing operating values.
        capital: The capital base positions are fractions of.
        asof: The decision instant. ``asof ≡ decision_ts``.
        strategy_id: Which strategy the orders are attributed to. Part of the
            deterministic client order id.

    Raises:
        InvariantViolationError: If there are no signals, if an instrument in the
            allocation has no price, or if the capital base is not positive.
    """

    signals: tuple[Signal, ...]
    weights: TargetWeights
    prices: Mapping[str, ReferencePrice]
    edges: Mapping[str, Decimal]
    forecast: VolatilityForecast
    policy: SizingPolicy
    capital: Money
    asof: Timestamp
    strategy_id: str

    def __post_init__(self) -> None:
        """Validate the cycle's inputs.

        Raises:
            InvariantViolationError: If a required input is absent.
        """
        require_utc(self.asof, "asof")
        if not self.signals:
            raise InvariantViolationError(
                "a decision cycle needs at least one signal. An allocation "
                "attributed to no signal has no knowability to inherit, and "
                "defaulting it to asof would assert the decision was actionable "
                "at the decision instant with no evidence that it was."
            )
        if self.capital.amount <= 0:
            raise InvariantViolationError(
                f"the capital base must be strictly positive; got "
                f"{self.capital}. Every position is a fraction of it."
            )
        unpriced = sorted(set(self.weights.weights.assets) - set(self.prices))
        if unpriced:
            raise InvariantViolationError(
                f"these instruments are allocated to and unpriced: {unpriced}. "
                f"A quantity is capital times fraction over price, so an "
                f"unpriced instrument cannot be turned into an order -- and "
                f"substituting any other price would be inventing one."
            )
        if not self.strategy_id.strip():
            raise InvariantViolationError(
                "a decision cycle needs a strategy identifier. It is part of the "
                "deterministic client order id, so two strategies proposing the "
                "same trade would otherwise mint the same idempotency key and "
                "one of them would silently never reach a venue."
            )


@dataclass(frozen=True, slots=True)
class DecisionOutcome:
    """One cycle's trace, from signal to order.

    Attributes:
        asof: The decision instant.
        available_ts: The **maximum** over every input's knowability — the last
            link in the chain feature -> signal -> weight -> size -> price.
        target: The allocation bound to its signals.
        sized: The capital at risk per instrument, with each cap binding.
        verdict: The Risk Engine's ruling on the batch.
        placements: One per order, in instrument order.

    Raises:
        InvariantViolationError: If the outcome claims to predate its inputs.
    """

    asof: Timestamp
    available_ts: Timestamp
    target: TargetWeights
    sized: SizedAllocation
    verdict: RiskDecision
    placements: tuple[Placement, ...]

    def __post_init__(self) -> None:
        """Close the knowability chain.

        Raises:
            InvariantViolationError: If ``available_ts`` is after ``asof``.
        """
        require_utc(self.asof, "asof")
        require_utc(self.available_ts, "available_ts")
        if self.available_ts > self.asof:
            raise InvariantViolationError(
                f"the composed decision became actionable at "
                f"{self.available_ts.isoformat()}, after the instant it was "
                f"computed for, {self.asof.isoformat()}. Every link in the chain "
                f"feature -> signal -> target weight -> size -> price takes the "
                f"maximum over its inputs, so this means one of them was not "
                f"knowable at the decision instant."
            )

    @property
    def orders_submitted(self) -> tuple[Placement, ...]:
        """Return the placements that reached the venue.

        Returns:
            The submitted placements, in instrument order.
        """
        return tuple(
            placement
            for placement in self.placements
            if placement.order.state is OrderState.SUBMITTED
        )

    @property
    def orders_vetoed(self) -> tuple[Placement, ...]:
        """Return the placements Risk refused.

        Returns:
            The vetoed placements, in instrument order.
        """
        return tuple(
            placement
            for placement in self.placements
            if placement.order.state is OrderState.VETOED
        )


class CycleRiskPort:
    """A :class:`~qrp.core.ports.trading.RiskPort` bound to one cycle's proposal.

    **This exists because of a real shape mismatch, and it is worth stating.**
    ``RiskPort.evaluate`` receives the *orders* and the *book*, while the Risk
    Engine rules on a :class:`~qrp.risk.sizing.SizedAllocation` — and
    :class:`~qrp.risk.port.RiskEngineGate` binds that allocation at construction.
    A new gate is therefore needed per cycle, but :class:`OrderManager` takes its
    risk port once, at construction, and holding one manager for the pipeline's
    lifetime is what makes idempotency span cycles rather than resetting with
    each one.

    So the port is constructed once and **rebound** per cycle, inside
    :meth:`DecisionPipeline.run`, single-threaded, before any order is placed.

    **It refuses to evaluate when nothing is bound.** A call outside a cycle
    would otherwise have to return something, and the only two options are a
    veto nobody asked for or an approval nobody computed. `skill.md` §10 makes
    the veto a power over every other module; a port that could answer without a
    proposal is a veto answering about a book it has not seen.
    """

    __slots__ = ("_engine", "_proposal", "_stage")

    def __init__(self, engine: RiskEngine, stage: ControlStage) -> None:
        """Build a port over one Risk Engine.

        Args:
            engine: The one Risk Engine. Imported, never mirrored.
            stage: Which `architecture.md` §9.2 column to evaluate. Explicit
                rather than defaulted: a control's applicability is declared per
                stage and a silent default would pick one.
        """
        self._engine = engine
        self._stage = stage
        self._proposal: SizedAllocation | None = None

    def bind(self, proposal: SizedAllocation) -> None:
        """Bind this cycle's sized allocation.

        Args:
            proposal: What the orders about to be placed implement.
        """
        self._proposal = proposal

    def release(self) -> None:
        """Unbind, so a call outside a cycle is refused rather than answered."""
        self._proposal = None

    def evaluate(
        self, proposed: tuple[Order, ...], portfolio: PortfolioState
    ) -> RiskDecision:
        """Rule on a batch of proposed orders against this cycle's proposal.

        Args:
            proposed: The orders awaiting approval.
            portfolio: The observed book.

        Returns:
            An approval or a veto, from the one Risk Engine.

        Raises:
            InvariantViolationError: If no proposal is bound.
        """
        if self._proposal is None:
            raise InvariantViolationError(
                "the risk port was asked to rule with no sized allocation bound. "
                "That happens only outside a decision cycle, and there is no "
                "honest answer: approving would approve a book nobody sized, and "
                "vetoing would refuse orders nobody proposed. skill.md 10 makes "
                "the veto a power over every other module, which means it has to "
                "be answering about something."
            )
        return RiskEngineGate(
            engine=self._engine, proposal=self._proposal, stage=self._stage
        ).evaluate(proposed, portfolio)


def as_risk_port(port: CycleRiskPort) -> RiskPort:
    """Return the cycle port as the protocol it satisfies.

    **This is where the conformance is checked.** ``RiskPort`` is a structural
    Protocol, so nothing verifies that :class:`CycleRiskPort` satisfies it until
    something asks for the narrower type — and ``mypy --strict`` fails here if
    the signature ever drifts. P8.1c's
    :func:`~qrp.backtesting.execution.as_execution_port` exists for the same
    reason and this reuses the idiom.

    It also makes the reference to ``RiskPort`` **executable code** rather than a
    docstring, which is what the standing no-order-bypasses-Risk guard requires
    of any module in this package that reaches ``ExecutionPort``. That guard is
    satisfied here on its own terms rather than by an exemption.

    Args:
        port: The per-cycle risk port.

    Returns:
        The same object, typed as the port.
    """
    return port


class DecisionPipeline:
    """Runs one decision cycle end to end, through whatever port it was given.

    Attributes:
        manager: The order runtime. Held for the pipeline's lifetime so
            idempotency spans cycles rather than resetting with each one.
        risk: The per-cycle risk port.
    """

    __slots__ = ("manager", "risk")

    def __init__(
        self,
        execution: ExecutionPort,
        engine: RiskEngine,
        stage: ControlStage,
        journal: Journal | None = None,
    ) -> None:
        """Wire a pipeline around one execution port and one Risk Engine.

        Args:
            execution: The single execution abstraction — identical in backtest,
                paper and live. This module cannot tell which it holds, and
                contract 2 makes that structural rather than aspirational.
            engine: The independent Risk Engine.
            stage: Which control stage orders are ruled on. Orders are ruled
                **pre-trade** by the runtime; the field is explicit.
            journal: Where the runtime records. Defaults to in-memory via
                :class:`~qrp.execution.manager.OrderManager`, which is correct
                for a backtest and wrong for anything that must survive a crash.
        """
        self.risk = CycleRiskPort(engine=engine, stage=stage)
        self.manager = OrderManager(
            execution=execution, risk=as_risk_port(self.risk), journal=journal
        )

    def run(self, inputs: DecisionInputs, book: PortfolioState) -> DecisionOutcome:
        """Drive one cycle: weights -> size -> Risk -> orders.

        Args:
            inputs: Everything the cycle consumes.
            book: The observed portfolio the veto rules against.

        Returns:
            The trace, whether the orders were submitted or refused.

        Raises:
            InvariantViolationError: If any link in the knowability chain claims
                to predate its inputs, or if an input is missing.
        """
        latest_signal = max(signal.available_ts for signal in inputs.signals)
        if latest_signal > inputs.weights.available_ts:
            raise InvariantViolationError(
                f"a signal became actionable at {latest_signal.isoformat()}, "
                f"after the allocation that rests on it "
                f"({inputs.weights.available_ts.isoformat()}). "
                f"TargetWeights.from_signals takes the MAXIMUM over its "
                f"signals, so an allocation earlier than one of them was not "
                f"built from them."
            )
        allocation = to_relative_allocation(inputs.weights)
        sized = size(allocation, inputs.edges, inputs.forecast, inputs.policy)
        available = max(
            (
                sized.available_ts,
                *(quote.available_ts for quote in inputs.prices.values()),
            )
        )
        quantities = {
            position.instrument: self._quantity(inputs, position)
            for position in sized.positions
        }
        self.risk.bind(sized)
        try:
            placements = tuple(
                self._place(inputs, position, quantities[position.instrument], book)
                for position in sorted(
                    sized.positions, key=lambda item: item.instrument
                )
                if quantities[position.instrument] > 0
            )
        finally:
            self.risk.release()
        return DecisionOutcome(
            asof=inputs.asof,
            available_ts=available,
            target=inputs.weights,
            sized=sized,
            verdict=_consolidated(placements),
            placements=placements,
        )

    def apply_execution_report(self, client_order_id: str, quantity: Decimal) -> None:
        """Apply one fill, from wherever the port's fills come from.

        The composition does not produce fills and does not price them: the
        :class:`~qrp.core.ports.trading.ExecutionPort` contract ends at an
        acknowledgement, and pricing is P8.1b's cost model in ``qrp.backtesting``
        — deliberately out of this package's reach.

        Args:
            client_order_id: Which order.
            quantity: The executed quantity.
        """
        managed = self.manager.orders.get(client_order_id)
        if managed is None:
            raise InvariantViolationError(
                f"this pipeline has no record of order {client_order_id}. An "
                f"execution report for an unknown order is either an orphan "
                f"from a previous process or a message for somebody else's "
                f"book, and it is never something to apply on the assumption "
                f"that it belongs here."
            )
        if managed.state is OrderState.SUBMITTED:
            self.manager.acknowledge(client_order_id)
        self.manager.record_fill(client_order_id, quantity)

    def _place(
        self,
        inputs: DecisionInputs,
        position: SizedPosition,
        quantity: Decimal,
        book: PortfolioState,
    ) -> Placement:
        """Turn one sized position into an order and place it.

        Args:
            inputs: The cycle's inputs.
            position: The sized position.
            quantity: The whole-lot quantity, already computed.
            book: The observed portfolio.

        Returns:
            The placement.
        """
        quote = inputs.prices[position.instrument]
        identity = OrderIdentity(
            strategy_id=inputs.strategy_id,
            instrument_figi=quote.instrument.figi,
            side=OrderSide.BUY,
            quantity=quantity,
            order_type=OrderType.MARKET,
            limit_price=None,
            decision_ts=inputs.asof,
            sequence=0,
        )
        order = Order(
            client_order_id=derive_client_order_id(identity),
            instrument=quote.instrument,
            side=identity.side,
            quantity=identity.quantity,
            order_type=identity.order_type,
            time_in_force=TimeInForce.DAY,
        )
        return self.manager.place(order, book)

    def _quantity(self, inputs: DecisionInputs, position: SizedPosition) -> Decimal:
        """Return the whole-lot quantity a sized fraction buys.

        Rounded **down** to the instrument's lot size. Rounding up would size a
        position above the fraction the cap permitted, and the cap is
        `skill.md` §9's hard constraint rather than a target.

        Args:
            inputs: The cycle's inputs, for the capital base.
            position: The sized position.

        Returns:
            The quantity, a whole multiple of the lot size.

        Raises:
            InvariantViolationError: If the price is in a different currency from
                the capital base.
        """
        quote = inputs.prices[position.instrument]
        if quote.price.currency is not inputs.capital.currency:
            raise InvariantViolationError(
                f"{position.instrument} is priced in "
                f"{quote.price.currency.value} against a capital base in "
                f"{inputs.capital.currency.value}. Converting silently would "
                f"fold an exchange rate into a position size."
            )
        notional = inputs.capital.amount * position.fraction
        lots = (notional / quote.price.amount) / quote.instrument.lot_size
        return lots.to_integral_value(rounding=ROUND_FLOOR) * (
            quote.instrument.lot_size
        )


def to_relative_allocation(target: TargetWeights) -> RelativeAllocation:
    """Carry ``qrp.portfolio``'s allocation across to ``qrp.risk``'s payload.

    **The one conversion this module performs.**
    :class:`~qrp.core.sizing.RelativeAllocation` records why it exists: contract
    2 makes ``strategies | portfolio | risk`` independent siblings, so the
    payload crossing that boundary is kernel-resident and somebody above both has
    to carry it. Nothing is recomputed — no covariance, no HRP, no re-weighting.

    ``Weights`` carries ``float`` because HRP is computed in NumPy;
    ``RelativeAllocation`` requires exact decimals. The conversion goes through
    ``Decimal(str(value))``, which is the idiom P8.1b's cost model and P7.1a's
    EVT fit both use at the same boundary — ``Decimal(float)`` would carry the
    binary representation's full error into an exact type and make it look exact.

    Args:
        target: The allocation, bound to the signals that produced it.

    Returns:
        The kernel-resident payload, with the same knowability.

    Raises:
        InvariantViolationError: If a weight is not strictly positive.
            :class:`~qrp.core.sizing.RelativeAllocation` refuses those, and the
            refusal is left there rather than duplicated here.
    """
    return RelativeAllocation(
        weights={
            asset: Decimal(str(value))
            for asset, value in zip(
                target.weights.assets, target.weights.values, strict=True
            )
            if value > 0
        },
        asof=target.asof,
        available_ts=target.available_ts,
    )


def _consolidated(placements: Sequence[Placement]) -> RiskDecision:
    """Return the cycle's overall ruling.

    Args:
        placements: What happened to each order.

    Returns:
        A veto carrying every reason if any order was refused, else an approval.

    Raises:
        InvariantViolationError: If no orders were placed. A cycle that placed
            nothing has no verdict, and reporting an approval would read as "the
            veto looked and was content" when it never looked at all.
    """
    if not placements:
        raise InvariantViolationError(
            "the cycle placed no orders, so there is no risk verdict to report. "
            "An approval here would read as 'the veto looked and was content' "
            "when nothing was presented to it -- the vacuous pass this "
            "repository has shipped before."
        )
    reasons = tuple(
        reason for placement in placements for reason in placement.veto_reasons
    )
    if reasons:
        return RiskDecision(verdict=RiskVerdict.VETOED, reasons=reasons)
    return RiskDecision(verdict=RiskVerdict.APPROVED)


def canonical(outcome: DecisionOutcome) -> str:
    """Render a cycle's trace in a form two processes must agree on.

    Every ordering derives from **sorted content**, never from iteration order.
    P8.1d's lesson applies unchanged: CPython randomises ``str`` hashing per
    process, so any output ordered by set or dict iteration is stable within a
    run and unstable between runs.

    Args:
        outcome: The cycle's trace.

    Returns:
        One line per field, newline-terminated.
    """
    lines = [
        f"trace_version{_FIELD_SEPARATOR}{TRACE_VERSION}",
        f"asof{_FIELD_SEPARATOR}{outcome.asof.isoformat()}",
        f"available_ts{_FIELD_SEPARATOR}{outcome.available_ts.isoformat()}",
        f"verdict{_FIELD_SEPARATOR}{outcome.verdict.verdict.value}",
    ]
    lines.extend(
        f"reason{_FIELD_SEPARATOR}{reason}"
        for reason in sorted(outcome.verdict.reasons)
    )
    for position in sorted(outcome.sized.positions, key=lambda item: item.instrument):
        lines.append(
            _FIELD_SEPARATOR.join(
                (
                    "sized",
                    position.instrument,
                    str(position.fraction),
                    str(position.uncapped_fraction),
                    str(position.cap_bound),
                )
            )
        )
    for placement in sorted(
        outcome.placements, key=lambda item: item.order.client_order_id
    ):
        lines.append(
            _FIELD_SEPARATOR.join(
                (
                    "order",
                    placement.order.client_order_id,
                    placement.order.order.instrument.figi,
                    str(placement.order.order.quantity),
                    placement.order.state.value,
                    str(placement.was_duplicate),
                )
            )
        )
    return "\n".join(lines) + "\n"


def digest(outcome: DecisionOutcome) -> str:
    """Return a cycle's content hash.

    Args:
        outcome: The cycle's trace.

    Returns:
        A hexadecimal SHA-256 of :func:`canonical`. Not the built-in ``hash``,
        whose string seed is randomised per process.
    """
    return hashlib.sha256(canonical(outcome).encode("utf-8")).hexdigest()
