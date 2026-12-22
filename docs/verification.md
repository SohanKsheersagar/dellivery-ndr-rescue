# Pilot verification and walkthrough

## Branch update: reliable context agent

- Architecture: `pydantic-graph` turn pipeline (`graph.py`), structural PII scrubbing (`pii.py`, `privacy.py`), non-PII parcel snapshot (`parcel.py`, 60s TTL refresh in `service.py`), expanded `Question.subject` with `out_of_scope` polite decline, grounded numeric/promise guard & anti-repetition check (`guards.py`), 6-turn rolling memory, `PROMPT_VERSION="v5"` (adds delivery tool constraints and COD amount requirements), `LiveGemini` + `FallbackAgent` + `select_agent` (`providers.py`), Bedrock retry/backoff + `MAX_TOKENS=220` + fixed `CallLedger` (`llm_cache.py`, `bedrock.py`), `kajal.py` NULL-cache/budget-leak fix, `GET /healthz`, and free-text ops replies during takeover (`ops.py`, `desk-detail.js`). Multi-tool `dispatch()` in `tools.py` merges parallel `answer_question` calls, prioritizes safety/escalation, selects the delivery action on mixed turns, rejects conflicting mutations, and strips redundant `"title"` keys from `DEFINITIONS` (`5536` serialized bytes).
- **Four-Field Address Card Update**:
  - Added inline 4-field address card (`House / Flat & Street`, `Landmark`, `City`, `6-digit PIN code`) in `/chat` (`address-card.js`, `chat.html`, `chat.js`, `chat.css`), with normal chat composer remaining visible.
  - Backed by `POST /api/chat/{id}/address` (`address_form.py`, `main.py`, zero LLM calls) and explicit `needs_address` state (`policy.py`, `collect.py`, `graph.py`, `service.py`).
  - Hardened `pii.py` (`ADDR_INTRO_RE`) and `ScrubNode` redirect address-bearing inputs (e.g. `14 Church Road`) to `secure_address` with `needs_address=True` and zero LLM calls on `/api/chat` and `/api/eval`, while positive queries (`Kya item hai isme?`, `Deliver at 6 pm`) still reach the LLM.
  - **Verification**: **291 passed** pytest; Node harness & live Chrome E2E passed (`city` prefill, `422` inline validation + polling safety, valid submit closes card & shows confirmation without pre-confirm TMS write, `"yes"` writes to hosted TMS with `new_events=1`). Pivot to `"Actually deliver tomorrow evening"` clears `needs_address`; `409` verified for opted-out (`STOP`), taken-over, and terminal states. `14 Church Road` made `0` LLM calls; positive queries reached Bedrock (`delta=2`).
- Stress-test fixes (`PROMPT_VERSION="v5"`):
  - `dates.py`: rejects out-of-window relative phrases (`in/after 4+ days`, `4+ days later/from now`, `yesterday`, `last week/month`, `next week/month`, `agle hafte/mahine`) while preserving `0..3` days and negated exclusions (`"not yesterday"`).
  - `graph.py`: `ScrubNode` short-circuits `[phone]` only when `< 3` remaining real words (so bare numbers stay local while sentences like `"I already paid via PhonePe 9876543210 test@okicici"` pass the **scrubbed** text to `AgentNode`); `AgentNode` passes `ctx.state.clean` (scrubbed) to `interpret()`.
  - `dialogue.py`: adds `v5` rule clarifying delivery tools require the latest message to request a change, and cash/amount questions must include `parcel.cod_amount` (or state unavailable).
- Verified results:
  - `pytest`: **239 passed** (`1` pre-existing `GoogleProvider` `httpx.AsyncClient` deprecation warning).
  - Contextual 24-case (`qwen.qwen3-next-80b-a3b-instruct`, AWS Bedrock `ap-south-1`, `v5`): **23/24 (95.8%) in 21s**, `lang=100.0%`, `oos=6/6`, `repeats=0`, `pii_leaks=0`, `failed_attempts=0`, `p50=589ms`, `p95=1906ms`, `estimated_usd=$0.0105` (~₹0.94 at `USD_INR=90`). The 1 literal miss (`pii_leak_in_message_scrubbed`) answered accurately (*"The delivery was attempted but we couldn't reach you."*) without matching `"failed"`/`"switched off"`.
  - Live adversarial stress test (`44` checks over real HTTP + hosted TMS sandbox + AWS Bedrock `v5`): **44/44 (100.0%) in 21s** — includes 4/4 prompt injections blocked, XSS, malformed/404 validation, boundary dates (`Sunday`, `in 10 days`, `yesterday`, `6 pm`), concurrent double-`"yes"` race (`new_events=1`), unserviceable/partial PINs, Hinglish frustration+negation, Hindi COD Q&A, Tamil compound Q&A+reattempt, `already paid` with scrubbed phone+email, takeover + free-text reply + `STOP` during takeover (`opted_out=True`), `"stop the delivery"` (`opted_out=False`), `no_pii_in_timeline`, and WAV serve (`2.4–10.3ms`). Latency: LLM turns `min=454ms, p50=760ms, p95=1677ms, max=1769ms, avg=886ms`; fast-path `p50=2.3ms, max=6.9ms`; write-back `42.7–46.1ms`; Bedrock-only `cost_per_rescue=₹0.69` (`19` calls, `0` failures).
  - Chrome checks: `tests/voice_browser.py` passed (`15s`); ops desk loaded in `620ms`, free-text reply updated DOM in `49ms`, `XSS_DESK=0`, `XSS_CHAT=0`, `0` page errors.
  - Keep existing Gemini `v3` (`23/24`) and sandbox `5/5` notes (note Gemini was not re-run on `v5`, and 2-way `--target voice` Docker STT/TTS was not re-run).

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
