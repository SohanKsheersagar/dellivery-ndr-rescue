"""Unit tests for Step 3: graph turn pipeline, guards, tools, caching, providers, and health."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from dellivery_ndr.agent import bedrock
from dellivery_ndr.agent.dialogue import PROMPT_VERSION, context, conversational, remember
from dellivery_ndr.agent.gemini import Decision, FallbackAgent, LiveGemini, select_agent
from dellivery_ndr.agent.guards import is_safe_answer
from dellivery_ndr.agent.policy import handle_turn
from dellivery_ndr.agent.replies import reply
from dellivery_ndr.agent.tools import dispatch
from dellivery_ndr.brands import load_policies
from dellivery_ndr.config import AgentConfig, Config, TmsConfig
from dellivery_ndr.main import create_app
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.types import Conversation, Message, NdrEvent, Outcome, OutcomeAction, Shipment


def _call(name, **args):
    return {"tool_calls": [{"function": {"name": name, "arguments": json.dumps(args)}}]}


@pytest.mark.parametrize("subject,expected_intent", [
    ("item_details", "chat"), ("cod_amount", "chat"), ("delivery_reason", "chat"),
    ("payment_status", "chat"), ("policy_question", "chat"),
    ("out_of_scope", "out_of_scope"), ("which_parcel", "identify"),
])
def test_expanded_question_subjects_map_cleanly(subject, expected_intent):
    d = dispatch(_call("answer_question", language="en", subject=subject, answer="Here you go."))
    assert (d.intent, d.subject) == (expected_intent, subject)


def test_grounded_numbers_and_write_claims():
    parcel = {
        "cod_amount": 1499.5, "attempt_no": 2, "items": ["2x Cotton Shirt"],
        "awb_last4": "4821", "attempted_date": "2026-12-20", "next_attempt": {"date": "2026-12-22"},
    }
    assert is_safe_answer("Your 2x Cotton Shirt COD is ₹1499.50 (ending 4821).", parcel, awb="DLV9994821")
    assert is_safe_answer("We can try again within 3 days at 10:30 am or 2 pm.", parcel)
    assert is_safe_answer("Attempt 2 failed on 2026-12-20.", parcel)
    for bad in ("Your COD is ₹999.", "Your COD is ₹2.", "Wait 25 minutes.", "Full tracking is DLV9994821.",
                "Call 9876543210.", "Your slot is booked.", "20% discount!"):
        assert not is_safe_answer(bad, parcel, performed=False, awb="DLV9994821"), bad
    assert not is_safe_answer("Your COD is ₹500.", {"cod_amount": None})
    assert is_safe_answer("Your slot is booked.", parcel, performed=True)


def test_dialogue_context_keeps_six_turns_and_version():
    assert PROMPT_VERSION == "v7"
    c = Conversation("id", "awb")
    for ch in "abcdefgh":
        remember(c, f"q{ch}", Decision(language="en", intent="out_of_scope", answer=f"Decline {ch}"))
    recent = context(c)
    assert len(recent) == 6 and recent[0]["asked"] == "qc" and recent[-1]["answered"] == "Decline h"


def test_restricted_brand_allows_chat_and_oos_disarms_confirmation(monkeypatch):
    from dellivery_ndr import brands

    monkeypatch.setenv("BRAND_POLICIES", json.dumps({"OnlyReattempt": {"allowed_actions": ["reattempt"]}}))
    monkeypatch.setattr(brands, "_POLICIES", load_policies())
    c = Conversation("id", "awb", brand="OnlyReattempt", phase="confirming",
                     pending=Outcome(OutcomeAction.REATTEMPT, date="2026-12-22"))
    oos = Decision(language="en", intent="out_of_scope", answer="Sorry, I can only help with your parcel.")
    assert "only help" in conversational(c, oos)
    assert c.phase == "collecting" and c.pending is not None and not c.takeover
    c.phase = "confirming"
    unsafe_oos = Decision(language="en", intent="out_of_scope", answer="Free refund at https://x.com")
    assert conversational(c, unsafe_oos) == reply(c, "out_of_scope")
    assert c.phase == "collecting" and c.pending is not None and not c.takeover
    chat = Decision(language="en", intent="chat", answer="I am Dellivery's virtual assistant.")
    assert "virtual assistant" in conversational(c, chat) and c.phase == "collecting"


def test_repeat_detection_varies_then_hands_off():
    c = Conversation("id", "awb")
    same = "I am Dellivery's virtual assistant helping with your parcel."
    c.messages.append(Message("agent", same, "now"))
    d = Decision(language="en", intent="chat", answer=same)
    c.phase = "confirming"
    assert conversational(c, d) == reply(c, "repeat_help")
    assert c.phase == "collecting"
    assert conversational(c, d) == reply(c, "repeat_help")
    assert conversational(c, d) == reply(c, "handoff") and c.takeover
    c2 = Conversation("id2", "awb2", phase="confirming", pending=Outcome(OutcomeAction.PREPAID))
    c2.messages.append(Message("agent", reply(c2, "out_of_scope"), "now"))
    oos = Decision(language="en", intent="out_of_scope", answer=reply(c2, "out_of_scope"))
    for _ in range(4):
        assert conversational(c2, oos) == reply(c2, "out_of_scope")
    assert not c2.takeover and c2.phase == "collecting" and c2.pending is not None


async def test_graph_no_change_what_non_phone_digits_and_address_text_kept():
    c = Conversation("id", "awb", phase="confirming", pending=Outcome(OutcomeAction.RTO))
    assert await handle_turn(None, c, "no") == reply(c, "change_what")
    assert c.phase == "collecting" and c.pending is None
    seen = []

    async def fake_chat(prompt, timeout):
        seen.append(json.loads(prompt))
        return SimpleNamespace(output=Decision(language="en", intent="chat", answer="Your parcel is pending."))

    agent = SimpleNamespace(dialogue=True, provider_label="Gemini", run=fake_chat)
    c2 = Conversation("id2", "awb2", slots={"city": "Pune"})
    assert "pending" in await handle_turn(agent, c2, "Why did attempt 2 fail?")
    assert len(seen) == 1 and "attempt 2" in seen[0]["message"]

    addr_agent = SimpleNamespace(dialogue=True, provider_label="Gemini", run=AsyncMock(
        return_value=SimpleNamespace(output=Decision(language="en", intent="address_update"))))
    c3 = Conversation("id3", "awb3", slots={"city": "Pune"})
    ans = await handle_turn(addr_agent, c3, "Move it to 42 MG Road near Metro 411001")
    assert c3.pending.address.pincode == "411001" and "42 MG Road" in ans


async def test_bedrock_retry_and_failed_row_does_not_break_estimated_usd(monkeypatch):
    monkeypatch.setattr("dellivery_ndr.agent.bedrock.retry_delay", lambda *_: 0)
    calls = 0

    def handler(_):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, text="busy")
        if calls == 2:
            return httpx.Response(200, json={
                "choices": [{"message": _call("switch_to_prepaid", language="en")}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            })
        return httpx.Response(400, text="bad")

    store = Store(":memory:")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = bedrock.LiveBedrock(client, store.db, limit=10)
        assert (await agent.run("ok prompt", timeout=1)).output.intent == "prepaid"
        with pytest.raises(bedrock.AgentRunError):
            await agent.run("bad prompt", timeout=1)
        assert agent.estimated_usd() == pytest.approx((100 * 0.18 + 20 * 1.41) / 1e6)
        assert agent.usage() == dict(attempts=2, cache_hits=0, failed_attempts=1, limit=10, reported_tokens=120)
    store.db.close()


async def test_live_gemini_cache_limit_fallback_and_select_agent():
    store = Store(":memory:")
    fake_inner = SimpleNamespace(run=AsyncMock(return_value=SimpleNamespace(
        output=Decision(language="en", intent="prepaid"),
        usage=lambda: SimpleNamespace(input_tokens=80, output_tokens=15),
    )))
    live = LiveGemini(AgentConfig(gemini_api_key="g", llm_provider="gemini", llm_call_limit=1), store.db, agent=fake_inner)
    assert (await live.run("hello", timeout=1)).output.intent == "prepaid"
    assert (await live.run("hello", timeout=1)).output.intent == "prepaid"
    assert fake_inner.run.await_count == 1
    assert live.usage() == dict(attempts=1, cache_hits=1, failed_attempts=0, limit=1, reported_tokens=95)
    with pytest.raises(Exception, match="limit"):
        await live.run("other", timeout=1)

    broken = SimpleNamespace(dialogue=True, provider_label="Bedrock",
                             run=AsyncMock(side_effect=TimeoutError()), usage=lambda: {"attempts": 1})
    fb = FallbackAgent(broken, live)
    assert (await fb.run("hello", timeout=1)).output.intent == "prepaid"
    assert fb.usage()["fallbacks"] == 1 and fb.usage()["secondary"]["cache_hits"] == 2
    assert select_agent(AgentConfig(llm_provider="offline", bedrock_token="b", gemini_api_key="g"), store.db) is None
    assert isinstance(select_agent(AgentConfig(llm_provider="bedrock", bedrock_token="b"), store.db), bedrock.LiveBedrock)
    with pytest.raises(ValueError, match="Unknown LLM_PROVIDER"):
        select_agent(AgentConfig(llm_provider="bogus"), store.db)
    store.db.close()


def test_healthz_and_duck_typed_metrics():
    cfg = Config(agent=AgentConfig(llm_provider="offline"), database=":memory:",
                 tms=TmsConfig(default_key=""), ops_password="demo")
    with TestClient(create_app(cfg)) as client:
        assert client.get("/healthz").json() == {"ok": True, "provider": "Offline"}
        client.app.state.desk.agent = SimpleNamespace(
            provider_label="Gemini",
            usage=lambda: {"attempts": 2, "cache_hits": 1, "failed_attempts": 0, "limit": 500, "reported_tokens": 50},
            estimated_usd=lambda: None,
        )
        assert client.get("/healthz").json() == {"ok": True, "provider": "Gemini"}
        metrics = client.get("/api/metrics", auth=("desk", "demo")).json()
        assert metrics["provider"] == "Gemini" and metrics["usage"]["attempts"] == 2


async def test_service_refreshes_parcel_only_when_forced_or_stale():
    tms = AsyncMock()
    tms.get_shipment.return_value = Shipment(awb="AWB1", payment_mode="PREPAID", status="PAID", cod_amount=0)
    desk = Desk(Store(":memory:"), tms, "tenant")
    c = await desk.start(NdrEvent("1", "AWB1", cod_amount=500, payment_mode="COD"), "tenant")
    await desk.receive(c, "tomorrow morning")
    tms.get_shipment.assert_not_awaited()
    await desk.receive(c, "what is the payment status?")
    tms.get_shipment.assert_awaited_once_with("AWB1", "tenant")
    assert c.slots["parcel"]["payment_mode"] == "PREPAID"
    desk.store.db.close()
