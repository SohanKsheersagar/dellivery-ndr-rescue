# Browser voice reminder

Leave a new customer chat open without replying. At the reminder deadline
(`REMINDER_DELAY_S`, 30 minutes by default), the chat shows an incoming call
with **Answer** and **Decline**. Choose **Answer** to hear the reminder and see
its transcript. Continue the conversation by typing in the chat. The call and
its transcript use the same single reminder. If the customer still has not
replied by the next deadline, the conversation goes to the NDR desk.

The Docker image serves four recordings of the standard reminder from the same
app. English uses Kokoro. Hindi, Hinglish, and Tamil use eSpeak NG recordings.
Warm brand reminders and failed recordings use a matching local device voice
when available. The transcript remains readable without audio. Browsers may
mute the ringtone until the customer interacts with the page. **Answer** starts
playback on demand.

Keep the chat visible for the incoming call. The reminder respects opt-out,
desk takeover, and conversation closure. The page stops an active reminder
when it learns the call is no longer eligible. The browser flow needs no phone
provider, microphone, external speech API, or customer data in the recordings.

For a quick pilot walkthrough, start the app with `REMINDER_DELAY_S=10`, open
a fresh customer chat, and wait for the call before replying. A browser
regression with fixture responses runs through `python tests/voice_browser.py`
with Python Playwright and Chrome installed.
