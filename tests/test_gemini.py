from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from dellivery_ndr.agent.gemini import Decision
from dellivery_ndr.agent.policy import handle_turn
from dellivery_ndr.agent import policy
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.tms.endpoints import Tms
from dellivery_ndr.types import Conversation, Message, NdrEvent, Outcome, OutcomeAction


def model(**fields):
    values = dict(language="hinglish", intent="prepaid", day_offset=None, slot=None)
    result = SimpleNamespace(output=Decision(**(values | fields)))
    return SimpleNamespace(run=AsyncMock(return_value=result))


async def test_semantic_turn_and_local_confirmation(monkeypatch):
    monkeypatch.setattr(policy, "intent_for", lambda _: pytest.fail("Used offline classifier"))
    agent = model()
    tms = AsyncMock(spec=Tms)
    tms.set_prepaid.return_value = (None, False)
    desk = Desk(Store(":memory:"), tms, agent=agent)
    c = await desk.start(NdrEvent("1234", "AWB_SECRET"), "key")
    c.messages.append(Message("customer", "private transcript", "now"))
    await desk.receive(c, "Bhai mummy ghar pe hongi but unke paas cash nahi hoga kuch aur option hai?")
    prompt = agent.run.await_args.args[0]
    assert "AWB_SECRET" not in prompt and "private transcript" not in prompt
    assert c.language == "hinglish" and c.phase == "confirming"
    assert not tms.method_calls
    await desk.receive(c, "haan")
    agent.run.assert_awaited_once()
    tms.set_prepaid.assert_awaited_once_with("AWB_SECRET", "key")
    desk.store.db.close()


async def test_private_details_never_reach_provider():
    agent = model()
    for text in ("STOP", "Call +91 90000 11111", "Flat 7, Elm St, near Library, 411001"):
        await handle_turn(agent, Conversation("id", "awb"), text)
    agent.run.assert_not_awaited()
    c = Conversation("id", "awb", slots={"city": "Sometown"})
    await handle_turn(agent, c, "My email is zed@example.com and I prefer prepaid")
    prompt = agent.run.await_args.args[0].casefold()
    assert "zed@example.com" not in prompt and "[email]" in prompt and "sometown" not in prompt
    await handle_turn(agent, Conversation("id", "awb"), "Call me at +91 90000 11111 for prepaid")
    phone_prompt = agent.run.await_args.args[0].casefold()
    assert "90000" not in phone_prompt and "11111" not in phone_prompt and "[phone]" in phone_prompt


@pytest.mark.parametrize("offset", [-1, 4, 6, 99999999999])
async def test_model_cannot_book_invalid_date(offset):
    c = Conversation("id", "awb", slots={"today": "2026-12-21"})
    agent = model(intent="reattempt", day_offset=offset, slot="morning")
    await handle_turn(agent, c, "Please come back later")
    assert c.phase == "collecting" and not c.pending.date


async def test_model_failure_cancels_pending_confirmation():
    agent = model()
    agent.run.side_effect = TimeoutError
    c = Conversation("id", "awb", phase="confirming", pending=Outcome(OutcomeAction.RTO))
    assert await handle_turn(agent, c, "Actually please wait")
    assert c.takeover and c.pending is None and c.phase != "ready"


def test_model_cannot_authorize_writes_or_supply_unsafe_copy():
    with pytest.raises(ValidationError):
        model(intent="confirm", reply="Free delivery")


def test_docker_literal_quotes(monkeypatch):
    from dellivery_ndr.config import _env

    monkeypatch.setenv("GEMINI_MODEL", '"gemini-3.5-flash-lite"')
    assert _env("GEMINI_MODEL", "") == "gemini-3.5-flash-lite"


@pytest.mark.parametrize("question", ["ஆன்லைனில் செலுத்தலாமா?", "ஆன்லைனில் கட்டலாமா?"])
async def test_tamil_payment_question_reaches_model_without_private_data(question):
    import json
    agent = model(language="ta")
    c = Conversation("id", "awb", language="ta")
    answer = await handle_turn(agent, c, question)
    prompt = json.loads(agent.run.await_args.args[0])
    assert prompt["message"] == question
    assert "ஆம்" in answer and c.phase == "confirming"
    private = model()
    await handle_turn(private, Conversation("id", "awb"), question + " 9000011111")
    private.run.assert_not_awaited()


async def test_live_gemini_timeout_and_run_usage_property():
    import warnings
    import httpx
    from pydantic_ai.exceptions import PydanticAIDeprecationWarning
    from pydantic_ai.usage import RunUsage
    from dellivery_ndr.agent.providers import LiveGemini
    from dellivery_ndr.config import AgentConfig

    store = Store(":memory:")
    live_default = LiveGemini(AgentConfig(gemini_api_key="g", llm_provider="gemini"), store.db)
    try:
        assert live_default.http_client.timeout == httpx.Timeout(20.0, connect=5.0)
    finally:
        await live_default.aclose()

    fake_inner = SimpleNamespace(run=AsyncMock(return_value=SimpleNamespace(
        output=Decision(language="en", intent="out_of_scope"),
        usage=RunUsage(input_tokens=120, output_tokens=30),
    )))
    live = LiveGemini(AgentConfig(gemini_api_key="g", llm_provider="gemini"), store.db, agent=fake_inner)
    with warnings.catch_warnings():
        warnings.simplefilter("error", PydanticAIDeprecationWarning)
        res = await live.run("hello", timeout=20)
    assert res.output.intent == "out_of_scope"
    assert live.usage()["reported_tokens"] == 150
    store.db.close()
