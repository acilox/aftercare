"""Adapter protocols + a small info record for the connector inspector.

The agent never branches on connector implementation — it calls these protocols.
Mock implementations close the loop deterministically (no outbound calls); live
implementations wire real provider APIs behind the identical interface.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class AdapterInfo:
    provider: str
    kind: str  # commerce | tracking | helpdesk
    mode: str  # mock | live
    note: str


class CommerceAdapter(Protocol):
    info: AdapterInfo

    def issue_refund(self, order_ref: str, amount: float) -> str: ...
    def create_exchange(self, order_ref: str, swap: dict) -> str: ...
    def issue_store_credit(self, customer_ref: str, amount: float) -> str: ...
    def issue_return_label(self, order_ref: str) -> str: ...


class TrackingAdapter(Protocol):
    info: AdapterInfo

    def open_claim(self, carrier: str, tracking_number: str) -> str: ...


class HelpdeskAdapter(Protocol):
    info: AdapterInfo

    def send_reply(self, case_ref: str, body: str) -> str: ...
