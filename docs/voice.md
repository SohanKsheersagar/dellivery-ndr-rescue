# Browser voice reminder

Leave a new customer chat open without replying. At the reminder deadline
(`REMINDER_DELAY_S`, 30 minutes by default), the chat shows an incoming call
with **Answer** and **Decline**. Choose **Answer** to hear the reminder and see
its transcript. Continue the conversation by typing in the chat. The call and
its transcript use the same single reminder. If the customer still has not
replied by the next deadline, the conversation goes to the NDR desk.

The Docker image serves four recordings of the standard reminder from the same
app. English uses Kokoro. Hindi and Hinglish use Polly Kajal. Tamil uses Piper Rasa.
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

## Simulate a two-way reviewer call

Use only synthetic shipments. This opt-in feature runs separately from the timed
reminder. A reviewer opens an active shipment in the desk and selects **Simulate
voice call**, then **Answer**. Choose **Speak**, allow microphone access, say
“Please deliver tomorrow in the evening” and choose **Finish speaking**.
Review the [draft transcript](browser/transcription.png), correct it if needed
and press **Send** to hear the [agent response](browser/call.png). The simulation
uses the actual sandbox chat. Sending a confirmation can change the sandbox
shipment. No phone is dialed. The call ends on takeover, opt-out, closure or
when the tab is hidden. The final outcome remains visible in chat.

Use HTTPS or localhost for microphone access. The app accepts up to 15 seconds
of 16 kHz mono PCM per turn. Whisper runs on the demo server. Audio stays in
memory. Only submitted text enters the conversation. Normal privacy filtering
applies before model inference. Bedrock answers questions and proposes actions through the same
tools as chat. English uses Kokoro. Tamil uses the
[CC BY 4.0 Rasa female voice by tinisoft](https://huggingface.co/tinisoft/piper-ta_IN-rasa_female-medium)
trained on AI4Bharat Rasa. The image downloads the pinned model and configuration.
Hindi and Hinglish use Polly Kajal through a restricted API Gateway endpoint.
Only eligible outgoing text goes to Polly. Customer audio and personal address
confirmations stay on the host. eSpeak NG handles local fallback.
Kajal reserves characters before sending, including failed attempts. Its
SQLite cache persists through restarts. The 110,000 character limit is per
database. The local speech cache keeps up to 16 eligible clips in memory. Speech runs serially. Test English first. Mixed
language accuracy and latency vary.

### Optional Docker image

Use a local directory containing the two ONNX model folders
`whisper-small_timestamped` (quantized encoder and merged decoder) and
`Kokoro-82M-v1.0-ONNX` (fp32). Keep model weights out of Git.
BuildKit copies these local weights into the optional image.

```sh
docker build --target voice --build-context models=/path/to/models/onnx-community -t dellivery-ndr:voice .
docker run --rm --env-file .env -e EVAL_HOOKS=1 -e TMS_API_KEY= -p 127.0.0.1:8085:8080 -v voice-data:/data dellivery-ndr:voice
```

The standard image keeps the voice simulator disabled. On a native host,
set `SPEECH_HOME` to a directory with the above folders in `models/onnx-community`
and with `@huggingface/transformers@3.8.1` and `kokoro-js@1.2.1` installed
in its node_modules. Node.js and espeak-ng must be on PATH. Both the runtime
and `EVAL_HOOKS=1` are required. Keep reviewer access private and disable
sandbox routes after review.
