# Brand policies

Set `BRAND_POLICIES` in the server environment or .env and restart. Use the
brand name on the TMS NDR. Matching ignores case and surrounding whitespace.
All tenants on this server share the same brand settings.

This example lets boAt offer another attempt or a return. It directs requests
for address or payment changes to the desk. Plum keeps all the default actions
and uses Tamil when the requested language is unavailable.

```dotenv
BRAND_POLICIES={"boAt":{"tone":"warm","allowed_actions":["reattempt","rto"],"languages":["en","hi","hinglish"]},"Plum":{"languages":["ta","en"]}}
```

| Setting | Values and behavior |
| --- | --- |
| `tone` | `standard` by default. `warm` adds a greeting in the reply language to openings and reminders. Only approved copy is available. |
| `allowed_actions` | Defaults to `reattempt`, `address_update`, `prepaid`, `rto`. An empty list sends the conversation straight to the desk. STOP always opts out silently. |
| `languages` | Defaults to `["en","hinglish","hi","ta"]`. The first language is the fallback for the opening, subsequent replies, reminders and ops templates. Include at least one. |

Missing settings and unlisted brands keep their defaults. Use `{}` for the
baseline assessment. Invalid values and unknown fields prevent startup.

Changing the configuration also affects existing conversations. Disabled
actions disappear from new offers. The agent hands requests for those actions
to ops before asking for details or confirmation. If a write was already
attempted, a blocked retry stays pending for ops to check against the TMS.
Review its timeline before changing the policy again.
