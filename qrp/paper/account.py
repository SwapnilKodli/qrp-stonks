"""The paper ``BrokerPort``: what the venue believes, for reconciliation to read.

`architecture.md` §4.12 keeps :class:`~qrp.core.ports.trading.BrokerPort` apart
from :class:`~qrp.core.ports.trading.ExecutionPort`, and this milestone is where
that separation earns itself twice over:

* M2.3's conformance suite requires an ``ExecutionPort``'s public callable
  surface to be **exactly** ``submit`` and ``cancel``. An adapter that also
  answered ``positions`` and ``open_orders`` would fail that assertion — so the
  account view is a different object, not a wider one.
* Reading the venue and *acting on* the venue are then structurally different
  calls, which is what lets :func:`~qrp.execution.reconciliation.reconcile` take
  data rather than a port and repair nothing.

The first real counterparty
----------------------------

P9.1 built reconciliation against fault-injecting doubles in the test tree.
Alpaca is the first thing it compares against that this repository did not
write. Nothing about the comparison changes — **neither side is trusted, no
divergence is auto-repaired** — and that is the point: the policy was decided
before there was a counterparty to be tempted by.

What is read here, and what is deliberately not
------------------------------------------------

Only **account** endpoints: this platform's own orders and positions. Alpaca's
Terms name *"account positions, balances, transactions, confirmations, and order
history"* as Content under the Terms and Conditions (ADR-0047). Quotes and bars
are governed by the NASDAQ OMX and NYSE market-data agreements. Both were read
at M-OBSERVE.1 U1 (ADR-0048), and U3 now waits on a Founder decision about their
non-professional tier, so nothing here requests one. There is no
``HistoricalDataPort`` implementation in this package and adding one is not a
matter of writing more code — it is a matter of that decision.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from qrp.core.instrument import Instrument
from qrp.core.money import Money
from qrp.core.order import (
    ClientOrderId,
    Order,
    OrderSide,
    OrderType,
    TimeInForce,
)
from qrp.core.ports._payloads import PortfolioState
from qrp.paper.broker import VENUE_ORDER_TYPE, VENUE_SIDE, venue_state
from qrp.paper.transport import PaperVenueError, Transport, decode_json

#: Path listing the venue's open orders. ``status=open`` is what reconciliation
#: means by working: the venue's own notion of an order it is still holding.
OPEN_ORDERS_PATH: Final = "/v2/orders?status=open&limit=500"

#: Path listing the venue's positions.
POSITIONS_PATH: Final = "/v2/positions"

#: Path reporting one order by the id **this platform** minted for it. Used to
#: read a fill back, because the deterministic client order id is the only
#: identifier both sides agree on without a lookup table.
BY_CLIENT_ORDER_ID_PATH: Final = "/v2/orders:by_client_order_id?client_order_id="

#: The platform's side values, keyed by the venue's. Derived by inverting
#: :data:`~qrp.paper.broker.VENUE_SIDE` so the two directions cannot drift.
SIDE_FROM_VENUE: Final[Mapping[str, str]] = {
    venue: ours for ours, venue in VENUE_SIDE.items()
}

#: The platform's order-type values, keyed by the venue's. Inverted for the same
#: reason as :data:`SIDE_FROM_VENUE`.
ORDER_TYPE_FROM_VENUE: Final[Mapping[str, str]] = {
    venue: ours for ours, venue in VENUE_ORDER_TYPE.items()
}


@dataclass(frozen=True, slots=True)
class VenuePosition:
    """One position as the venue reports it.

    Attributes:
        symbol: The venue's symbol.
        quantity: Signed quantity. Negative is short.
        market_value: What the venue values it at, as text. Kept as the venue's
            own string rather than parsed into :class:`~qrp.core.money.Money`:
            it is a **quoted valuation**, and turning a valuation into a domain
            price is the market-data step U3 is blocked on.
    """

    symbol: str
    quantity: Decimal
    market_value: str


@dataclass(frozen=True, slots=True)
class VenueBook:
    """The venue's view of the account. Satisfies ``PortfolioState``.

    ``PortfolioState`` is an empty Protocol (``qrp/core/ports/_payloads.py``)
    whose concrete type P6.1 owns, so this is a named carrier rather than a
    domain type — it exists so the port's signature is honoured with something a
    reader can inspect, not so that anything computes against it.

    Attributes:
        positions: What the venue holds.
        cash: The venue's reported cash, as its own string.
        equity: The venue's reported equity, as its own string.
    """

    positions: tuple[VenuePosition, ...]
    cash: str
    equity: str


@dataclass(frozen=True)
class AlpacaPaperAccount:
    """Reads the paper venue's own view of this account.

    Attributes:
        transport: How requests reach the venue. Injected, so the default suite
            runs on committed fixtures and makes no network call.
        instruments: Venue symbol to :class:`~qrp.core.instrument.Instrument`.
            Required because Alpaca returns a symbol and this platform's
            ``Order`` carries a FIGI, and **there is no defensible way to invent
            one**. An unmapped symbol raises rather than being dropped: an order
            at the venue this platform cannot identify is the
            ``UNKNOWN_AT_VENUE`` divergence in its most dangerous form, and
            silently skipping it would hide exactly the case reconciliation
            exists to surface.
    """

    transport: Transport
    instruments: Mapping[str, Instrument]

    def positions(self) -> PortfolioState:
        """Read current positions as the venue reports them.

        Returns:
            The venue's view, for reconciliation against ours.

        Raises:
            ContentShapeError: If the answer is not JSON.
        """
        held = decode_json(
            self.transport.request("GET", POSITIONS_PATH), "the account's positions"
        )
        account = decode_json(
            self.transport.request("GET", "/v2/account"), "the account"
        )
        return VenueBook(
            positions=tuple(
                VenuePosition(
                    symbol=str(row.get("symbol", "")),
                    quantity=Decimal(str(row.get("qty", "0"))),
                    market_value=str(row.get("market_value", "")),
                )
                for row in held
            ),
            cash=str(account.get("cash", "")),
            equity=str(account.get("equity", "")),
        )

    def open_orders(self) -> tuple[Order, ...]:
        """Read orders the venue considers working.

        Returns:
            The venue's view of working orders, as platform ``Order`` values so
            :func:`~qrp.execution.reconciliation.reconcile` compares like with
            like.

        Raises:
            PaperVenueError: If a working order names a symbol, side or type
                this platform cannot identify. Loud rather than skipped — see
                :attr:`instruments`.
            ContentShapeError: If the answer is not JSON.
        """
        rows = decode_json(
            self.transport.request("GET", OPEN_ORDERS_PATH), "the open orders"
        )
        return tuple(self._to_order(row) for row in rows)

    def order_by_client_id(self, client_order_id: str) -> Mapping[str, Any]:
        """Read one order back by the id this platform minted for it.

        The deterministic ``client_order_id`` is the only identifier both sides
        hold without a lookup table, which is what makes a fill readable after a
        restart that lost the venue's own id.

        Args:
            client_order_id: The platform's id.

        Returns:
            The venue's order object, unparsed, so a report can quote it
            verbatim rather than through this platform's vocabulary.

        Raises:
            PaperVenueError: If the venue does not hold that order.
            ContentShapeError: If the answer is not JSON.
        """
        response = self.transport.request(
            "GET", f"{BY_CLIENT_ORDER_ID_PATH}{client_order_id}"
        )
        if response.status >= 400:
            raise PaperVenueError(
                f"the paper venue has no order with client order id "
                f"{client_order_id} (HTTP {response.status}). The id is "
                f"deterministic, so this is not a lookup failure -- either the "
                f"submission never arrived or it was placed on another account."
            )
        read: Mapping[str, Any] = decode_json(response, "one order")
        return read

    def _to_order(self, row: Mapping[str, Any]) -> Order:
        """Turn one venue order row into a platform ``Order``.

        Args:
            row: The venue's order object.

        Returns:
            The order.

        Raises:
            PaperVenueError: If the symbol, side or type cannot be identified.
        """
        symbol = str(row.get("symbol", ""))
        instrument = self.instruments.get(symbol)
        if instrument is None:
            raise PaperVenueError(
                f"the paper venue is working an order in {symbol!r}, which this "
                f"platform has no instrument for. It is NOT skipped: an order at "
                f"a venue that nothing here is sizing against is the most "
                f"dangerous divergence there is, and dropping it would report a "
                f"clean book over a position nobody is risk-managing. Either the "
                f"account is shared, or a previous process traded something this "
                f"one does not know about."
            )
        side = SIDE_FROM_VENUE.get(str(row.get("side", "")))
        order_type = ORDER_TYPE_FROM_VENUE.get(str(row.get("type", "")))
        if side is None or order_type is None:
            raise PaperVenueError(
                f"the paper venue reports order {row.get('client_order_id')!r} as "
                f"a {row.get('side')!r} {row.get('type')!r}, which this platform "
                f"has no mapping for. Refused rather than approximated."
            )
        limit = row.get("limit_price")
        return Order(
            client_order_id=ClientOrderId(str(row.get("client_order_id", ""))),
            instrument=instrument,
            side=OrderSide(side),
            quantity=Decimal(str(row.get("qty", "0"))),
            order_type=OrderType(order_type),
            time_in_force=TimeInForce(str(row.get("time_in_force", "day")).upper()),
            state=venue_state(str(row.get("status", ""))),
            limit_price=None if limit is None else _money_like(instrument, limit),
        )


def _money_like(instrument: Instrument, limit: object) -> Money:
    """Render a venue limit price in the instrument's currency.

    Args:
        instrument: The instrument, for its currency.
        limit: The venue's limit price, as the venue rendered it.

    Returns:
        The price as :class:`~qrp.core.money.Money`.
    """
    return Money.of(str(limit), instrument.currency)
