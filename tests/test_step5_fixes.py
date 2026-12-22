"""Unit tests for v3 prompt rules, subject normalization, and repeat checks."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dellivery_ndr.agent.dialogue import LIVE, PROMPT_VERSION
from dellivery_ndr.agent.gemini import Decision, interpret
from dellivery_ndr.agent.guards import is_repeat
from dellivery_ndr.eval.contextual import run_contextual
from dellivery_ndr.eval.contextual_cases import ContextualCase, TurnExpectation
from dellivery_ndr.types import Conversation, Message


@pytest.mark.parametrize("subject,expected_intent", [
    ("out_of_scope", "out_of_scope"),
    ("which_parcel", "identify"),
])
async def test_interpret_normalizes_subject_intents(subject, expected_intent):
    agent = SimpleNamespace(
        dialogue=True,
        provider_label="Gemini",
        run=AsyncMock(return_value=SimpleNamespace(
            output=Decision(language="en", intent="chat", subject=subject, answer="Here is an update."),
        )),
    )
    c = Conversation("id", "awb", slots={"parcel": {"brand": "Fabindia", "awb_last4": "4821"}})
    decision = await interpret(agent, c, "test message", date(2026, 12, 21))
    assert decision is not None
    assert decision.intent == expected_intent
    assert c.slots["dialogue"][-1]["intent"] == expected_intent
    assert any(expected_intent in e["event"] for e in c.timeline)


def test_prompt_v3_and_live_rules():
    assert PROMPT_VERSION == "v3"
    assert "day_offset" in LIVE and "null" in LIVE and "6 pm" in LIVE
    assert "already paid" in LIVE and "payment_status" in LIVE and "switch_to_prepaid" in LIVE
    assert "not available" in LIVE
    for intent in (
        "reattempt", "address_update", "prepaid", "rto", "identify",
        "out_of_scope", "chat", "no_promise", "close_politely", "handoff",
    ):
        assert intent in LIVE
    for subject in (
        "assistant_identity", "which_parcel", "item_details", "cod_amount",
        "delivery_reason", "payment_status", "policy_question", "out_of_scope", "other",
    ):
        assert subject in LIVE


def test_is_repeat_ignores_different_dates_and_keeps_strict_repeats():
    prev = Message("agent", "Try delivery again on 2026-12-21, evening? Reply yes to confirm.", "now")
    assert not is_repeat([prev], "Try delivery again on 2026-12-22, evening? Reply yes to confirm.")
    assert is_repeat([prev], "Try delivery again on 2026-12-21, evening? Reply yes to confirm.")
    conv = Message("agent", "I am Dellivery's virtual assistant helping with your parcel.", "now")
    assert is_repeat([conv], "I am Dellivery's virtual assistant helping with your parcel.")


async def test_contextual_repeat_count_ignores_confirmations_with_different_dates():
    outputs = iter([
        Decision(language="en", intent="reattempt", day_offset=0, slot="evening"),
        Decision(language="en", intent="reattempt", day_offset=1, slot="evening"),
    ])
    agent = SimpleNamespace(
        dialogue=True,
        provider_label="Mock",
        run=AsyncMock(side_effect=lambda *_, **__: SimpleNamespace(output=next(outputs))),
    )
    case = ContextualCase(
        "confirm_date_change",
        (
            TurnExpectation("today evening", phase="confirming", pending_action="reattempt", slot="evening"),
            TurnExpectation("tomorrow evening", phase="confirming", pending_action="reattempt", slot="evening"),
        ),
    )
    report = await run_contextual(agent=agent, cases=(case,))
    assert report["repeat_count"] == 0
