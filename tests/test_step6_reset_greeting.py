"""Unit tests for v6 greeting rules, LiveDecision, fallback attribution, and sandbox reset."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from dellivery_ndr import ops
from dellivery_ndr.agent.dialogue import LIVE, PROMPT_VERSION
from dellivery_ndr.agent.gemini import Decision, FallbackAgent, LiveDecision, LiveGemini, interpret
from dellivery_ndr.config import AgentConfig
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.tms.endpoints import Tms
from dellivery_ndr.types import Conversation, Message, NdrEvent, Outcome, OutcomeAction, ReasonCode


def test_live_decision_requires_non_empty_answer_for_chat_and_out_of_scope():
    with pytest.raises(ValidationError):
        LiveDecision(language="en", intent="chat", answer=None)
    with pytest.raises(ValidationError):
        LiveDecision(language="en", intent="out_of_scope", answer="")
    with pytest.raises(ValidationError):
        LiveDecision(language="en", intent="chat", answer=" ")

    reattempt = LiveDecision(language="en", intent="reattempt", answer=None)
    chat = LiveDecision(language="en", intent="chat", answer="I'm doing well, thanks!")
    assert reattempt.answer is None
    assert chat.answer == "I'm doing well, thanks!"


async def test_live_gemini_uses_live_decision_and_returns_decision():
    store = Store(":memory:")
    try:
        default_live = LiveGemini(AgentConfig(gemini_api_key="g", llm_provider="gemini"), store.db)
        try:
            assert default_live._agent.output_type.outputs is LiveDecision
        finally:
            await default_live.aclose()

        fake_inner = SimpleNamespace(run=AsyncMock(return_value=SimpleNamespace(
            output=LiveDecision(language="en", intent="chat", answer="I am doing well, thanks!"),
            usage=lambda: SimpleNamespace(input_tokens=10, output_tokens=5),
        )))
        live = LiveGemini(AgentConfig(gemini_api_key="g", llm_provider="gemini"), store.db, agent=fake_inner)
        res = await live.run("hello", timeout=5)
        assert type(res.output) is Decision
        assert res.output.answer == "I am doing well, thanks!"
    finally:
        store.db.close()


async def test_fallback_agent_logs_actual_provider_when_primary_fails():
    primary = SimpleNamespace(
        dialogue=True,
        provider_label="Bedrock",
        run=AsyncMock(side_effect=TimeoutError()),
    )
    secondary = SimpleNamespace(
        dialogue=True,
        provider_label="Gemini",
        run=AsyncMock(return_value=SimpleNamespace(
            output=Decision(language="en", intent="chat", answer="I'm doing well! How can I help with your parcel?"),
        )),
    )
    fb = FallbackAgent(primary, secondary)
    c = Conversation("id", "awb")
    decision = await interpret(fb, c, "How are you?", date(2026, 12, 21))
    assert decision is not None and decision.intent == "chat"
    assert fb.last_provider == "Gemini"
    assert any(e["event"] == "Gemini · chat" for e in c.timeline)
    assert not any("Bedrock · chat" in e["event"] for e in c.timeline)


def test_prompt_v7_distinguishes_greetings_from_out_of_scope():
    assert PROMPT_VERSION == "v7"
    assert "Greetings / small talk" in LIVE
    assert "How are you?" in LIVE
    assert 'subject="other"' in LIVE
    assert "never out_of_scope" in LIVE


async def test_ops_reset_sandbox_guard_and_full_reset():
    store = Store(":memory:")
    try:
        desk = Desk(store, AsyncMock(spec=Tms), "key")
        c = await desk.start(NdrEvent("1", "AWB1", "BrandX", ReasonCode.ADDRESS_ISSUE), "key")
        c.phase = "opted_out"
        c.takeover = True
        c.pending = Outcome(OutcomeAction.ADDRESS_UPDATE)
        c.outcome = Outcome(OutcomeAction.RTO)
        c.performed = True
        c.reminders = 1
        c.resolved_at = "2026-12-21T00:00:00+00:00"
        c.slots["dialogue"] = [{"asked": "hi", "intent": "chat", "answered": "hello"}]
        c.slots["needs_address"] = False
        c.messages.append(Message("customer", "STOP", "now"))
        store.save(c)
        assert c.contact in store.blocked

        prod_app = FastAPI()
        prod_app.include_router(ops.routes(lambda: desk, "secret", 0, 0, eval_hooks=False))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(prod_app), base_url="http://test", auth=("desk", "secret")
        ) as client:
            detail = (await client.get(f"/api/conversations/{c.id}")).json()
            assert detail["reset_available"] is False
            res = await client.post(f"/api/conversations/{c.id}/reset")
            assert res.status_code == 403

        sandbox_app = FastAPI()
        sandbox_app.include_router(ops.routes(lambda: desk, "secret", 0, 0, eval_hooks=True))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(sandbox_app), base_url="http://test", auth=("desk", "secret")
        ) as client:
            detail = (await client.get(f"/api/conversations/{c.id}")).json()
            assert detail["reset_available"] is True
            res = await client.post(f"/api/conversations/{c.id}/reset")
            assert res.status_code == 200
            body = res.json()
            assert body["phase"] == "collecting"
            assert body["takeover"] is False
            assert body["outcome"] is None

        assert c.contact not in store.blocked
        assert c.phase == "collecting"
        assert c.takeover is False
        assert c.pending is None
        assert c.outcome is None
        assert c.performed is False
        assert c.reminders == 0
        assert c.resolved_at is None
        assert "dialogue" not in c.slots
        assert c.slots["needs_address"] is True
        assert len(c.messages) == 1 and c.messages[0].role == "agent"
        assert any(e["event"] == "Conversation reset (sandbox)" for e in c.timeline)
    finally:
        store.db.close()


def test_negated_write_claim_allowed_in_guard():
    from dellivery_ndr.agent.guards import is_safe_answer

    assert is_safe_answer("The delivery could not be completed because the phone was off.")
    assert is_safe_answer("Your order is not confirmed yet.")
    assert not is_safe_answer("Your delivery is confirmed!")
    assert not is_safe_answer("Your order was not completed and is now booked.")
