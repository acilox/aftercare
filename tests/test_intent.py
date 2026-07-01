"""Unit tests for the intent classifier."""

import pytest

from aftercare.models.enums import CaseIntent
from aftercare.providers.intent import classify_intent


@pytest.mark.unit
@pytest.mark.parametrize(
    "text,expected",
    [
        ("Where is my order? it hasn't arrived", CaseIntent.WISMO),
        ("I want to return this for a refund", CaseIntent.RETURN),
        ("can I exchange these for a different size", CaseIntent.EXCHANGE),
        ("the item arrived broken and cracked", CaseIntent.DAMAGED),
        ("my package never arrived, it's lost", CaseIntent.CLAIM),
        ("hello, a general question", CaseIntent.OTHER),
        # Whole-word: "returnable" must NOT trip the RETURN keyword "return".
        ("is this jacket returnable?", CaseIntent.OTHER),
    ],
)
def test_classify_intent(text, expected):
    intent, conf = classify_intent(text)
    assert intent == expected
    assert 0.0 <= conf <= 1.0
