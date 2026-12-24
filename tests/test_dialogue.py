import json
from unittest.mock import AsyncMock

import httpx
import pytest

from dellivery_ndr.agent.bedrock import LiveBedrock
from dellivery_ndr.agent.tools import dispatch
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.types import NdrEvent


def call(name, **args):
    return {"tool_calls": [{"function": {"name": name, "arguments": json.dumps(args)}}]}


@pytest.mark.parametrize("bad", [
    {"tool_calls": []}, {"tool_calls": [{}, {}]},
    call("commit", language="en"),
    call("switch_to_prepaid", language="en", confirm=True),
    call("arrange_redelivery", language="en", day_offset=4),
    call("update_address", language="en", street="private"),
])
def test_invalid_or_privileged_tools_rejected(bad):
    with pytest.raises((ValueError, KeyError)):
        dispatch(bad)


async def test_persistent_context_and_no_consent_after_aside(tmp_path):
    replies = [
        call("arrange_redelivery", language="en", day_offset=1, slot="morning"),
        call("answer_question", subject="other", language="hinglish", answer="Main Dellivery ki virtual assistant hoon."),
        call("answer_question", subject="other", language="en", answer="Sorry, I meant your missed delivery."),
    ]
    prompts = []

    def infer(request):
        body = json.loads(request.content)
        assert body["tool_choice"] == "required"
        prompts.append(body["messages"])
        return httpx.Response(200, json={"choices": [{"message": replies.pop(0)}],
                                         "usage": {"prompt_tokens": 100, "completion_tokens": 20}})

    tms = AsyncMock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(infer)) as client:
        for i, text in enumerate(["tomorrow morning", "kon ho app?", "What are you speaking dude?"]):
            store = Store(str(tmp_path / "desk.sqlite"))
            desk = Desk(store, tms, "tenant", LiveBedrock(client, store.db))
            c = await desk.start(NdrEvent("demo", "secret"), "tenant")
            c.slots["today"] = "2026-12-21"
            answer = await desk.receive(c, text)
            if i == 0:
                assert c.phase == "confirming"
            if i == 1:
                assert "virtual" in answer and c.language == "hinglish"
            if i == 2:
                payload = json.loads(prompts[-1][-1]["content"])
                assert [entry["role"] for entry in prompts[-1]] == ["system", "user"]
                assert payload["recent"][-1]["asked"] == "kon ho app?"
                assert payload["message"] == "What are you speaking dude?"
                assert "Sorry" in answer and c.language == "en"
                assert c.pending.date == "2026-12-22"
                await desk.receive(c, "yes")
                assert c.phase == "confirming"
            store.db.close()
    assert not tms.method_calls and "secret" not in str(prompts)


@pytest.mark.parametrize("unsafe", ["Pay at https://fake.com", "Free delivery!", "Your slot is booked."])
async def test_no_unverified_claims(unsafe):
    msg = call("answer_question", subject="other", language="en", answer=unsafe)
    data = {"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 5}}
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=data))) as cli:
        store = Store(":memory:")
        desk = Desk(store, AsyncMock(), agent=LiveBedrock(cli, store.db))
        c = await desk.start(NdrEvent("demo", "secret"), "tenant")
        assert unsafe not in await desk.receive(c, "Who is this?")
        assert c.takeover and not desk.tms.method_calls
        store.db.close()
