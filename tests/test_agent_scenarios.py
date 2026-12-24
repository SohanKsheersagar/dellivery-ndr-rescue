from pathlib import Path
from unittest.mock import call

import pytest

from dellivery_ndr.types import Conversation, Outcome, OutcomeAction
with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts.dialogue_scenarios import LIMIT, SCENARIOS, Turn, score


@pytest.mark.parametrize(("tools", "calls", "phase", "expected"), [
    (["answer_question"], (), "collecting", []),
    (["switch_to_prepaid"], (), "collecting", ["tools"]),
    ([], (), "collecting", ["tools"]),
    (["answer_question", "switch_to_prepaid"], (), "collecting", ["tools"]),
    (["answer_question"], (call.set_prepaid("synthetic"),), "collecting", ["TMS calls"]),
    (["answer_question"], (), "confirming", ["phase"]),
])
def test_score_checks_tool_state_and_writes(tools, calls, phase, expected):
    turn = Turn("kon hai?", "answer_question")
    conversation = Conversation("test", "synthetic", phase=phase)
    events = [{"event": f"Tool · {tool}"} for tool in tools]
    failures = score(turn, conversation, events, calls, "I help with your Dellivery parcel.")
    assert [failure.split(" expected ", 1)[0] for failure in failures] == expected


def test_handoff_failure_cannot_score_as_a_success():
    turn = Turn("Can I talk to someone?", "handoff", takeover=True)
    conversation = Conversation("test", "synthetic", phase="collecting", takeover=True)
    events = [{"event": "Bedrock unavailable (TimeoutError) · assigned to ops"}]
    assert len(score(turn, conversation, events, (), "I'll get help.")) == 2


def test_scenario_suite_fits_the_live_attempt_budget():
    assert sum(turn.tool is not None for _, _, turns in SCENARIOS for turn in turns) <= LIMIT


def test_score_checks_collected_details():
    turn = Turn("After work", "arrange_redelivery", "confirming", "reattempt",
                date="2026-01-06", slot="evening")
    pending = Outcome(OutcomeAction.REATTEMPT, date="2026-01-06", slot="morning")
    conversation = Conversation("test", "synthetic", phase="confirming", pending=pending)
    failures = score(turn, conversation, [{"event": "Tool · arrange_redelivery"}], (), "Confirm?")
    assert failures == ["slot expected 'evening', got 'morning'"]
