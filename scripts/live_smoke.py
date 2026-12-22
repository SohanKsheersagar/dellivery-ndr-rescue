"""Opt-in Playwright test against a local app, Mumbai Bedrock and the TMS sandbox."""
import argparse
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from playwright.sync_api import expect, sync_playwright

from sandbox import sandbox

CASES = [
    ("COD_NOT_READY", "en"),
    ("FUTURE_DELIVERY_REQUESTED", "hinglish"),
    ("CUSTOMER_NOT_REACHABLE", "hi"),
    ("ADDRESS_ISSUE", "ta"),
    ("CUSTOMER_REFUSED", "en"),
]


def seed(url, key):
    shipments = []
    for reason, language in CASES:
        awb = sandbox("sandbox/ndr", dict(reason_code=reason, language=language,
                                          customer_name="Pilot Test"), key)["awb"]
        result = httpx.post(url + "/api/eval/conversations", timeout=60,
                            json=dict(awb=awb, tms_api_key=key)).raise_for_status()
        assert result.json()["messages"]
        shipments.append(awb)
    return shipments


def select(desk, awb):
    desk.locator("#search").fill(awb)
    desk.get_by_role("button", name=awb, exact=True).click()
    expect(desk.locator("#detail-awb")).to_have_text(awb)
    desk.locator("#search").clear()


def send(chat, text):
    bubbles = chat.locator(".bubble")
    before = bubbles.count()
    chat.locator("#text").fill(text)
    chat.locator("#send").click()
    expect(bubbles).to_have_count(before + 2, timeout=60000)


def run(browser, url, password, out):
    auth = {"origin": url, "username": "desk", "password": password}
    ctx = browser.new_context(http_credentials=auth, viewport={"width": 1480, "height": 1120})
    desk = ctx.new_page()
    desk.goto(url)
    expect(desk.locator("#provider")).to_have_text("Bedrock")
    contacted = int(desk.locator("#contacted").inner_text())
    resolved = int(desk.locator("#resolved").inner_text())
    rescued = int(desk.locator("#rescued").inner_text().split()[0])
    key = sandbox("sandbox/tenants", {"name": "bedrock-synthetic-preview"})["api_key"]
    awbs = seed(url, key)
    desk.locator("#refresh").click()
    expect(desk.locator("#contacted")).to_have_text(str(contacted + len(awbs)))
    desk.locator("#language").select_option("hi")
    expect(desk.locator("#rows")).to_contain_text(awbs[2])
    expect(desk.locator("#rows")).not_to_contain_text(awbs[0])
    desk.locator("#language").select_option("")
    expect(desk.locator("#rows")).to_contain_text(awbs[0])
    select(desk, awbs[2])
    desk.locator("#toggle-owner").click()
    expect(desk.locator("#approved")).to_be_visible()
    desk.locator("#approved button").click()
    expect(desk.locator("#messages .bubble")).to_have_count(2)
    desk.locator("#toggle-owner").click()
    expect(desk.locator("#approved")).to_be_hidden()
    print("PASS  Language filter, search, takeover, approved reply and resume")
    select(desk, awbs[0])
    chat = ctx.new_page()
    chat.set_viewport_size({"width": 390, "height": 844})
    chat.goto(url + desk.locator("#customer-link").get_attribute("href"))
    expect(chat.locator(".bubble")).to_have_count(1)
    send(chat, "Can I pay online?")
    expect(chat.locator(".bubble").last).to_contain_text("confirm")
    path = "shipments/" + awbs[0]
    assert sandbox(path, key=key)["payment_mode"] == "COD"
    send(chat, "yes")
    assert sandbox(path, key=key)["payment_mode"] == "PREPAID_PENDING"
    print("PASS  Sandbox COD before confirmation, PREPAID_PENDING after confirmation")
    expect(chat.locator("#composer")).to_be_hidden()
    assert chat.evaluate("document.documentElement.scrollWidth <= innerWidth")
    out.mkdir(exist_ok=True, parents=True)
    chat.screenshot(path=out / "customer.png")
    desk.bring_to_front()
    desk.locator("#refresh").click()
    expect(desk.locator("#detail-status")).to_have_text("Resolved")
    expect(desk.locator("#resolved")).to_have_text(str(resolved + 1))
    noun = "shipment" if rescued == 0 else "shipments"
    expect(desk.locator("#rescued")).to_have_text(f"{rescued + 1} {noun} rescued")
    expect(desk.locator("#events")).to_contain_text("Bedrock · Prepaid")
    expect(desk.locator("#events")).to_contain_text("COD not ready")
    expect(desk.locator("#events")).to_contain_text("TMS saved")
    desk.locator("#events").evaluate("el => el.scrollTop = el.scrollHeight")
    desk.evaluate("window.scrollTo(0, 0)")
    desk.screenshot(path=out / "desk.png", full_page=True)
    print("PASS  Mobile chat, Bedrock timeline, desk metrics and TMS write")
    print(desk.locator("#usage").inner_text())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True,
                        help="Create synthetic sandbox cases and enable paid inference")
    parser.add_argument("--port", type=int, default=8082)
    parser.add_argument("--out", type=Path, default=Path("eval-results/browser"))
    args = parser.parse_args()
    load_dotenv(".env", interpolate=False)
    with sync_playwright() as p:
        run(p.chromium.launch(channel="chrome"), f"http://127.0.0.1:{args.port}",
            os.environ["OPS_PASSWORD"], args.out)
