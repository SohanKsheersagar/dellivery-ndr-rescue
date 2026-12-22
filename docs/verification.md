# Pilot verification and walkthrough

## Branch update: reliable context agent

- Architecture: `pydantic-graph` turn pipeline (`graph.py`), structural PII scrubbing (`pii.py`, `privacy.py`), non-PII parcel snapshot (`parcel.py`, 60s TTL refresh in `service.py`), expanded `Question.subject` with `out_of_scope` polite decline, grounded numeric/promise guard & anti-repetition check (`guards.py`), 6-turn rolling memory, `PROMPT_VERSION="v4"` (adds multi-part Q&A and anti-repeat guidance), `LiveGemini` + `FallbackAgent` + `select_agent` (`providers.py`), Bedrock retry/backoff + `MAX_TOKENS=220` + fixed `CallLedger` (`llm_cache.py`, `bedrock.py`), `kajal.py` NULL-cache/budget-leak fix, `GET /healthz`, and free-text ops replies during takeover (`ops.py`, `desk-detail.js`). Multi-tool `dispatch()` in `tools.py` merges parallel `answer_question` calls, prioritizes safety/escalation, selects the delivery action on mixed turns, rejects conflicting mutations, and strips redundant `"title"` keys from `DEFINITIONS` (`5536` serialized bytes).
- Verified results:
  - `pytest`: **217 passed** (`1` pre-existing `GoogleProvider` `httpx.AsyncClient` deprecation warning)
  - 300-case offline replay (`eval/run.py`): **300/300 (100.0%)**
  - Contextual 24-case suite (`eval/contextual.py`, offline): **12/24 (50.0%)**, `pii_leaks=0`, `oos=0/6` (mock `dialogue=True` test: 24/24)
  - Contextual 24-case suite (`gemini-3.5-flash-lite`, `v3`): **23/24 (95.8%)**, `lang=100.0%`, `oos=5/6`, `repeats=0`, `pii_leaks=0`, `p50=4522ms`, `p95=13363ms`, `reported_tokens=19936` (`oos_ta` hit 1 transient error; `oos_hi` once wrote `माaf करें`).
  - Contextual 24-case suite (`qwen.qwen3-next-80b-a3b-instruct`, AWS Bedrock `ap-south-1`, `v4`): **22/24 (91.7%)** in `21s`, `lang=100.0%`, `oos=5/6`, `repeats=1`, `pii_leaks=0`, `p50=657ms`, `p95=1921ms`, `attempts=26`, `cache_hits=1`, `failed_attempts=0`, `avg_in=1664.7`, `avg_out=54.6`, `estimated_usd=$0.0098` (~₹0.88 at `USD_INR=90`). Pure Devanagari/Tamil script observed. Two remaining misses: `oos_during_confirming` (model re-emitted the pending `reattempt` alongside `out_of_scope`, so the mixed-turn rule picked `reattempt` and repeated the confirmation) and `grounded_item_cod` (returned `1x Kurta` without `399`).
  - Live hosted TMS sandbox (`scripts/verify_sandbox.py --live`): **5/5 passed on BOTH Gemini (`19s`) AND AWS Bedrock (`<10s`)** (`reattempt` hinglish `2026-12-23 evening`, `address` en, `rto` hi, `prepaid` ta, `stop` en; `new_events=1` each).

On 22 December 2026 IST the local release passed 111 automated tests and
five live sandbox scenarios, plus an end-to-end Chrome payment flow. The
[final desk](browser/results.png) shows ten synthetic chats, six resolutions,
four confirmed changes, one return and one opt-out. Four cases were left open
for a walkthrough. These counts are a functional demonstration.

## Evidence by requirement

| Area | What was checked | Limits |
| --- | --- | --- |
| Discovery | [Discovery note](discovery.md) printed in Chrome at 11pt on two A4 pages. It covers current users, risks, targets, rollout and holdout. | Four-week business outcomes need courier and channel data. |
| TMS | Tests simulate paginated reads, per-key cooldown, 429, repeated 500s and losing the response to a successful write. The retry reuses the same key and applies once. | A replayed write is tested with an injected fault. The live sandbox controls its own failures. |
| Agent | The supplied 300 cases passed both the local baseline and Bedrock-assisted replay. All evaluated reply languages matched. | Fixed Monday, simulated TMS and serviceability. These cases informed development. Hidden cases are unavailable. |
| Write-back | [Five fresh cases](sandbox-results.json) used both eval hooks and checked sandbox state before and after confirmation. Hinglish evening booking, English address with landmark and verified PIN, Hindi return, Tamil prepaid and STOP all passed. Each added exactly one sandbox timeline event. | The timeline combines local events with TMS history available at intake and write-back. Later external changes need reconciliation. |
| Desk | Chrome verified search, language filter, takeover, approved reply, resume, mobile chat, timeline and metrics. [Payment view](browser/desk.png) and [mobile conversation](browser/customer.png). | Single operator role. Browser links need secure distribution. |
| Safety | Unknown words and private identifiers filtered before inference. Tests exercise forbidden promises, opt-out during takeover, suppression across shipments and restart. Live STOP produced no reply, set the TMS flag and suppressed a follow-up. | Review real-world phrasing and restrict database access before any customer pilot. |
| Engineering | Docker image built and ran with persistent SQLite. Verified the sandbox hooks enabled and tested disabled routes separately. | Local deployment only. The default poller is off in the demo. |
| Cost and brand | INR calculations, per-brand action restrictions, localized tone and language fallback covered by tests. See [brand configuration](brands.md). | Real operating costs require finance inputs. |
| Bonus | Serviceable PIN lookup and native Hindi and Tamil flows verified on the hosted sandbox. [Voice reminder](browser/voice.png) played a real local recording in Chrome and stayed dismissed after refresh. | The browser call requires a visible chat. It cannot dial a phone number. |

The Tamil test initially exposed an overly restrictive vocabulary filter.
The fix preserves safe payment verb forms while keeping phone details local.
The final run used the same test question. Follow-up tests verify that “No, STOP” suppresses future messages, a request
to stop delivery is distinguished from a chat opt-out, and explicitly excluded
dates and slots do not override a positive request in English, Hindi, Hinglish or Tamil. Manual-only brands stay
with ops across restarts. Warm reminders use matching local synthesis or text.

The five scenarios are independent
of the 300-row replay and use synthetic shipments.

## Reproduce

Run the setup in the [README](../README.md) and install Chrome and Python
Playwright for browser tests. Use an isolated instance with Bedrock, eval
hooks on and no polling key. Replace 8083 with its local port. Live scripts
create test tenants and mutate synthetic shipments. Do not use production data.

```sh
python -m pytest -q
python tests/voice_browser.py
python scripts/live_smoke.py --live --port 8083
python scripts/verify_sandbox.py --live --port 8083
```

For a fast voice demonstration, run these in separate terminals. Leave the
main instance at its default 30-minute interval. No model key is required.

```sh
docker run --rm -p 127.0.0.1:8084:8080 -e EVAL_HOOKS=1 -e REMINDER_DELAY_S=10 dellivery-ndr
python scripts/voice_smoke.py --live --port 8084
```

See [voice behavior](voice.md). The call reuses the reminder. Continued
silence assigns the chat to the desk. To check the assessment replay with
the private pack, use the offline and Bedrock commands in the README.
[Replay summary](replay-summary.json) contains aggregate results only.

## Cost

We used the [AWS Mumbai Qwen3 Next 80B A3B pricing table](https://aws.amazon.com/bedrock/pricing/)
at USD 0.18 per million input tokens and USD 1.41 per million output tokens.
The assessment checkpoint accumulated 30,099 input and 1,831 output tokens
across successful responses, approximately USD 0.008 before tax. After the Tamil
fix, one new inference was needed. The final recheck reused cached decisions. The checkpoint
includes previous attempts and superseded prompts. These figures exclude
separate live browser and sandbox tests.

The final demo database recorded four calls and 1,453 tokens. At an illustrative
`USD_INR=90`, the Bedrock-only cost was ₹0.008182 per confirmed change.
The desk divides aggregate inference cost by confirmed address, payment and
slot changes, including inference spent on cases that did not convert.
It shows unknown when the token split is missing or there are no rescues.
Set `CONTACT_COST_INR` to the all-in cost per contacted shipment to replace this
estimate with contacted volume times unit cost divided by confirmed rescues.
For example, ₹2.50 per contact across ten chats with four rescues gives ₹6.25.
Finance should include compute, channel and labor, then validate incremental
deliveries against the holdout before judging the ₹10 target.

## Ops walkthrough

**Wrong reschedule.** “I’m sorry we booked the wrong slot. I’ll ask dispatch
to hold that attempt now and check the customer’s last confirmation against
the TMS record. We’ll get their preferred time again before requesting a
correction. I’ll verify there’s only one active booking and update you with
the result.” Take over an open conversation. For a completed booking, use
dispatch escalation because this sandbox has no cancellation endpoint.
Capture the failure as a redacted regression case and pause the affected
automation if more shipments are at risk.

**Scoping.** Prioritize confirmed, idempotent writes and one reminder over
automated escalation by repeated messages. A trained operator handles unclear
requests. Check shipment consent at intake even though this limits throughput.
At 30 requests per minute a 2,000-shipment backlog cannot clear in 30 minutes.
Start with a smaller cohort and negotiate batch consent or increased capacity.

**Week one.** Review time to first delivered contact, unresolved age,
language mismatches, opt-outs, wrong bookings, duplicates, failed writes,
handoffs and serviceability failures daily. Segment by brand, lane, language
and reason. Compare mature RTO and successful next attempts with a desk-only
holdout. The four-week decisions and denominators are in the discovery note.
