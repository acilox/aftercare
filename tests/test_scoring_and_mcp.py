"""Unit tests for the return-abuse score and the optional MCP server."""

import importlib.util

import pytest

from aftercare.scoring import abuse_score


@pytest.mark.unit
def test_abuse_score_is_monotonic_in_returns():
    prev = -1.0
    for r in range(0, 8):
        s = abuse_score(return_count=r, order_count=8, flag_count=4)
        assert s >= prev
        prev = s


@pytest.mark.unit
def test_loyal_high_volume_customer_scores_below_low_order_serial_returner():
    # 4 returns / 40 orders (loyal) must score BELOW 3 returns / 4 orders (abuser):
    # the rate signal is what the old count-only flag got wrong.
    loyal = abuse_score(return_count=4, order_count=40, flag_count=4)
    abuser = abuse_score(return_count=3, order_count=4, flag_count=4)
    assert loyal < abuser
    # And the loyal customer clears the default threshold while the abuser trips it.
    assert loyal < 0.55 <= abuser


@pytest.mark.unit
def test_abuse_score_bounded():
    assert abuse_score(return_count=100, order_count=1, flag_count=4) <= 1.0
    assert abuse_score(return_count=0, order_count=10, flag_count=4) == 0.0


@pytest.mark.unit
@pytest.mark.skipif(importlib.util.find_spec("mcp") is None, reason="mcp extra not installed")
def test_mcp_server_imports():
    from aftercare.mcp_server import mcp

    assert mcp is not None
