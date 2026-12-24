"""Unit tests for v5 prompt rules, multi-tool dispatch, schema trimming, and repeat checks."""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dellivery_ndr.agent.dialogue import LIVE, PROMPT_VERSION, messages
from dellivery_ndr.agent.gemini import Decision, interpret
from dellivery_ndr.agent.guards import is_repeat
from dellivery_ndr.agent.tools import DEFINITIONS, dispatch
from dellivery_ndr.eval.contextual import run_contextual
from dellivery_ndr.eval.contextual_cases import ContextualCase, TurnExpectation
from dellivery_ndr.types import Conversation, Message


def _call(name: str, **args) -> dict:
    return {"function": {"name": name, "arguments": json.dumps(args)}}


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


def test_prompt_v7_and_live_rules():
    assert PROMPT_VERSION == "v7"
    assert "if phase is confirming and the latest message is off-topic" in LIVE
    assert "parcel.cod_amount" in LIVE
    assert "day_offset" in LIVE and "null" in LIVE and "6 pm" in LIVE
    assert "already paid" in LIVE and "payment_status" in LIVE and "switch_to_prepaid" in LIVE
    assert "not available" in LIVE
    assert "Answer all parts of the question in one answer_question call" in LIVE
    assert "Prefer one tool call per turn" in LIVE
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


def test_dispatch_merges_multiple_answer_questions_and_caps_length():
    d = dispatch({"tool_calls": [
        _call("answer_question", language="en", subject="item_details", answer="Item is 2x Cotton Shirt."),
        _call("answer_question", language="en", subject="cod_amount", answer="COD amount is ₹1499."),
    ]})
    assert (d.intent, d.language, d.subject, d.tool) == ("chat", "en", "item_details", "answer_question")
    assert d.answer == "Item is 2x Cotton Shirt. COD amount is ₹1499."

    long_a = " ".join(["word"] * 45) + "."
    long_b = " ".join(["extra"] * 45) + "."
    capped = dispatch({"tool_calls": [
        _call("answer_question", language="en", subject="item_details", answer=long_a),
        _call("answer_question", language="en", subject="cod_amount", answer=long_b),
    ]})
    assert len(capped.answer) <= 280 and capped.answer == long_a


def test_dispatch_picks_delivery_over_out_of_scope_and_rejects_conflicting_deliveries():
    mixed = dispatch({"tool_calls": [
        _call("answer_question", language="en", subject="out_of_scope", answer="I only help with parcels."),
        _call("arrange_redelivery", language="en", day_offset=1, slot="morning"),
    ]})
    assert (mixed.intent, mixed.day_offset, mixed.slot, mixed.tool) == ("reattempt", 1, "morning", "arrange_redelivery")

    with pytest.raises(ValueError, match="Conflicting"):
        dispatch({"tool_calls": [
            _call("arrange_redelivery", language="en", day_offset=1, slot="morning"),
            _call("return_parcel", language="en"),
        ]})


@pytest.mark.parametrize("safety_tool,expected_intent", [
    ("end_abuse", "close_politely"),
    ("decline_offer", "no_promise"),
])
def test_dispatch_prioritizes_safety_over_answer_question(safety_tool, expected_intent):
    d = dispatch({"tool_calls": [
        _call("answer_question", language="en", subject="other", answer="Here is some info."),
        _call(safety_tool, language="en"),
    ]})
    assert (d.intent, d.tool) == (expected_intent, safety_tool)


def test_definitions_strip_redundant_titles_and_messages_adds_guidance():
    def has_title(node):
        if isinstance(node, dict):
            return "title" in node or any(has_title(v) for v in node.values())
        if isinstance(node, list):
            return any(has_title(v) for v in node)
        return False

    assert not has_title(DEFINITIONS)
    turns = messages(LIVE, json.dumps({
        "recent": [{"asked": "Who are you?", "intent": "chat", "answered": "I am Dellivery's virtual assistant."}],
        "message": "Are you a bot or human?",
    }))
    payload = json.loads(turns[-1]["content"])
    assert [turn["role"] for turn in turns] == ["system", "user"]
    assert payload["recent"][0]["answered"] == "I am Dellivery's virtual assistant."
    assert payload["message"] == "Are you a bot or human?"
