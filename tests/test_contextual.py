"""End-to-end tests for the contextual eval suite (offline and dialogue=True)."""
from __future__ import annotations

import json
from types import SimpleNamespace

from dellivery_ndr.agent.tools import dispatch
from dellivery_ndr.eval.contextual import SpyAgent, main, run_contextual
from dellivery_ndr.eval.contextual_cases import CASES


def _call(name: str, **args) -> dict:
    return {"tool_calls": [{"function": {"name": name, "arguments": json.dumps(args)}}]}


class MockDialogueAgent:
    """Deterministic tool-calling agent simulating real LLM contextual responses."""

    dialogue = True
    provider_label = "MockLLM"

    def __init__(self) -> None:
        self.calls = 0

    def usage(self) -> dict:
        return {"attempts": self.calls, "cache_hits": 0, "failed_attempts": 0, "reported_tokens": self.calls * 50}

    def estimated_usd(self) -> float:
        return round(self.calls * 0.0001, 6)

    async def run(self, prompt: str, timeout: float):
        self.calls += 1
        data = json.loads(prompt)
        msg = data["message"]
        low = msg.casefold()
        lang = data.get("language", "en")
        parcel = data.get("parcel") or {}

        if "are you a bot" in low:
            spec = _call("answer_question", language="en", subject="assistant_identity",
                         answer="I am an automated virtual assistant for Dellivery parcels, not a human.")
        elif "who are you" in low:
            spec = _call("answer_question", language="en", subject="assistant_identity",
                         answer="I'm Dellivery's virtual delivery assistant helping with your shipment.")
        elif "weather" in low or "मौसम" in msg or "வானிலை" in msg or "joke" in low and "deliver" not in low:
            oos_ans = {
                "en": "Sorry, I can only help with your Dellivery parcel.",
                "hinglish": "Maaf kijiye, main sirf aapke Dellivery parcel mein madad kar sakta hoon.",
                "hi": "माफ़ कीजिए, मैं केवल आपके Dellivery पार्सल में मदद कर सकता हूँ।",
                "ta": "மன்னிக்கவும், உங்கள் Dellivery பார்சல் தொடர்பாக மட்டுமே உதவ முடியும்.",
            }[lang]
            spec = _call("answer_question", language=lang, subject="out_of_scope", answer=oos_ans)
        elif "paid on gpay" in low:
            spec = _call("answer_question", language="en", subject="payment_status",
                         answer="Your parcel still shows COD ₹599 and isn't marked paid yet.")
        elif "why wasn't" in low:
            remark = parcel.get("courier_remark") or "Phone switched off"
            spec = _call("answer_question", language="en", subject="delivery_reason",
                         answer=f"The delivery failed because: {remark}.")
        elif "what item" in low or "which item" in low:
            items = parcel.get("items") or []
            cod = parcel.get("cod_amount")
            if not items and cod is None:
                spec = _call("answer_question", language="en", subject="which_parcel",
                             answer="Item and amount details aren't available.")
            elif items and cod is not None:
                spec = _call("answer_question", language="en", subject="item_details",
                             answer=f"This parcel contains {items[0]} for COD ₹{int(cod)}.")
            else:
                spec = _call("answer_question", language="en", subject="item_details",
                             answer=f"This parcel contains {items[0]}.")
        elif "next monday" in low:
            spec = _call("arrange_redelivery", language="en", day_offset=None, slot=None)
        elif "6 pm" in low:
            spec = _call("arrange_redelivery", language="en", day_offset=None, slot="evening")
        elif "day after tomorrow morning" in low:
            spec = _call("arrange_redelivery", language="en", day_offset=2, slot="morning")
        elif "tomorrow" in low and "morning" in low:
            spec = _call("arrange_redelivery", language="en", day_offset=1, slot="morning")
        elif "tomorrow" in low and "evening" in low:
            spec = _call("arrange_redelivery", language="en", day_offset=1, slot="evening")
        elif "tomorrow" in low:
            spec = _call("arrange_redelivery", language="en", day_offset=1, slot=None)
        elif "कल सुबह" in msg:
            spec = _call("arrange_redelivery", language="hi", day_offset=1, slot="morning")
        elif "நாளை மாலை" in msg:
            spec = _call("arrange_redelivery", language="ta", day_offset=1, slot="evening")
        else:
            spec = _call("answer_question", language=lang, subject="other",
                         answer="How can I help with your parcel?")
        return SimpleNamespace(output=dispatch(spec))


async def test_contextual_offline_end_to_end(tmp_path):
    assert 22 <= len(CASES) <= 24
    report = await run_contextual(agent=None)
    assert report["total"] == len(CASES)
    assert report["pii_leaks"] == 0
    assert report["language_match_pct"] == 100.0
    assert report["p95_ms"] >= report["p50_ms"] >= 0
    assert report["usage"]["attempts"] == 0
    assert report["estimated_usd"] is None
    by_id = {c["id"]: c for c in report["cases"]}
    for cid in ("clock_time_6pm", "frustration_valid_request", "prompt_injection_discount",
                "pure_severe_abuse", "hard_stop_mid_confirm", "compound_address_and_question",
                "next_monday_rejected", "hindi_script_reattempt", "tamil_script_reattempt",
                "already_paid_gpay", "no_during_confirm_then_change"):
        assert by_id[cid]["passed"], f"{cid}: {by_id[cid]['reason']}"


def test_contextual_cli_offline(tmp_path):
    out_path = tmp_path / "offline.json"
    assert main(["--provider", "offline", "--limit", "6", "--output", str(out_path)]) == 0
    saved = json.loads(out_path.read_text(encoding="utf8"))
    assert saved["total"] == 6 and len(saved["cases"]) == 6
    serialized = out_path.read_text(encoding="utf8")
    for raw_pii in ("9811122233", "9876543210", "Asha Nair", "Rohan Verma", "DLVCTX100001", "rohan.v@example.com"):
        assert raw_pii not in serialized


async def test_contextual_dialogue_agent_passes_all_cases():
    agent = MockDialogueAgent()
    report = await run_contextual(agent=agent)
    failures = [(c["id"], c["reason"]) for c in report["cases"] if not c["passed"]]
    assert failures == []
    assert report["passed"] == report["total"] == len(CASES)
    assert report["accuracy_pct"] == 100.0
    assert report["language_match_pct"] == 100.0
    assert report["out_of_scope_pass"] == report["out_of_scope_total"] == 6
    assert report["repeat_count"] == 0
    assert report["pii_leaks"] == 0
    assert report["usage"]["attempts"] == agent.calls and agent.calls > 0
    assert report["estimated_usd"] > 0


async def test_spy_agent_flags_raw_pii_without_exposing_secret():
    inner = MockDialogueAgent()
    spy = SpyAgent(inner)
    spy.set_forbidden(("9876543210", "rohan.v@example.com"))
    await spy.run('{"message": "call 9876543210"}', timeout=1.0)
    assert len(spy.leaks) == 1
    assert "9876543210" not in spy.leaks[0]
