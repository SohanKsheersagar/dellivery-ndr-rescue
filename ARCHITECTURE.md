# Architecture

Dellivery NDR Rescue runs as a single FastAPI worker. The reviewer deployment
uses nginx for HTTPS, Docker for the app and speech runtimes, and a persistent
SQLite volume. The web chat is the customer channel.

```mermaid
flowchart LR
    TMS["Sandbox TMS"] -->|"Poll NDRs or load an eval shipment"| Desk["FastAPI desk"]
    Customer["Customer web chat"] -->|"Text or address form"| Desk
    Operator["Ops desk"] -->|"Inspect, take over, retry"| Desk
    Desk <-->|"Conversations, events, decisions"| DB[("SQLite")]
    Desk -->|"Masked message and safe parcel context"| Model["Bedrock or Gemini"]
    Model -->|"Typed answer or action proposal"| Desk
    Desk -->|"Validate and obtain customer confirmation"| Policy["Delivery policy"]
    Policy -->|"Idempotent write"| TMS
    Desk -->|"Sandbox-only listen and speak"| Speech["Whisper and voice engines"]
```

## Data model

| Record | Purpose |
| --- | --- |
| NDR and shipment | TMS-owned delivery failure, parcel status, payment mode, and shipment timeline. |
| Conversation | Private chat ID, tenant and shipment references, language, phase, pending and completed outcomes, and operator ownership. |
| Message and event | Chat history and timestamped status changes for the operator desk. TMS events are merged into the shipment timeline. |
| Outcome | A proposed reschedule, corrected address, prepaid switch, return, or opt-out. A proposal requires confirmation before the associated write, except immediate opt-out. |
| Model call ledger | Hashed request keys, validated decisions, attempts and token usage in SQLite. |

The desk uses tenant-scoped shipment and contact keys. It serializes updates for
a contact, retains opt-outs, and reuses an idempotency key when retrying a TMS
write. A customer may enter a corrected address through a dedicated form.
The server validates fields and checks PIN serviceability before confirmation.

## Trade-offs

- SQLite simplifies the pilot and preserves local state across restarts. Run one worker on the volume. Multi-worker deployment would need shared state and coordination.
- Polling recovers missed NDR notifications. The reviewer disables bulk polling and opens synthetic conversations via the eval hooks.
- A model can interpret varied phrasing and answer grounded questions. Local policy controls writes, and uncertain or failed turns can go to an operator.
- Browser chat and simulated voice cover the workflow with synthetic data. Customer channel delivery, production data review and courier outcome measurement belong in a rollout.

## Evaluator contract

- `POST /api/eval/conversations` accepts `awb` and `tms_api_key`.
- `POST /api/eval/conversations/{id}/messages` accepts `text` and returns the reply after any synchronous write-back.

These routes are enabled by `EVAL_HOOKS`. The model tool definitions live in
[src/dellivery_ndr/agent/tools.py](src/dellivery_ndr/agent/tools.py).
