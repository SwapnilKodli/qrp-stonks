"""M-PAPER.1 U4 — one real order, at a venue this repository does not own.

**The milestone's deliverable, and the first order this platform has ever sent
anywhere real.** Everything else in M-PAPER.1 is scaffolding for this.

The signal is STATED, not researched
-------------------------------------

U3 is blocked — Alpaca's market data is governed by the NASDAQ OMX and NYSE
agreements, both **UNREAD** — so this run cannot take a signal from the venue's
data and does not pretend to. The instrument, the direction and the capital base
are written into this module by hand. **The reference price is stated too**: a
quoted price is market data, and market data is what U3 is blocked on.

So this proves the **venue path**, not a strategy. Nothing printed below is a
result. A reader who takes the fill as evidence about anything other than
plumbing has read it wrong, and the trace says so in its own header.

What is NOT skipped because the signal was stated
--------------------------------------------------

The full path runs: signal → sizing → risk veto → order → Alpaca paper →
acknowledgement → fill → reconciliation. The sizing is the shipped
:func:`~qrp.risk.sizing.size`, the veto is the shipped
:class:`~qrp.risk.engine.RiskEngine`, the id is P9.1's deterministic derivation,
and the port is the same ``ExecutionPort`` the backtest uses. The capital base is
chosen so the sized quantity lands on **one share** — the scale is deliberately
trivial; the path is not.

Where this runs, and where it does not
---------------------------------------

Marked ``live``, and skipped unless the three Alpaca variables are in the
environment. **CI will not have them, so this skips in CI** — and a skipped proof
is not a proof. The venue round trip is verified on the operator's machine and
recorded in ``docs/paper_trading.md``. Nothing here should be read as CI having
checked that an order reaches a venue.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import pytest

from qrp.core.instrument import AssetClass, Instrument, InstrumentId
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
from qrp.core.sizing import KellyFraction, PositionCap, VolatilityForecast
from qrp.execution.composition import (
    DecisionInputs,
    DecisionPipeline,
    ReferencePrice,
)
from qrp.execution.manager import OrderManager
from qrp.execution.reconciliation import reconcile, working_orders
from qrp.paper.account import AlpacaPaperAccount
from qrp.paper.broker import AlpacaPaperBroker, as_execution_port, venue_state
from qrp.paper.credentials import REQUIRED, from_environment
from qrp.paper.transport import UrllibTransport, VenueResponse
from qrp.portfolio.weights import TargetWeights, Weights
from qrp.risk.engine import RiskEngine
from qrp.risk.limits import BookState, ControlStage
from qrp.risk.measures import ConfidenceLevel, LossSample, ValueAtRisk
from qrp.risk.sizing import SizingPolicy
from qrp.strategies.signals import Signal, SignalDirection
from tests.execution.conftest import book_state, limit_book, risk_gate
from tests.paper.conftest import AAPL, USD

#: Two markers, and both are load-bearing. ``live`` is what lifts
#: ``tests/conftest.py``'s ``refuse_network`` guard -- WITHOUT it the guard
#: refuses the call, which is the correct default and was observed doing exactly
#: that on the first attempt at this run. ``skipif`` is what stops the test
#: pretending to have proved something when there are no credentials.
requires_credentials: Final = pytest.mark.skipif(
    any(not os.environ.get(name, "").strip() for name, _where in REQUIRED),
    reason=(
        "the Alpaca paper credentials are not in the environment. Copy "
        ".env.example to .env, fill the three variables, and export them. "
        "Skipped rather than simulated: an order that did not reach a venue is "
        "not evidence that one can (roadmap.md M-PAPER.1 U4). CI does not carry "
        "these credentials and this test is therefore never a CI result."
    ),
)

LEVEL: Final = ConfidenceLevel(Decimal("0.975"))

# --- THE STATED SIGNAL. Written by hand; researched from nothing. ------------

#: The instrument. A large, liquid US equity, chosen so a one-share paper order
#: is unremarkable — not because anything here has an opinion about it.
STATED_SYMBOL: Final = "AAPL"

#: The direction. ``qrp.execution.composition`` places long orders only, so this
#: is stated to match rather than to choose.
STATED_DIRECTION: Final = SignalDirection.LONG

#: The reference price the quantity is computed from. **STATED, not quoted.** A
#: quote would be market data and U3 is blocked. The order is a MARKET order, so
#: the price the venue actually executes at is the venue's, not this number.
STATED_PRICE: Final = Money.of("250.00", USD)

#: The capital base, chosen so ``capital * fraction / price`` lands on exactly
#: one share at the sizing policy's own fraction. The scale is deliberately
#: trivial. Stating it here rather than deriving it keeps the arithmetic
#: inspectable: 15000 * (1/60) = 250, and 250 / 250 = 1.
STATED_CAPITAL: Final = Money.of("15000", USD)

#: The full-Kelly edge estimate the sizing policy consumes. Stated.
STATED_EDGE: Final = Decimal("0.08")

#: The risk key the control table and the observed book are written against.
#: ``tests/execution/conftest`` keys both on this, and reusing it is what makes
#: the arrangement byte-identical to the backtest's.
RISK_KEY: Final = "AAA"


def observed_book(asof: datetime) -> BookState:
    """Return the observed book at the same instant as the proposal.

    The Risk Engine REFUSES to rule on a proposal and a book from different
    moments — correctly, because that compares two states of the world and calls
    the answer a risk decision. ``tests/execution/conftest`` pins its book to
    that suite's own instant, so this run builds one at its own.

    Args:
        asof: The decision instant.

    Returns:
        The observed book.
    """
    return BookState(
        exposures={RISK_KEY: Decimal("0.10")},
        sectors={RISK_KEY: "TECH"},
        equity=Decimal(1_000_000),
        peak_equity=Decimal(1_000_000),
        max_pairwise_correlation=Decimal("0.30"),
        volatility=VolatilityForecast(Decimal("0.18"), asof),
        losses=LossSample(
            losses=tuple(Decimal(index) / Decimal(10_000) for index in range(200)),
            available_ts=asof,
        ),
        asof=asof,
        available_ts=asof,
    )


def stated_inputs(asof: datetime) -> DecisionInputs:
    """Build the cycle's inputs from the stated signal.

    Args:
        asof: The decision instant. ``asof`` is the decision instant and part of
            the deterministic client order id, so two runs at different instants
            mint different orders and a repeat within one run does not.

    Returns:
        The inputs.
    """
    signal_ts = asof - timedelta(hours=1)
    signal = Signal(
        strategy_key="m-paper.1-stated@1",
        instrument_id=AAPL.figi,
        direction=STATED_DIRECTION,
        conviction=Decimal("1"),
        asof=signal_ts,
        available_ts=signal_ts,
    )
    return DecisionInputs(
        signals=(signal,),
        weights=TargetWeights.from_signals(
            Weights(assets=(RISK_KEY,), values=(1.0,)), (signal,), asof
        ),
        prices={
            RISK_KEY: ReferencePrice(
                instrument=AAPL, price=STATED_PRICE, available_ts=asof
            )
        },
        edges={RISK_KEY: STATED_EDGE},
        forecast=VolatilityForecast(Decimal("0.18"), asof - timedelta(days=1)),
        policy=SizingPolicy(
            kelly=KellyFraction.quarter(),
            cap=PositionCap(Decimal("0.10")),
            volatility_target=Decimal("0.15"),
            max_leverage=Decimal("2.0"),
        ),
        capital=STATED_CAPITAL,
        asof=asof,
        strategy_id="m-paper.1-stated",
    )


@dataclass
class RecordingTransport:
    """Delegates to the real transport and keeps every exchange verbatim.

    Test-tree only, and it invents nothing: it forwards and records. The trace
    below has to quote the venue's own bytes rather than this platform's reading
    of them, and the shipped transport deliberately keeps no history — a
    component that remembered every credentialed request would be a new place
    for one to leak from.

    Attributes:
        inner: The real transport.
        exchanges: ``(method, path, status, body)`` per request, in order.
    """

    inner: UrllibTransport
    exchanges: list[tuple[str, str, int, str]] = field(default_factory=list)

    def request(
        self, method: str, path: str, payload: Mapping[str, object] | None = None
    ) -> VenueResponse:
        """Forward one request and record what came back.

        Args:
            method: The HTTP method.
            path: The absolute request path.
            payload: The JSON body, if any.

        Returns:
            The venue's response, unchanged.
        """
        response = self.inner.request(method, path, payload)
        self.exchanges.append(
            (
                method,
                path,
                response.status,
                response.body.decode("utf-8", errors="replace"),
            )
        )
        return response


def body(response: VenueResponse) -> str:
    """Render a venue response for the trace, verbatim.

    Args:
        response: The response.

    Returns:
        Its body as text, unparsed and unsummarised. The milestone asks for the
        venue's own words; a paraphrase would be this platform's.
    """
    return response.body.decode("utf-8", errors="replace")


#: A limit price no marketable order would ever reach, used to place an order
#: that RESTS rather than filling. Reconciliation compares WORKING orders, and a
#: market order that fills in half a second leaves nothing on either side to
#: compare -- so the interesting case has to be created deliberately.
RESTING_LIMIT: Final = Money.of("1.00", USD)


def resting_order(asof: datetime) -> Order:
    """Build a deliberately unfillable limit order.

    A dollar bid for a three-hundred-dollar share. It reaches the venue, is
    accepted, and sits there — which is the only way to observe reconciliation
    comparing an order **both sides believe is working**, and the only way to
    record what the venue's open-order list actually looks like.

    Args:
        asof: The decision instant, part of the deterministic id.

    Returns:
        The order, in ``CREATED``: the runtime advances it.
    """
    identity = OrderIdentity(
        strategy_id="m-paper.1-resting",
        instrument_figi=AAPL.figi,
        side=OrderSide.BUY,
        quantity=Decimal(1),
        order_type=OrderType.LIMIT,
        limit_price=RESTING_LIMIT,
        decision_ts=asof,
        sequence=0,
    )
    return Order(
        client_order_id=derive_client_order_id(identity),
        instrument=AAPL,
        side=OrderSide.BUY,
        quantity=Decimal(1),
        order_type=OrderType.LIMIT,
        time_in_force=TimeInForce.DAY,
        limit_price=RESTING_LIMIT,
    )


#: An instrument the venue does not list. Used to provoke a REJECTION from the
#: real venue, so that ADR-0010's distinction -- ``VETOED`` is ours, ``REJECTED``
#: is theirs -- is proved against Alpaca rather than against a fixture this
#: repository wrote. The FIGI is deliberately not a real one: the order is
#: malformed for the venue on purpose and nothing can fill.
UNTRADEABLE: Final = Instrument(
    figi=InstrumentId("BBG000000000"),
    symbol="ZZZZINVALID",
    asset_class=AssetClass.EQUITY,
    currency=USD,
    tick_size=Decimal("0.01"),
    lot_size=Decimal(1),
)


def untradeable_order(asof: datetime) -> Order:
    """Build an order the venue must refuse.

    Args:
        asof: The decision instant, part of the deterministic id.

    Returns:
        The order, in ``CREATED``: the runtime advances it.
    """
    identity = OrderIdentity(
        strategy_id="m-paper.1-refused",
        instrument_figi=UNTRADEABLE.figi,
        side=OrderSide.BUY,
        quantity=Decimal(1),
        order_type=OrderType.MARKET,
        limit_price=None,
        decision_ts=asof,
        sequence=0,
    )
    return Order(
        client_order_id=derive_client_order_id(identity),
        instrument=UNTRADEABLE,
        side=OrderSide.BUY,
        quantity=Decimal(1),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
    )


@pytest.mark.live
@requires_credentials
def test_one_real_order_reaches_the_paper_venue(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """U4. The full path, against a venue this repository does not own.

    Two orders reach the venue and both are reported. The **deliverable** is the
    first: a market order through the whole composed decision path. The second
    is a deliberately unfillable limit order, placed for one reason — a market
    order that fills in half a second leaves neither side holding anything, and
    reconciliation over an empty book on both sides is a comparison of nothing.
    It is cancelled at the end of the run.

    Args:
        capsys: pytest capture, so the trace is printed rather than asserted at.
            The assertions below are about the path having run; the *trace* is
            the deliverable and a reader has to be able to see it.
    """
    credentials = from_environment()
    transport = RecordingTransport(inner=UrllibTransport(credentials=credentials))
    broker = AlpacaPaperBroker(risk=risk_gate(), transport=transport, book=book_state())
    account = AlpacaPaperAccount(transport=transport, instruments={STATED_SYMBOL: AAPL})
    pipeline = DecisionPipeline(
        execution=as_execution_port(broker),
        engine=RiskEngine(limits=limit_book(), diagnostic_var=ValueAtRisk(LEVEL)),
        stage=ControlStage.PRE_TRADE,
    )

    # A live instant rather than a pinned one: the decision instant is part of
    # the client order id, so a pinned one would mint the SAME order on every
    # run and the venue would report a duplicate forever after the first.
    asof = datetime.now(UTC).replace(microsecond=0)

    clock = transport.request("GET", "/v2/clock")
    account_before = transport.request("GET", "/v2/account")

    # --- the deliverable: signal -> sizing -> risk -> order -> venue --------
    outcome = pipeline.run(stated_inputs(asof), observed_book(asof))

    assert outcome.placements, "the sized quantity floored to zero; nothing was sent"
    placement = outcome.placements[0]
    client_order_id = placement.order.client_order_id

    # --- what the venue says about it, and the FSM catching up --------------
    rejection = broker.rejections.get(client_order_id)
    read: Mapping[str, object] = {}
    if rejection is not None:
        # A refusal from a real venue is evidence the path works (U4.4). It is
        # reported verbatim and drives SUBMITTED -> REJECTED, which is the FSM
        # edge architecture.md 10.1 draws for a venue's refusal.
        pipeline.manager.reject(client_order_id, rejection)
    else:
        read = account.order_by_client_id(client_order_id)
        # The order does not advance because time passed; it advances because
        # the VENUE reported it. `venue_state` refuses a status this platform
        # has not deliberately mapped rather than defaulting one.
        reported = venue_state(str(read.get("status", "")))
        if reported is not OrderState.REJECTED:
            pipeline.manager.acknowledge(client_order_id)
        filled = Decimal(str(read.get("filled_qty", "0")))
        if filled > 0:
            pipeline.manager.record_fill(client_order_id, filled)

    # --- idempotency, measured rather than assumed -------------------------
    # A whole second path: a FRESH broker and a FRESH pipeline over the same
    # stated inputs. The id derivation is pure, so the same order is minted; the
    # new broker has never seen it, so its local short-circuit cannot fire and
    # `is_duplicate` can only come from the VENUE. That is the half that
    # survives a process restart, which is the failure repeated operation
    # compounds.
    repeat_broker = AlpacaPaperBroker(
        risk=risk_gate(), transport=transport, book=book_state()
    )
    repeat_outcome = DecisionPipeline(
        execution=as_execution_port(repeat_broker),
        engine=RiskEngine(limits=limit_book(), diagnostic_var=ValueAtRisk(LEVEL)),
        stage=ControlStage.PRE_TRADE,
    ).run(stated_inputs(asof), observed_book(asof))
    repeat_ack = repeat_outcome.placements[0].acknowledgement

    # --- a resting order, so reconciliation compares something -------------
    # Placed through its OWN runtime, not the pipeline's. `CycleRiskPort` binds
    # a sized allocation for the duration of one decision cycle and REFUSES to
    # rule outside one -- correctly, and observed doing exactly that on the
    # first attempt here: approving would approve a book nobody sized. So this
    # order gets a runtime whose risk port is the standing `RiskEngineGate`, and
    # it still traverses Risk. Nothing places an order without a veto.
    resting = resting_order(asof)
    resting_runtime = OrderManager(
        execution=as_execution_port(broker), risk=risk_gate()
    )
    resting_placement = resting_runtime.place(resting, book_state())

    book = {**pipeline.manager.orders, **resting_runtime.orders}
    working = account.open_orders()
    report = reconcile(book, working)

    positions = transport.request("GET", "/v2/positions")
    account_after = transport.request("GET", "/v2/account")

    # --- and it is taken back off the venue --------------------------------
    cancelled = broker.cancel(resting.client_order_id)
    after_cancel = account.open_orders()

    # --- a REJECTION from the real venue, so the two terminals are distinct --
    # ADR-0010 kept VETOED and REJECTED apart so veto rate is answerable from
    # state alone. Proving that against a fixture proves only that this
    # repository can write a fixture. So an order the venue cannot possibly
    # accept is sent, and where it lands is measured.
    refused = untradeable_order(asof)
    refused_runtime = OrderManager(
        execution=as_execution_port(broker), risk=risk_gate()
    )
    refused_runtime.place(refused, book_state())
    venue_refusal = broker.rejections.get(refused.client_order_id, "")
    if venue_refusal:
        refused_runtime.reject(refused.client_order_id, venue_refusal)

    with capsys.disabled():
        print("\n" + "=" * 78)
        print("M-PAPER.1 U4 - ONE REAL ORDER AT ALPACA'S PAPER VENUE")
        print("=" * 78)
        print(
            "\nTHE SIGNAL IS STATED, NOT RESEARCHED. The instrument, direction,\n"
            "capital base, edge and REFERENCE PRICE are written into this module\n"
            "by hand. U3 is blocked on two unread market-data agreements, so no\n"
            "quote was fetched and none could have been. This proves the VENUE\n"
            "PATH. It is not a result about a strategy."
        )

        print("\n-- ENVIRONMENT ---------------------------------------------")
        print(f"  endpoint          : {credentials.base_url}")
        print(f"  credentials       : {credentials}")
        print(f"  venue clock       : {body(clock)}")

        print("\n-- STATED SIGNAL -------------------------------------------")
        print(f"  instrument        : {AAPL.symbol}  (FIGI {AAPL.figi})")
        print(f"  direction         : {STATED_DIRECTION.value}")
        print(f"  reference price   : {STATED_PRICE}   <- STATED, not quoted")
        print(f"  capital base      : {STATED_CAPITAL}")
        print(f"  decision instant  : {asof.isoformat()}")

        print("\n-- SIZING --------------------------------------------------")
        for position in outcome.sized.positions:
            print(
                f"  {position.instrument}: fraction {position.fraction} "
                f"(uncapped {position.uncapped_fraction}, "
                f"cap_bound {position.cap_bound})"
            )
        print(f"  order quantity    : {placement.order.order.quantity}")

        print("\n-- RISK VERDICT --------------------------------------------")
        print(f"  verdict           : {outcome.verdict.verdict.value}")
        print(f"  reasons           : {list(outcome.verdict.reasons)}")
        print(f"  broker vetoes     : {broker.vetoed}")

        print("\n-- ORDER ---------------------------------------------------")
        print(f"  client_order_id   : {client_order_id}")
        print(f"  reached the venue : {placement.reached_the_venue}")
        acknowledgement = placement.acknowledgement
        print(
            f"  acknowledgement   : is_duplicate="
            f"{None if acknowledgement is None else acknowledgement.is_duplicate}"
        )
        print(
            f"  state after the venue reported : "
            f"{pipeline.manager.orders[client_order_id].state.value}"
        )
        print(
            f"  filled quantity   : "
            f"{pipeline.manager.orders[client_order_id].filled_quantity}"
        )

        print("\n-- THE VENUE'S ANSWER, VERBATIM ----------------------------")
        if rejection is not None:
            print("  THE VENUE REFUSED THE ORDER. Reported as evidence the path")
            print("  works, per M-PAPER.1 U4.4. Its words, unedited:")
            print(f"  {rejection}")
        else:
            print(json.dumps(read, indent=2))

        print("\n-- IDEMPOTENCY, MEASURED -----------------------------------")
        print("  The same stated inputs through a FRESH broker and pipeline, so")
        print("  no local memory can answer. is_duplicate is the VENUE's word.")
        print(
            f"  same client_order_id : "
            f"{repeat_outcome.placements[0].order.client_order_id == client_order_id}"
        )
        print(
            f"  is_duplicate         : "
            f"{None if repeat_ack is None else repeat_ack.is_duplicate}"
        )
        print(f"  venue rejections     : {repeat_broker.rejections}")

        print("\n-- A RESTING ORDER, SO RECONCILIATION COMPARES SOMETHING ---")
        print("  A dollar bid for a three-hundred-dollar share. Placed so both")
        print("  sides hold a WORKING order; cancelled at the end of this run.")
        print(f"  client_order_id   : {resting.client_order_id}")
        print(f"  state             : {resting_placement.order.state.value}")
        print(f"  reached the venue : {resting_placement.reached_the_venue}")

        print("\n-- RECONCILIATION AGAINST THE REAL ACCOUNT -----------------")
        print("  Neither side authoritative. Nothing repaired.")
        print(f"  ours (working)    : {sorted(working_orders(book))}")
        print(f"  theirs            : {[order.client_order_id for order in working]}")
        print(
            f"  ours_checked={report.ours_checked} "
            f"theirs_checked={report.theirs_checked} clean={report.is_clean}"
        )
        if not report.is_clean:
            print(report.alert)

        print("\n-- CANCEL --------------------------------------------------")
        print(f"  cancel acknowledged : {cancelled.client_order_id}")
        print(f"  unknown to venue    : {cancelled.is_duplicate}")
        print(f"  venue open orders after cancel: {len(after_cancel)}")

        print("\n-- A REJECTION FROM THE REAL VENUE -------------------------")
        print("  An order for an instrument the venue does not list. Where it")
        print("  lands is the whole of ADR-0010: ours versus theirs.")
        print(f"  client_order_id   : {refused.client_order_id}")
        print(f"  the venue said    : {venue_refusal}")
        print(
            f"  our state         : "
            f"{refused_runtime.orders[refused.client_order_id].state.value}"
        )
        print(f"  risk vetoes       : {broker.vetoed}")

        print("\n-- THE ACCOUNT, BEFORE AND AFTER ---------------------------")
        print(f"  before   : {body(account_before)}")
        print(f"  after    : {body(account_after)}")
        print(f"  positions: {body(positions)}")

        print("\n-- EVERY EXCHANGE, VERBATIM --------------------------------")
        for method, path, status, raw in transport.exchanges:
            print(f"  [{method} {path}] HTTP {status}")
            print(f"    {raw}")
        print("=" * 78)

    # The deliverable reached a venue and came back with the id this platform
    # minted.
    assert placement.reached_the_venue
    assert acknowledgement is not None
    assert acknowledgement.client_order_id == client_order_id
    assert placement.order.state is not OrderState.VETOED
    # A rejection is a valid outcome; a silent nothing is not.
    assert rejection is not None or read
    # The venue, not a local dictionary, answered the repeat.
    assert repeat_ack is not None
    assert repeat_ack.is_duplicate is True
    # Reconciliation compared something on both sides rather than nothing.
    assert report.ours_checked > 0
    assert report.theirs_checked > 0
    # The resting order was taken back off the venue.
    assert not after_cancel
    # The venue refused an order it could not list, and that refusal landed on
    # REJECTED -- not on VETOED, which is this platform's word and never a
    # venue's. Measured against Alpaca, not against a fixture.
    assert venue_refusal, "the venue accepted an unlistable instrument"
    assert refused_runtime.orders[refused.client_order_id].state is OrderState.REJECTED
    assert refused.client_order_id not in broker.vetoed
