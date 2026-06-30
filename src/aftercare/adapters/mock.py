"""Mock adapters: deterministic, no outbound calls. The demo path."""

from __future__ import annotations

import hashlib

from aftercare.adapters.base import AdapterInfo


def _ref(prefix: str, *parts: str) -> str:
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:8].upper()
    return f"{prefix}-{digest}"


class MockCommerce:
    info = AdapterInfo("shopify", "commerce", "mock", "Deterministic mock store — no outbound calls.")

    def issue_refund(self, order_ref: str, amount: float) -> str:
        return _ref("RF", order_ref, f"{amount:.2f}")

    def create_exchange(self, order_ref: str, swap: dict) -> str:
        return _ref("EX", order_ref, str(sorted(swap.items())))

    def issue_store_credit(self, customer_ref: str, amount: float) -> str:
        return _ref("SC", customer_ref, f"{amount:.2f}")

    def issue_return_label(self, order_ref: str) -> str:
        return _ref("LBL", order_ref)


class MockTracking:
    info = AdapterInfo("carrier", "tracking", "mock", "Deterministic mock carrier — no outbound calls.")

    def open_claim(self, carrier: str, tracking_number: str) -> str:
        return _ref("CLM", carrier, tracking_number)


class MockHelpdesk:
    info = AdapterInfo("helpdesk", "helpdesk", "mock", "Replies recorded to the case thread, not sent.")

    def send_reply(self, case_ref: str, body: str) -> str:
        return _ref("MSG", case_ref, body[:32])
