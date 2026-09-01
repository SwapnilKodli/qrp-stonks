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

from qrp.core.money import Money
from qrp.core.order import OrderState
from qrp.core.sizing import KellyFraction, PositionCap, VolatilityForecast
from qrp.execution.composition import (
    DecisionInputs,
    DecisionPipeline,
    ReferencePrice,
)
from qrp.execution.reconciliation import reconcile
from qrp.paper.account import AlpacaPaperAccount
from qrp.paper.broker import AlpacaPaperBroker, as_execution_port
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

live: Final = pytest.mark.skipif(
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


@live
def test_one_real_order_reaches_the_paper_venue(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """U4. The full path, against a venue this repository does not own.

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
    inputs = stated_inputs(asof)

    clock = transport.request("GET", "/v2/clock")
    account_before = transport.request("GET", "/v2/account")

    outcome = pipeline.run(inputs, observed_book(asof))

    assert outcome.placements, "the sized quantity floored to zero; nothing was sent"
    placement = outcome.placements[0]
    client_order_id = placement.order.client_order_id

    # --- the venue's own view of what it received --------------------------
    rejection = broker.rejections.get(client_order_id)
    if rejection is not None:
        # A refusal from a real venue is evidence the path works (U4.4). It is
        # reported verbatim and drives SUBMITTED -> REJECTED, which is the FSM
        # edge architecture.md 10.1 draws for a venue's refusal.
        pipeline.manager.reject(client_order_id, rejection)
    read = (
        None if rejection is not None else account.order_by_client_id(client_order_id)
    )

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

    # --- reconciliation, against the real account --------------------------
    working = account.open_orders()
    report = reconcile(pipeline.manager.orders, working)

    positions = transport.request("GET", "/v2/positions")
    open_orders_raw = transport.request("GET", "/v2/orders?status=open&limit=500")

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
        print(f"  account before    : {body(account_before)}")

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
        print(f"  state             : {placement.order.state.value}")
        print(f"  reached the venue : {placement.reached_the_venue}")
        acknowledgement = placement.acknowledgement
        print(
            f"  acknowledgement   : client_order_id="
            f"{None if acknowledgement is None else acknowledgement.client_order_id} "
            f"is_duplicate="
            f"{None if acknowledgement is None else acknowledgement.is_duplicate}"
        )

        print("\n-- THE VENUE'S ANSWER, VERBATIM ----------------------------")
        if rejection is not None:
            print("  THE VENUE REFUSED THE ORDER. Reported as evidence the path")
            print("  works, per M-PAPER.1 U4.4. Its words, unedited:")
            print(f"  {rejection}")
        else:
            print(f"  {json.dumps(read, indent=2)}")

        print("\n-- IDEMPOTENCY, MEASURED -----------------------------------")
        print("  The same stated inputs through a FRESH broker and pipeline, so")
        print("  no local memory can answer. `is_duplicate` is the VENUE's word.")
        print(
            f"  same client_order_id : "
            f"{repeat_outcome.placements[0].order.client_order_id == client_order_id}"
        )
        print(
            f"  is_duplicate         : "
            f"{None if repeat_ack is None else repeat_ack.is_duplicate}"
        )
        print(f"  venue rejections     : {repeat_broker.rejections}")

        print("\n-- RECONCILIATION AGAINST THE REAL ACCOUNT -----------------")
        print("  Neither side authoritative. Nothing repaired.")
        print(f"  ours   : {sorted(pipeline.manager.orders)}")
        print(f"  theirs : {[order.client_order_id for order in working]}")
        print(f"  ours_checked={report.ours_checked} theirs_checked=")
        print(f"  {report.theirs_checked}  clean={report.is_clean}")
        if not report.is_clean:
            print(report.alert)

        print("\n-- RAW BODIES, FOR THE COMMITTED FIXTURES ------------------")
        print(f"  GET /v2/account   : {body(account_before)}")
        print(f"  GET /v2/positions : {body(positions)}")
        print(f"  GET /v2/orders    : {body(open_orders_raw)}")
        print("=" * 78)

    # The order reached a venue and came back with the id this platform minted.
    assert placement.reached_the_venue
    assert acknowledgement is not None
    assert acknowledgement.client_order_id == client_order_id
    assert placement.order.state is not OrderState.VETOED
    # A rejection is a valid outcome; a silent nothing is not.
    assert rejection is not None or read is not None
