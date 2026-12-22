"""Opt-in verification of both eval hooks against synthetic TMS shipments."""
import argparse
import json
from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from sandbox import sandbox

HOOK = "/api/eval/conversations"
CASES = {
    "reattempt": ("FUTURE_DELIVERY_REQUESTED", "hinglish"),
    "address": ("ADDRESS_ISSUE", "en"),
    "rto": ("CUSTOMER_REFUSED", "hi"),
    "prepaid": ("COD_NOT_READY", "ta"),
    "stop": ("CUSTOMER_NOT_REACHABLE", "en"),
}


def check_timeline(before, after, report):
    report["stage"] = "timeline"
    previous, current = (
        Counter(row["event"] for row in state.get("timeline") or [])
        for state in (before, after)
    )
    added = current - previous
    report["new_events"] = added.total()
    assert previous <= current and all(count == 1 for count in added.values())


def verify(client, case, report):
    reason, language = CASES[case]
    report["stage"] = "seed"
    # Isolate consent and the sandbox's per-key request budget.
    key = sandbox("sandbox/tenants", {"name": f"synthetic-{case}"})["api_key"]
    awb = sandbox("sandbox/ndr", dict(reason_code=reason, language=language,
                                      customer_name="Pilot Test"), key)["awb"]

    def shipment():
        return sandbox("shipments/" + awb, key=key)

    report["stage"] = "opening"
    before = shipment()
    chat = client.post(HOOK, json=dict(awb=awb, tms_api_key=key)).raise_for_status().json()
    assert chat["messages"][0]["text"]
    path = f"{HOOK}/{chat['conversation_id']}/messages"

    def send(text):
        return client.post(path, json={"text": text}).raise_for_status().json()["messages"]

    if case == "stop":
        assert not before["opted_out"]
        report["stage"] = "opt_out"
        assert send("STOP") == []
        after = shipment()
        assert after["opted_out"] is True
        check_timeline(before, after, report)
        report["stage"] = "suppression"
        assert send("hello") == []
        return

    report["stage"] = "proposal"
    if case == "reattempt":
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        offset = 2 if today.weekday() == 5 else 1
        day = (today + timedelta(days=offset)).isoformat()
        when = "parso" if offset == 2 else "kal"
        request, yes = f"{when} shaam ko delivery kar do", "haan"
        expected = (day, "shaam", "haan")
        assert not before.get("next_attempt")
    elif case == "address":
        pin = before["address"]["pincode"]
        assert sandbox(f"pincodes/{pin}", key=key)["serviceable"] is True
        expected = ("Flat 7, Pilot Road", "Test Library", pin)
        request, yes = f"Update my address to {expected[0]}, near {expected[1]}, PIN {pin}", "yes"
    elif case == "rto":
        request, yes = "मुझे यह पार्सल नहीं चाहिए, वापस भेज दो", "हाँ"
        expected = ("वापस", "हाँ")
        assert "RTO" not in before["status"].upper()
    else:
        request, yes = "ஆன்லைனில் செலுத்தலாமா?", "ஆம்"
        expected = ("ஆன்லைன்", "ஆம்")
        assert before["payment_mode"] == "COD"

    prompt = send(request)[0]["text"]
    assert all(word in prompt for word in expected)
    report["stage"] = "before_confirmation"
    pending = shipment()
    for field in ("next_attempt", "address", "status", "payment_mode", "opted_out", "timeline"):
        assert before.get(field) == pending.get(field)
    report["stage"] = "confirmation"
    assert send(yes)[0]["text"]
    report["stage"] = "write_back"
    after = shipment()
    if case == "reattempt":
        assert after["next_attempt"]["date"] == day
        assert after["next_attempt"]["slot"] == "evening"
        report.update(date_ist=day, slot="evening")
    elif case == "address":
        assert tuple(after["address"][k] for k in ("line1", "landmark", "pincode")) == expected
    elif case == "rto":
        assert "RTO" in after["status"].upper()
    else:
        assert after["payment_mode"] == "PREPAID_PENDING"
    check_timeline(before, after, report)


def run(client):
    results = {}
    for case, (_, language) in CASES.items():
        report = results[case] = {"language": language, "passed": False}
        try:
            verify(client, case, report)
        except httpx.HTTPStatusError as exc:
            report["http_status"] = exc.response.status_code
        except Exception as exc:
            # Never print request URLs, shipment values, message bodies or tenant keys.
            report["error"] = type(exc).__name__
        else:
            report.pop("stage")
            report["passed"] = True
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True,
                        help="Create synthetic sandbox tenants and allow paid inference")
    parser.add_argument("--port", type=int, default=8082)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Verification requires Python assertions")
    with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=120, trust_env=False) as app:
        results = run(app)
    print(json.dumps(results, indent=2))
    raise SystemExit(0 if all(case["passed"] for case in results.values()) else 1)
