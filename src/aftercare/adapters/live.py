"""Live adapter shells.

These validate configuration and then raise ``NotImplementedError`` on the
actual call — explicit and honest, never a silent no-op. Real provider wiring
(Shopify Admin API, EasyPost/Shippo claims, Gorgias/Zendesk replies) lands per
engagement behind the identical protocol the mock adapters already satisfy.
"""

from __future__ import annotations

from aftercare.adapters.base import AdapterInfo

_MSG = "live connector wiring lands per engagement; run with CONNECTOR_MODE=mock for the demo"


class LiveCommerce:
    info = AdapterInfo("shopify", "commerce", "live", "Shopify Admin API — wired per engagement.")

    def issue_refund(self, order_ref: str, amount: float) -> str:
        raise NotImplementedError(_MSG)

    def create_exchange(self, order_ref: str, swap: dict) -> str:
        raise NotImplementedError(_MSG)

    def issue_store_credit(self, customer_ref: str, amount: float) -> str:
        raise NotImplementedError(_MSG)

    def issue_return_label(self, order_ref: str) -> str:
        raise NotImplementedError(_MSG)


class LiveTracking:
    info = AdapterInfo("carrier", "tracking", "live", "EasyPost/Shippo/AfterShip — wired per engagement.")

    def open_claim(self, carrier: str, tracking_number: str) -> str:
        raise NotImplementedError(_MSG)


class LiveHelpdesk:
    info = AdapterInfo("helpdesk", "helpdesk", "live", "Gorgias/Zendesk — wired per engagement.")

    def send_reply(self, case_ref: str, body: str) -> str:
        raise NotImplementedError(_MSG)
