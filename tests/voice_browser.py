"""Run with Python Playwright and local Chrome. All HTTP responses are fixtures."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "src/dellivery_ndr/console"
ORIGIN = "http://dellivery.test"
CHAT = ORIGIN + "/chat#" + "A" * 32
FIXTURE = """
  window.voiceEvents = [];
  window.Audio = class {
    constructor(url) { this.url = url; }
    play() { voiceEvents.push(this.url); return Promise.resolve(); }
    pause() { voiceEvents.push("paused"); }
  };
  Object.defineProperty(window, "speechSynthesis", { value: {
    getVoices: () => [
      { lang: "hi-IN", localService: true },
      { lang: "ta-IN", localService: false },
    ],
    speak: (utterance) => voiceEvents.push(utterance.lang),
    cancel: () => voiceEvents.push("canceled"),
  } });
  window.SpeechSynthesisUtterance = class {
    constructor(text) { this.text = text; }
  };
"""


def run(page):
    state = {"phase": "opening", "messages": [], "blocked": False, "voice_reminder": None}

    def provide(route):
        path = urlsplit(route.request.url).path
        if path == "/chat":
            return route.fulfill(path=ROOT / "chat.html")
        if path.startswith("/static/"):
            return route.fulfill(path=ROOT / Path(path).name)
        if path.endswith("/messages"):
            assert route.request.post_data_json == {"text": "STOP"}
            state.update(phase="opted_out", blocked=True, voice_reminder=None)
            return route.fulfill(json={"messages": []})
        if path.startswith("/api/chat/"):
            return route.fulfill(json=state)
        route.abort()

    page.add_init_script(FIXTURE)
    page.route(ORIGIN + "/**", provide)
    panel = page.locator("#voice")
    answer = panel.get_by_role("button", name="Answer")
    decline = panel.get_by_role("button", name="Decline")
    caption = panel.locator("#voice-caption")

    def offer(reminder_id, language="en", audio_url=None):
        state.update(voice_reminder=dict(id=reminder_id, text="Synthetic reminder",
                                         language=language, audio_url=audio_url))

    page.goto(CHAT)
    expect(page.locator("#composer")).to_be_visible()
    expect(panel).to_be_hidden()

    offer("declined")
    expect(answer).to_be_visible()
    decline.click()
    expect(panel).to_be_hidden()
    page.reload()
    expect(page.locator("#composer")).to_be_visible()
    expect(panel).to_be_hidden()
    assert page.evaluate("voiceEvents") == []

    offer("accepted", "hinglish", "/static/voice-hinglish.wav")
    answer.click()
    expect(caption).to_have_text("Synthetic reminder")
    assert page.evaluate("voiceEvents") == ["/static/voice-hinglish.wav"]
    state["voice_reminder"] = None
    expect(panel).to_be_hidden()
    assert page.evaluate("voiceEvents.at(-1)") == "paused"

    offer("local", "hi", "https://outside.test/audio.wav")
    answer.click()
    assert page.evaluate("voiceEvents.at(-1)") == "hi-IN"
    page.locator("#text").fill("STOP")
    page.locator("#send").click()
    expect(page.locator("#notice")).to_contain_text("opted out")
    expect(panel).to_be_hidden()
    assert page.evaluate("voiceEvents.at(-1)") == "canceled"

    state.update(phase="opening", blocked=False)
    offer("unavailable", "ta")
    page.reload()
    answer.click()
    expect(caption).to_have_text("Synthetic reminder")
    expect(panel.get_by_role("status")).to_have_text("Voice audio is unavailable on this device.")
    assert page.evaluate("voiceEvents") == []


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        try:
            run(browser.new_page())
        finally:
            browser.close()
    print("PASS voice reminder ring, decline, accept, cancellation and readable fallback")
