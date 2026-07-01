"""Return-abuse scoring — a continuous, multi-signal risk score (pure).

The old design flagged abuse on a single lifetime counter (``return_count >=
flag_count``) and exposed a cosmetic ``return_count / (flag_count*2)`` float that
the router never consulted. That misfires both ways: it flags a **loyal
high-volume** customer (40 orders, 4 returns — a 10% return rate) while a **serial
returner** with few orders but a high *rate* can slip under a raw count line.

This module computes a genuine score in ``[0, 1]`` by blending two monotonic
signals, so it has a real x-axis the eval can sweep and separate:

- **volume** — returns relative to the flag count (absolute pressure), saturating
  at 1.0 once the customer hits the configured count.
- **rate** — returns as a fraction of orders (the signal that rescues the loyal
  high-volume customer and convicts the low-order serial returner).

The router flags when the score crosses ``abuse_score_threshold``; the eval
measures precision/recall over an adversarial population *and* the separation
margin between the weakest true abuser and the strongest legitimate customer.
"""

from __future__ import annotations

# The rate signal carries more weight than raw volume: a high *fraction* of orders
# returned is a stronger abuse signal than a high absolute count on a long history.
_VOLUME_WEIGHT = 0.35
_RATE_WEIGHT = 0.65


def abuse_score(*, return_count: int, order_count: int, flag_count: int) -> float:
    """Continuous return-abuse risk in [0, 1]. Monotonic in return_count."""

    orders = max(order_count, 1)
    volume = min(1.0, return_count / flag_count) if flag_count else 0.0
    rate = min(1.0, return_count / orders)
    return round(_VOLUME_WEIGHT * volume + _RATE_WEIGHT * rate, 3)
