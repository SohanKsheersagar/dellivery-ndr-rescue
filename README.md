# Dellivery NDR Rescue

Forward-deployed-engineer build for Dellivery: an AI agent that reaches customers
whose cash-on-delivery shipment failed (an NDR) over a WhatsApp-style chat, in
their language, fixes what can be fixed, and writes the outcome back to the TMS.

See [PROBLEM_STATEMENT.md](PROBLEM_STATEMENT.md) for the full spec and the
evaluation checklist, and [docs/discovery.md](docs/discovery.md) for the
discovery note.

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env

# Mint a TMS sandbox key and put it in .env as TMS_API_KEY
curl -X POST "$TMS_BASE_URL/v1/sandbox/tenants" -H 'Content-Type: application/json' -d '{"name":"fde-pilot"}'

python -m dellivery_ndr.main        # start the API + ops console
```

The service listens on `$PORT` (8080 by default).

| Endpoint | Purpose |
| --- | --- |
| `GET /` | Ops console (single page) |
| `GET /api/conversations` | Conversation list with filters |
| `GET /api/conversations/{id}` | Conversation + shipment timeline |
| `POST /api/conversations/{id}/takeover` | Human takeover |
| `GET /api/metrics` | Contacted, resolved, rescued %, time to resolve |
| `POST /api/eval/conversations` | Eval hook: start a conversation for an AWB |
| `POST /api/eval/conversations/{id}/messages` | Eval hook: deliver a customer message |
| `POST /api/webhooks/tms` | TMS `ndr.created` webhook receiver |

## Tests

```bash
pytest                      # unit + integration tests
python -m dellivery_ndr.eval.run   # eval harness over the 300 sample conversations
```

## Layout

```
src/dellivery_ndr/
  config.py         env-driven configuration
  types.py          domain types
  pii.py            PII masking (nothing sensitive reaches an LLM or a log)
  tms/              TMS client: rate limit, retries, idempotent writes
  agent/            conversation agent: policy, parsing, reply templates
  store/            conversation + timeline store
  server/           HTTP API and eval hooks
  console/          ops console UI
  eval/             eval harness over the sample conversations
```

