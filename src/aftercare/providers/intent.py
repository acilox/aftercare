"""Intent classification (mock-first).

A transparent keyword classifier returns a `(CaseIntent, confidence)` pair. It is
deliberately mechanical so the demo is reproducible with zero API keys; flipping
``USE_LLM`` routes the same call through a real model filling the same contract.
"""

from __future__ import annotations

import re

from aftercare.models.enums import CaseIntent

# Ordered: earlier intents win ties (claim/damaged are more specific than return).
_SIGNALS: list[tuple[CaseIntent, tuple[str, ...]]] = [
    (
        CaseIntent.DAMAGED,
        ("damaged", "broken", "defective", "arrived broken", "cracked", "doesn't work", "not working"),
    ),
    (CaseIntent.CLAIM, ("lost", "never arrived", "stolen", "missing package", "didn't arrive", "where is my package")),
    (
        CaseIntent.EXCHANGE,
        ("exchange", "different size", "wrong size", "swap", "size up", "size down", "another color"),
    ),
    (CaseIntent.RETURN, ("return", "refund", "send it back", "money back", "don't want")),
    (
        CaseIntent.WISMO,
        (
            "where is my order",
            "where's my order",
            "wismo",
            "tracking",
            "shipped yet",
            "when will",
            "status of my order",
            "delivery",
        ),
    ),
]


def _kw_hit(keyword: str, text: str) -> bool:
    """Whole-word (phrase) match, so "return" doesn't fire inside "returnable"
    and "lost" doesn't fire inside "glossy". Boundaries wrap the whole phrase."""

    return re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text) is not None


def classify_intent(text: str) -> tuple[CaseIntent, float]:
    t = text.lower()
    best: tuple[CaseIntent, int] | None = None
    for intent, keywords in _SIGNALS:
        hits = sum(1 for k in keywords if _kw_hit(k, t))
        if hits and (best is None or hits > best[1]):
            best = (intent, hits)
    if best is None:
        return CaseIntent.OTHER, 0.3
    intent, hits = best
    confidence = min(0.95, 0.6 + 0.12 * hits)
    return intent, round(confidence, 2)
