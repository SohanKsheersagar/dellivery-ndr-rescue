# Dellivery NDR Rescue

A single-worker FastAPI pilot with a live operations desk, private web chat,
SQLite history and idempotent TMS write-back. See the [discovery note](docs/discovery.md)
for pilot scope, targets and rollout risks. Start with the [verified walkthrough](docs/verification.md),
[per-brand controls](docs/brands.md) and [browser voice reminder](docs/voice.md).

![Rescue desk with confirmed sandbox write](docs/browser/results.png)

## Reviewer access

Open the [hosted reviewer desk](https://43.205.203.248/) and sign in as
`desk` using the demo password in the private submission. Open a synthetic
conversation from the desk or follow the sandbox setup below to create one.
Keep the reviewer password, model credentials, and TMS keys private.

## Feature status

| Feature | Pilot status |
| --- | --- |
| Customer web chat | English, Hinglish, Hindi, and Tamil. Includes a structured address form and opt-out. |
| TMS integration | Sandbox polling and idempotent reschedule, address, prepaid, return, and opt-out writes. |
| Ops desk | Queue filters, history, takeover, and rescue metrics. |
| Speech | Bundled reminder and simulated two-way calls on the reviewer deployment. |
| Evaluation | Exact evaluator routes behind `EVAL_HOOKS`, plus offline replay and synthetic live checks. |
| Next pilot step | Validate live courier outcomes and add an outbound customer channel. |

See [ARCHITECTURE.md](ARCHITECTURE.md) for the request flow, data model, and trade-offs.

## Run locally

Use Python 3.11+ from the repo root. The following starts a sandbox evaluation
instance with polling off. Keep this terminal open.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp -n .env.example .env
export OPS_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
echo "$OPS_PASSWORD"
export EVAL_HOOKS=1
dellivery-ndr
```

Open [the desk](http://localhost:8080/) and sign in with username `desk` and
the password printed above. The password protects operator APIs. A blank
password disables operator access. The app loads `.env` from the working directory. Exported values take precedence.

For a fresh tenant and a single synthetic chat, run this in another terminal
with the same virtual environment activated. Keep the key and chat URL private.

```sh
python - <<'PY'
import httpx
from scripts.sandbox import sandbox
key = sandbox("sandbox/tenants", {"name": "desk-pilot"})["api_key"]
ndr = sandbox("sandbox/ndr", {"reason_code": "COD_NOT_READY", "language": "en",
                     "customer_name": "Pilot Test"}, key)
root = "http://localhost:8080"
chat = httpx.post(root + "/api/eval/conversations", timeout=60,
                  json={"awb": ndr["awb"], "tms_api_key": key}).raise_for_status().json()
print(root + "/chat#" + chat["conversation_id"])
PY
```

Try “Can I pay online?” and confirm. Check the timeline and rescue count.
A new STOP message suppresses further outreach across shipments for that
contact within its tenant. The desk can take over, send reviewed localized
responses, retry an unconfirmed write or return control to the agent.

## Live agent

Set `AWS_BEARER_TOKEN_BEDROCK` and `AWS_REGION=ap-south-1` in the private
`.env` and restart. Bedrock takes precedence over Gemini. To switch back,
remove the AWS token and restart with `GEMINI_API_KEY` and `GEMINI_MODEL`.
With neither credential, the app uses the offline baseline.

The desk shows the provider, recorded attempts and reported tokens. The live
Bedrock request is capped at 8,192 serialized bytes and 220 output tokens.
SQLite reserves up to 500 uncached runs per database by default, including
failed runs. Each reservation permits up to three upstream attempts.
Cache hits reuse validated decisions without another model call. An exhausted
allowance or unavailable model transfers the conversation to ops.

The model receives the masked current message, safe parcel status and up to
six recent masked turns. Explicit new requests supersede prior proposals.
Typed tools propose changes or answer questions. Local code validates the
proposal, requires fresh confirmation and performs the write. Address form
fields, credentials, raw transcripts and contact details stay outside model
requests. Use synthetic data for the reviewer demo.

Run `PYTHONPATH=src python -m scripts.dialogue_scenarios --live` to test the
deployed reasoning path against six synthetic multi-turn scenarios. This uses
real Bedrock and mocked TMS writes, with up to 40 cumulative inference attempts
in a separate local evaluation ledger. Cached attempts are reported separately.
The 300-case assessment replay below uses the earlier classification path,
so its score does not measure these new tools.

The TMS client retries transient errors up to five attempts with exponential
backoff and equal jitter, honors 429 Retry-After and reuses the same write key.
Unconfirmed writes are visible for ops review. STOP suppresses locally even if
the TMS is down and the timer retries that write.

## Deployment

Set `TMS_API_KEY` to poll all open events for a pilot tenant. The initial
2,000-row sandbox import checks opt-out status before each new conversation.
At 30 requests per minute, allow at least 68 minutes for 40 pages and 2,000
shipment checks, plus retries. A failed check defers contact until a later poll. Browser chat is the
customer channel. A private chat link can be opened from the desk. The app
does not deliver WhatsApp notifications or distribute links externally.

Fill in `.env` from the example with an ops password and the desired TMS key.
Keep eval hooks off outside the sandbox. Use a TLS reverse proxy, redact
request paths and bodies, and mount private persistent storage. The DB contains
customer transcripts and addresses. Only one process should own it.
The default tenant key is read from the environment. Extra eval keys live in
memory and must be supplied via the start hook again after restart.
For a reviewer deployment, set `TMS_API_KEY` to a dedicated synthetic tenant
and `TMS_POLL=0` to retain write access for that tenant across restarts while
importing only the shipments explicitly started via the eval hook.

```sh
docker build -t dellivery-ndr .
docker run --rm --env-file .env -p 127.0.0.1:8080:8080 -v ndr-data:/data dellivery-ndr
```

| Route | Behavior |
| --- | --- |
| `POST /api/eval/conversations` | Accepts `awb` and `tms_api_key`, returns `conversation_id` and `messages` |
| `POST /api/eval/conversations/{id}/messages` | Accepts `text`, waits for TMS actions, returns `messages` |
| `GET /api/conversations` | Operator queue with client-side filters |
| `GET /api/conversations/{id}` | Transcript and shipment timeline |
| `POST /api/conversations/{id}/takeover` | Pause automation or send a reviewed command |
| `GET /api/metrics` | Contacted, resolved, rescue proxy, median minutes and estimated cost |

## Validation and limits

The public repository excludes client data. For the 300-case replay, place your
authorized sample file at `1797832543967-dellivery_pack_v1/sample_conversations.jsonl`.
Unit tests run without it and skip one pack-specific parsing check.

```sh
python -m pytest -q
python -m dellivery_ndr.eval.run
# Opt-in Gemini API calls against a limited replay with simulated TMS writes
python -m dellivery_ndr.eval.run --live --limit 5
```

For a paced live run, use `python -m dellivery_ndr.eval.paced` from the repo
root on macOS or Linux. This requires the Gemini key. It allows one request
start per minute, backs off on provider errors and stops after all 300 cases
or ten hours. It writes `eval-results/progress.json` and per-case outcomes
in `eval-results/results.json` after each case, without message content.
Times are UTC. If interrupted, rerun the same command to resume within the
original deadline. Use a new folder to compare a second run without changing the baseline, e.g.
`python -m dellivery_ndr.eval.paced --output eval-results/v2`. The same
folder resumes the same run. Progress reports language differences separately
from outcome accuracy. Case records distinguish proposed actions from actual
simulated writes. Provider retries use jittered exponential backoff and honor
Retry-After when available.
Daily provider quotas may still prevent completion.

The replay uses all 300 samples, a fixed Monday IST reference, simulated
writes and a serviceable lookup for well-formed PINs. It checks action,
date, slot, address, reminder and suppression behavior. STOP stays silent
per the project rules, even though the sample asks for an acknowledgment.
These examples informed development. They are not a blind accuracy estimate.

The default replay always uses local character n-grams and rules, even with
a configured key. Live replay reports model calls and stops on a provider failure. Unexpected phrasing may still produce
a wrong proposal. Confirmation is required before changing a shipment.

A rescue counts a confirmed address, slot or prepaid change divided by opened
chats. Resolution time runs from chat creation to closure. Set
`CONTACT_COST_INR` to estimate cost per rescue from contacted volume.
At zero, the desk shows a Bedrock-only estimate if token counts are complete.
See [cost assumptions](docs/verification.md#cost). Verify final delivery, RTO and true costs from
courier and finance records before claiming the four-week targets.

### Fast Bedrock comparison

With a Mumbai Bedrock key in the private `.env`, run
`python -m dellivery_ndr.eval.bedrock --full` to replay the assessment
through Qwen3 Next 80B Instruct on the ap-south-1 Mantle endpoint. Omit
`--full` for a four-case smoke test.
The replay shares the privacy filter, decision schema and simulated TMS.
Only unique masked prompts require inference. Repeated prompts reuse validated
decisions, so the timing measures cached replay throughput. The median measures
successful provider calls only.

Check `eval-results/bedrock/results.json` and `usage.json`. The latter persists
hashed prompt keys, decisions and the shared 110-attempt maximum across restarts.
The cost estimate uses standard Mumbai pricing and returned token counts, excluding
taxes. Check the current rates before reusing this benchmark.

### Browser verification

The [desk screenshot](docs/browser/desk.png) and [mobile chat](docs/browser/customer.png)
show one synthetic resolution among five seeded shipments. The smoke test
read the hosted sandbox shipment before and after confirmation. Its payment
mode changed from `COD` to `PREPAID_PENDING`. Payment collection remains pending.
The desk recorded one Bedrock attempt and 347 reported tokens.

To repeat, use an isolated local database with the AWS token, an ops password,
`EVAL_HOOKS=1` and an empty default TMS key. With Chrome installed, run
the following in the development environment. Change the port to match the app.

```sh
python -m pip install playwright
python scripts/live_smoke.py --live --port 8082
```

This creates a new sandbox tenant and five shipments, exercises takeover,
requests prepaid conversion and confirms it. It can incur inference charges.
Screenshots go to `eval-results/browser/`. Keep them private on a shared desk.
After restarting the app, seed fresh cases because sandbox keys stay in memory.

To try the demo by hand, sign in as `desk` with `OPS_PASSWORD`. Select an
active future delivery request, open **Customer chat**, send “Kal subah bhejo”
and check the proposed date and slot before replying “haan”. Return to the desk
and check the timeline for the TMS result. **Take over** pauses automation
for manual replies. **Resume assistant** returns control to the agent.


## AI usage log

- Codex assisted with implementation, regression tests, documentation, release integration, and deployment troubleshooting.
- The running pilot uses Amazon Bedrock for masked conversation decisions, with optional Gemini fallback. Local code controls confirmation and TMS writes.
- Verification includes pytest, Node VAD tests, synthetic TMS calls, and Playwright checks for Hindi and Tamil prompts and rescheduling.
