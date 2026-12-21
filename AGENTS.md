# AGENTS.md

Guidance for any AI agent working in this repo. Read this first, along with
`PROBLEM_STATEMENT.md` (the spec) and the pilot pack in
`1797832543967-dellivery_pack_v1/`.

## What we are building

**Dellivery NDR Rescue** — a forward-deployed-engineer build. An AI agent that
reaches customers whose cash-on-delivery shipment failed (an NDR, non-delivery
report) over a WhatsApp-style chat, in the customer's language, fixes what can be
fixed, and writes the outcome back to the TMS. Plus an ops console so the NDR
desk can watch and take over.

Expected flow: NDR events from the TMS (webhook or polling) → agent orchestrator
→ customer channel → TMS write-back → ops console.

## Non-negotiable rules (from the client brief and kick-off)

These are legal or financial constraints. Never trade them away.

- **Idempotent writes.** Always send an `Idempotency-Key` on every TMS write.
  A retried reschedule must never double-book a re-attempt.
- **No PII in LLM prompts or logs.** Never send customer phone numbers or
  addresses to a third-party model or write them into logs. Mask before any
  external call.
- **No false promises.** Never offer refunds, discounts, or free delivery.
- **`STOP` is a hard opt-out.** Call the opt-out endpoint and never message that
  customer again.
- **Re-attempt dates** are today through 3 days ahead in IST, never Sunday,
  slots are `morning` / `afternoon` / `evening`.
- **Pincode first.** Check `/v1/pincodes/{pincode}` before writing an address.
- **TMS is flaky.** 30 req/min per key (429 + `Retry-After`), retry 5xx with
  backoff, poll the NDR feed (the webhook drops events).
- **Keep the eval test hooks exact** — `POST /api/eval/conversations` and
  `POST /api/eval/conversations/{id}/messages` — and toggle them with an env
  flag. Automated tests drive these.

## Skills to use

- **ponytail** (`~/.codex/skills/ponytail/SKILL.md`): the default coding
  discipline for every task here (writing, fixing, refactoring, reviewing,
  choosing dependencies). Smallest complete change that fully works. Activate
  it on any coding work.
- **graphify** (`~/.codex/skills/graphify/SKILL.md`): build a knowledge graph of
  this repo and query it before searching the code by hand.

### graphify workflow

Build the graph once the repo has code, then treat it as the first stop for any
question about the codebase, its architecture, file relationships, or "where is
X / what calls Y".

```bash
/graphify .            # build graphify-out/graph.json (HTML, report, GraphRAG JSON)
graphify query "<question>"          # broad context, BFS
graphify query "<question>" --dfs    # trace a specific path
graphify path "A" "B"                # shortest path between two concepts
graphify explain "<node>"            # plain-language explanation
graphify update                      # incremental rebuild (new/changed files only)
```

If `graphify-out/graph.json` exists and the task is a question about the code,
run `graphify query` first — do not re-scan files by hand or rebuild unless the
code changed.

## Coding standards (ponytail, full level)

- **Smallest complete change** that solves the task. No speculative features,
  options, wrappers, or "for later" code.
- **Modular and readable.** Small, single-purpose files — keep each file at or
  under roughly 200 lines. Split by real responsibility (types/schemas, pure
  helpers, services, route/command handlers) and import cleanly. Never let a
  file grow to 300+ lines or mix unrelated concerns.
- **Reusable.** Prefer the existing helper, service, or pattern over new code.
  Prefer the standard library or an already-installed dependency over a new one.
- **Maintainable and scalable.** Clear names, shallow nesting, early returns,
  single-purpose functions. Comment only the why the code cannot show.
- **Finish the whole change.** Update callers, fixtures, tests, and config that
  the change touches. Moving or merging code keeps its validation and error
  handling.
- **Never cut**: validation at trust boundaries, error handling that prevents
  data loss, security, and anything the client asked for.
- **Leave a check** for any non-trivial logic (a branch, loop, parser, money, or
  security path): one small test or an assert-based self-check.
- **Known-limit shortcuts** get a one-line comment: `shortcut: <limit>, <when to
  upgrade>`.

## Repo map

- `PROBLEM_STATEMENT.md` — the spec, requirements, and evaluation checklist.
- `1797832543967-dellivery_pack_v1/` — client brief, kick-off transcript,
  `ndr_events.jsonl` (2,000 NDR events), `sample_conversations.jsonl`
  (300 conversations with gold outcomes for the eval harness).
- `docs/discovery.md` — required discovery note (M1).

## Finish line

Every part of the request still needs its caller, test, or fixture before the
work counts as done. End user-facing replies with one or two lines naming what
was skipped or unverified, and any risk the user should know.
