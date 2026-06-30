"""Adapter registry: assemble the right bundle for the configured mode."""

from __future__ import annotations

from dataclasses import dataclass

from aftercare.adapters.base import AdapterInfo, CommerceAdapter, HelpdeskAdapter, TrackingAdapter
from aftercare.adapters.live import LiveCommerce, LiveHelpdesk, LiveTracking
from aftercare.adapters.mock import MockCommerce, MockHelpdesk, MockTracking
from aftercare.config import Settings, get_settings


@dataclass(frozen=True)
class AdapterBundle:
    commerce: CommerceAdapter
    tracking: TrackingAdapter
    helpdesk: HelpdeskAdapter


def build_adapters(settings: Settings | None = None) -> AdapterBundle:
    s = settings or get_settings()
    if s.is_mock:
        return AdapterBundle(MockCommerce(), MockTracking(), MockHelpdesk())
    return AdapterBundle(LiveCommerce(), LiveTracking(), LiveHelpdesk())


def list_adapter_info(settings: Settings | None = None) -> list[AdapterInfo]:
    return [
        b.info
        for b in (
            build_adapters(settings).commerce,
            build_adapters(settings).tracking,
            build_adapters(settings).helpdesk,
        )
    ]
