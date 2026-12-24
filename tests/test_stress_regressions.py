"""Regression tests for out-of-window relative dates and scrubbed sentence routing."""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dellivery_ndr.agent.dates import requested_date
from dellivery_ndr.agent.gemini import Decision
from dellivery_ndr.agent.graph import run_turn
from dellivery_ndr.agent.policy import reply, respond
from dellivery_ndr.types import Conversation, Outcome, OutcomeAction

MONDAY = date(2026, 12, 21)


@pytest.mark.parametrize("phrase", [
    "Deliver in 10 days evening",
    "after 5 days",
    "4 days later",
    "6 days from now",
    "Deliver yesterday morning",
    "last week",
    "last month",
    "agle hafte",
    "agle mahine",
    "next month",
])
def test_out_of_window_relative_phrases_rejected(phrase):
    with pytest.raises(ValueError):
        requested_date(phrase, MONDAY)


@pytest.mark.parametrize("phrase,expected", [
    ("in 0 days", "2026-12-21"),
    ("in 1 day", "2026-12-22"),
    ("after 2 days", "2026-12-23"),
    ("3 days later", "2026-12-24"),
    ("2 days from now", "2026-12-23"),
    ("Deliver tomorrow, not yesterday", "2026-12-22"),
])
def test_valid_relative_and_excluded_phrases_preserved(phrase, expected):
    assert requested_date(phrase, MONDAY) == expected


@pytest.mark.parametrize("decision", [
    None,
    Decision(language="en", intent="reattempt", day_offset=3, slot="evening"),
])
def test_respond_rejects_in_10_days_without_setting_or_falling_back(decision):
    c = Conversation("id", "awb", phase="confirming", pending=Outcome(OutcomeAction.REATTEMPT, date="2026-12-22"),
                     slots={"today": MONDAY.isoformat()})
    out = respond(c, "Deliver in 10 days evening", decision)
    assert out == reply(c, "day")
    assert c.phase == "collecting"
    assert c.pending is not None and c.pending.date is None
    assert c.pending.slot == "evening"


async def test_run_turn_passes_scrubbed_sentence_with_phone_and_upi_to_agent():
    seen = []

    async def fake_run(prompt, timeout):
        seen.append(json.loads(prompt))
        return SimpleNamespace(output=Decision(
            language="en", intent="chat", subject="payment_status",
            answer="Your parcel still shows COD ₹499 and isn't marked paid yet.",
        ))

    agent = SimpleNamespace(dialogue=True, provider_label="Gemini", run=fake_run)
    c = Conversation("id", "awb", slots={"today": MONDAY.isoformat(), "parcel": {"payment_mode": "COD", "cod_amount": 499}})
    out = await run_turn(agent, c, "I already paid via PhonePe 9876543210 test@okicici")
    assert len(seen) == 1
    msg = seen[0]["message"]
    assert "9876543210" not in msg and "test@okicici" not in msg
    assert "[phone]" in msg and "[upi]" in msg
    assert out != reply(c, "clarify") and "COD" in out


@pytest.mark.parametrize("text", ["9876543210", "call 9876543210", "my number 9876543210"])
async def test_run_turn_bare_phone_short_circuits_without_llm(text):
    agent = SimpleNamespace(dialogue=True, provider_label="Gemini", run=AsyncMock())
    c = Conversation("id", "awb", slots={"today": MONDAY.isoformat()})
    out = await run_turn(agent, c, text)
    assert out == reply(c, "clarify")
    agent.run.assert_not_awaited()
