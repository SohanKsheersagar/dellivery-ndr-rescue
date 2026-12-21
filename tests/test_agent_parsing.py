import json
from datetime import date
from pathlib import Path

import pytest

from dellivery_ndr.agent.address import find_pincode, parse_address
from dellivery_ndr.agent.dates import (
    next_reattempt_date,
    parse_day_offset,
    parse_slot,
    reattempt_date,
)
from dellivery_ndr.agent.language import detect_language, pick_language
from dellivery_ndr.types import Language

PILOT = Path(__file__).parents[1] / "1797832543967-dellivery_pack_v1"


@pytest.mark.parametrize(("text", "language"), [
    ("I will pay cash", Language.EN),
    ("Please deliver tomorrow", Language.EN),
    ("kal morning delivery karna", Language.HINGLISH),
    ("online pay karna hai", Language.HINGLISH),
    ("कल आना", Language.HI),
    ("நாளை வரவும்", Language.TA),
])
def test_language_switch(text, language):
    assert detect_language(text, "ta" if language != Language.TA else "hi") == language


def test_ambiguous_replies_preserve_language():
    assert pick_language(["kal bhejo", "ok", "123456", "👍"], "en") == Language.HINGLISH
    assert detect_language("STOP", "hi") == Language.HI
    assert detect_language("", "unknown") == Language.EN


def test_house_number_and_street_survive_pin_extraction():
    address = parse_address("1204 Pine Street, near library, pin 12345")
    assert address.line1 == "1204 Pine Street"
    assert address.landmark == "library"
    assert not address.pincode
    assert find_pincode("1234567890") is None


def test_booking_window():
    thursday = date(2026, 12, 17)
    for offset in (-1, 3, 4):
        with pytest.raises(ValueError):
            reattempt_date(offset, thursday)
    assert reattempt_date(2, thursday) == date(2026, 12, 19)
    assert next_reattempt_date(date(2026, 12, 20)) == date(2026, 12, 21)


@pytest.mark.skipif(not (PILOT / "sample_conversations.jsonl").exists(), reason="Private pilot pack absent")
def test_pilot_parsing():
    failures = []
    with (PILOT / "sample_conversations.jsonl").open(encoding="utf-8") as samples:
        for number, row in enumerate(samples, 1):
            case = json.loads(row)
            gold = case["gold"]
            turns = case["customer_turns"]
            if "slot" in gold:
                if (parse_day_offset(turns[0]), parse_slot(turns[0])) != (
                    gold["day_offset"], gold["slot"]
                ):
                    failures.append((number, "schedule"))
            if "line1" in gold:
                address = parse_address(turns[0])
                if (address.line1, address.landmark) != (gold["line1"], gold["landmark"]):
                    failures.append((number, "address"))
                pin = address.pincode
                if gold["must_reject_pincode"]:
                    if pin:
                        failures.append((number, "invalid pin accepted"))
                    pin = find_pincode(turns[1])
                if pin != gold["pincode"]:
                    failures.append((number, "pincode"))
    assert not failures
