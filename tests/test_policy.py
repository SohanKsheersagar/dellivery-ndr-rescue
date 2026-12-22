import pytest

from dellivery_ndr.agent.intent import classify
from dellivery_ndr.agent.policy import opening, reply, respond
from dellivery_ndr.types import Conversation, Language, OutcomeAction as Action, ReasonCode, Slot


@pytest.fixture
def chat():
    return Conversation("id", "awb", slots={"today": "2026-12-21", "city": "Delhi"})


@pytest.mark.parametrize("language", Language)
def test_distinct_openings(language):
    openings = {opening(Conversation("id", "awb", reason=r, language=language)) for r in ReasonCode}
    assert len(openings) == len(ReasonCode)


@pytest.mark.parametrize(("request_text", "yes", "action", "language"), [
    ("please send it back", "yes, correct", Action.RTO, Language.EN),
    ("upi link bhejo", "haan sahi hai", Action.PREPAID, Language.HINGLISH),
    ("कल शाम को लाना", "हाँ, सही है", Action.REATTEMPT, Language.HI),
    ("ஆன்லைனில் செலுத்தலாமா?", "ஆம், சரி", Action.PREPAID, Language.TA),
])
def test_confirmation_in_customer_language(chat, request_text, yes, action, language):
    prompt = respond(chat, request_text)
    assert chat.language == language
    assert prompt and chat.phase == "confirming" and chat.pending.action == action
    assert respond(chat, yes) == ""
    assert chat.phase == "ready"


def test_local_model_abstains_when_uncertain():
    assert classify("send it back please") == "rto"
    assert classify("could you reschedule") == "reattempt"
    assert classify("how about the weather") == "redirect"


def test_corrections_require_new_confirmation(chat):
    assert respond(chat, "tomorrow") == reply(chat, "slot")
    assert "2026-12-22" in respond(chat, "morning")
    assert "evening" in respond(chat, "yes, evening instead")
    assert chat.phase == "confirming"
    assert chat.pending.slot == Slot.EVENING
    assert respond(chat, "no")
    assert respond(chat, "yes")
    assert chat.phase == "collecting" and chat.pending is None


@pytest.mark.parametrize("when", ["Sunday", "2026-12-27", "2026-12-32", "2026-12-20", "next week"])
def test_invalid_day_does_not_reuse_prior_date(chat, when):
    respond(chat, "tomorrow morning")
    assert respond(chat, when) == reply(chat, "day")
    assert respond(chat, "yes")
    assert chat.phase == "collecting" and chat.pending.date is None


def test_address_collected_across_turns_and_rejected_pin_replaced(chat):
    assert respond(chat, "My address is wrong. Flat 7, Hill Road") == reply(chat, "landmark")
    assert respond(chat, "near library") == reply(chat, "invalid_pin")
    assert "123456" in respond(chat, "123456")
    chat.pending.address.pincode = ""
    chat.phase = "collecting"
    assert respond(chat, "yes") == reply(chat, "invalid_pin")
    assert "654321" in respond(chat, "654321")
    assert chat.pending.address.to_payload() == {
        "line1": "Flat 7, Hill Road", "landmark": "library", "pincode": "654321", "city": "Delhi",
    }
    assert chat.phase == "confirming"


@pytest.mark.parametrize("text", ["I want my order", "please help", "don't cancel", "no prepaid",
                                   "I have not received this order", "are you sure?", "give me a discount"])
def test_ambiguous_or_unsafe_turn_cannot_authorize_return(chat, text):
    respond(chat, "cancel the order")
    assert respond(chat, text)
    assert chat.pending is None
    assert respond(chat, "yes") and chat.phase == "collecting"


def test_stop_overrides_pending_action(chat):
    respond(chat, "please cancel it")
    assert respond(chat, "STOP please") == ""
    assert chat.phase == "ready" and chat.pending.action == Action.OPT_OUT


def test_abuse_closes_politely_without_return(chat):
    assert respond(chat, "You idiots, stop wasting my time") == reply(chat, "close_politely")
    assert chat.phase == "closed" and chat.pending is None


@pytest.mark.parametrize("request_text", [
    "tomorrow evening, not morning",
    "tomorrow evening, not the day after tomorrow",
    "not morning, tomorrow evening",
    "kal subah nahi shaam ko aana",
    "कल सुबह नहीं शाम को आना",
    "நாளை காலை வேண்டாம் மாலை வரவும்",
])
@pytest.mark.parametrize("use_model", [False, True])
def test_excluded_timing_cannot_override_requested_slot(chat, request_text, use_model):
    from dellivery_ndr.agent.gemini import Decision
    decision = Decision(language="en", intent="reattempt", day_offset=1, slot="evening")
    respond(chat, request_text, decision if use_model else None)
    assert chat.phase == "confirming"
    assert (chat.pending.date, chat.pending.slot) == ("2026-12-22", "evening")


def test_negative_only_clears_previous_proposal(chat):
    respond(chat, "tomorrow morning")
    respond(chat, "not tomorrow")
    respond(chat, "yes")
    assert chat.phase != "ready"


def test_stop_distinguishes_outreach_from_delivery(chat):
    from dellivery_ndr.agent.intent import is_stop
    for text in ("No, STOP", "STOP!", "Please stop messaging", "No STOP", "stop please", "Stop delivery messages"):
        assert is_stop(text)
    assert not is_stop("Please stop delivery tomorrow, I want to reschedule")
    assert not is_stop("Don't stop")
