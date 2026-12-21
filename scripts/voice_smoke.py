"""Run against an isolated local Docker test with a ten-second reminder."""
import argparse
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

from sandbox import sandbox


def verify(url, out):
    key = sandbox("sandbox/tenants", {"name": "synthetic-voice"})["api_key"]
    awb = sandbox("sandbox/ndr", dict(reason_code="CUSTOMER_NOT_REACHABLE", language="en",
                                      customer_name="Pilot Test"), key)["awb"]
    started = httpx.post(url + "/api/eval/conversations", timeout=60,
                         json=dict(awb=awb, tms_api_key=key)).raise_for_status().json()
    cid = started["conversation_id"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        chat = browser.new_page(viewport={"width": 390, "height": 844})
        chat.goto(url + "/chat#" + cid)
        chat.locator("#text").click()
        expect(chat.locator("#voice-answer")).to_be_visible(timeout=26000)
        with chat.expect_response("**/static/voice-en.wav") as response:
            chat.locator("#voice-answer").click()
        assert response.value.ok
        expect(chat.locator("#voice-caption")).to_be_visible()
        out.mkdir(exist_ok=True, parents=True)
        chat.screenshot(path=out / "voice.png")
        expect(chat.locator("#voice-status")).to_have_text("Voice reminder ended.", timeout=9000)
        chat.locator("#voice-end").click()
        chat.reload()
        expect(chat.locator(".bubble")).to_have_count(2)
        expect(chat.locator("#voice")).to_be_hidden()
        browser.close()
    print("PASS  Answered browser call, real audio ended and no second ring on reload")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--port", type=int, default=8084)
    parser.add_argument("--out", type=Path, default=Path("eval-results/browser"))
    args = parser.parse_args()
    verify(f"http://127.0.0.1:{args.port}", args.out)
