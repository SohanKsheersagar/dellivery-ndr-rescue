import json
from unittest.mock import AsyncMock

import httpx
import pytest

from dellivery_ndr.agent.bedrock import LiveBedrock
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.types import Address, NdrEvent, OutcomeAction, ReasonCode


@pytest.fixture
async def address_chat():
    prompts, answers = [], []

    def infer(request):
        body = json.loads(request.content)
        prompts.append(body["messages"])
        tool = {"name": "answer_question", "arguments": json.dumps({
            "language": "en", "subject": "other", "answer": answers.pop(0),
        })}
        return httpx.Response(200, json={
            "choices": [{"message": {"tool_calls": [{"function": tool}]}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        })

    store = Store(":memory:")
    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(infer)) as client:
            tms = AsyncMock()
            tms.check_pincode.return_value = {"serviceable": True}
            tms.opt_out.return_value = None, False
            desk = Desk(store, tms, "tenant", LiveBedrock(client, store.db))
            chat = await desk.start(NdrEvent(
                "demo", "private-awb", reason_code=ReasonCode.ADDRESS_ISSUE,
                address=Address("Old Private Avenue", city="Bengaluru"),
            ), "tenant")
            yield desk, chat, prompts, answers
    finally:
        store.db.close()


async def test_address_pincode_with_delivery_questions(address_chat):
    desk, chat, prompts, answers = address_chat
    turns = [
        ("Its 560010 and which delivery is it about?", "Dellivery could not deliver your parcel."),
        ("Which delivery is it about?", "I do not have the parcel contents to share here."),
        ("Dude what is this?", "Sorry for the confusion. A delivery attempt failed."),
        ("Who are you?", "I am Dellivery’s virtual delivery assistant."),
    ]
    answers.extend(answer for _, answer in turns)
    for question, answer in turns:
        assert await desk.receive(chat, question) == answer
        assert chat.phase == "collecting" and not chat.takeover
        assert chat.pending.action == OutcomeAction.ADDRESS_UPDATE
        assert chat.pending.address == Address("", city="Bengaluru", pincode="560010")
    assert [json.loads(messages[-1]["content"])["message"] for messages in prompts[1:]] == [
        "which delivery is it about", "dude what is this", "who are you",
    ]
    assert "which delivery is it about" in json.loads(prompts[0][-1]["content"])["message"]
    assert len(prompts) == 4
    for private in ("560010", "Old Private Avenue", "Bengaluru", "private-awb"):
        assert private.casefold() not in json.dumps(prompts).casefold()
    assert not desk.tms.method_calls


async def test_street_and_landmark_stay_local_between_questions(address_chat):
    desk, chat, prompts, answers = address_chat
    street, landmark = "Flat 7, Green Lane", "Central Library"
    await desk.receive(chat, "560010")
    await desk.receive(chat, street)
    assert not prompts

    intro = "I am Dellivery’s virtual delivery assistant."
    answers.append(intro)
    assert await desk.receive(chat, "Who are you?") == intro
    assert chat.pending.address == Address(street, city="Bengaluru", pincode="560010")

    assert street in await desk.receive(chat, landmark)
    assert chat.phase == "confirming"
    assert chat.pending.address == Address(street, landmark, "Bengaluru", "560010")
    assert len(prompts) == 1
    for private in ("560010", "green lane", "central library"):
        assert private not in json.dumps(prompts).casefold()
    desk.tms.check_pincode.assert_awaited_once_with("560010", "tenant")
    desk.tms.update_address.assert_not_awaited()


async def test_stop_during_address_collection_never_calls_model(address_chat):
    desk, chat, prompts, _ = address_chat
    await desk.receive(chat, "560010")
    assert chat.pending.address.pincode == "560010"

    assert await desk.receive(chat, "STOP") == ""
    assert await desk.receive(chat, "Who are you?") == ""
    assert chat.phase == "opted_out" and not prompts
    desk.tms.opt_out.assert_awaited_once_with("private-awb", "tenant")
    desk.tms.update_address.assert_not_awaited()


async def test_lookup_resolves_locally_not_in_cache(address_chat):
    desk, chat, prompts, _ = address_chat
    chat.brand = "Test Merchant"

    def lookup(request):
        prompts.append(request.content.decode())
        tool = {"name": "answer_question", "arguments": json.dumps({
            "language": "en", "subject": "which_parcel", "answer": "I can look that up.",
        })}
        return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [{"function": tool}]}}],
                                        "usage": {"prompt_tokens": 10, "completion_tokens": 8}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(lookup)) as client:
        desk.agent = LiveBedrock(client, desk.store.db)
        first = await desk.receive(chat, "Its 560010 and which delivery is it about?")
        second = await desk.receive(chat, "Which delivery is it about?")
    for answer in (first, second):
        assert "Test Merchant" in answer and "private-awb" not in answer and "-awb" in answer
    assert first != second
    assert chat.pending.address.pincode == "560010"
    assert all(secret not in str(prompts) for secret in ("560010", "Test Merchant", "private-awb"))
    assert not desk.tms.method_calls


async def test_asking_who_is_speaking_before_lookup(address_chat):
    desk, chat, prompts, answers = address_chat
    await desk.receive(chat, "560010")
    answers.append("I am Dellivery's virtual assistant.")
    assert "virtual assistant" in await desk.receive(chat, "Who are you?")
    assert chat.pending.address.pincode == "560010" and not chat.pending.address.line1
    assert len(prompts) == 1 and "560010" not in str(prompts)
