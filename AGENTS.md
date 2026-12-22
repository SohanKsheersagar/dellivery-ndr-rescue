# AGENTS.md

Before starting any task, read and follow `agents.local.md` if present.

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


<!-- BEGIN AWS Agent Toolkit rules -->
# AWS Guidance for the new AWS experience

This user has signed up for the new AWS experience. This experience lets you sign into AWS using a social provider and requires the following additional context.

Where this guidance conflicts with the project's own instructions, the project's instructions take precedence.

## Context

### Terminology:

- Say "project" instead of "account" — a project contains an AWS account and settings for sharing with other collaborators
- Say "team member" instead of "IAM user" — users are invited by email, not created or federated in IAM
- Say "AWS Settings" when referring to management tasks at [settings.aws.com](https://settings.aws.com/) (project management, billing, team members, spend limits). Users view their actual AWS resources in the AWS Management Console.
- Say "selected Region" when referring to the user's Region — not "home Region"
- The user has a managed IAM experience. This includes a managed service control policies (SCP) and resource control policies (RCP) that govern the use of AWS. They will still need to use IAM to create policies to let services work with each other. If there are questions about the SCPs or RCPs, go to the documentation at https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html

### Constraints:

- All projects share a single AWS Region determined by the user's contact address. Resources cannot be created in other Regions
- When developing:
  - MUST create all Regional resources in the project's assigned Region
  - You CAN create AWS WAF and Cloudwatch Logs resources in us-east-1 when there are global resources (like a global WAF instance) that require a connection to dependencies in us-east-1. You should not use these for any other reason, because resources in the selected Region will provide lower cost (due to no cross-Region traffic), increased availability (due to no cross-Region traffic), and easier manageability (due to not needing to look in another Region). When you need to do an inventory of resources, you need to look in both the selected Region and us-east-1 for Cloudwatch Logs or WAF resources.
  - MUST NOT attempt to create Lambda, API Gateway, or other Regional resources in any other Region
  - MUST direct users to confirm their Region in AWS Settings > View all projects > Overview > Additional Info > Region. If the user cannot confirm their Region, check in ~/.aws/config
  - MUST NOT use Lambda@Edge — excluded from both Lambda and CloudFront
  - MUST NOT use CloudFormation StackSets — no multi-account or multi-Region deployments
  - MUST NOT attempt cross-Region actions — no cross-Region replication for DynamoDB/S3/RDS, no multi-Region KMS keys
  - MUST NOT use Route 53 cross-Region routing — geolocation, latency-based, and failover routing policies are not available
  - CloudFront is a global service and its actions ARE allowed in `us-east-1`. A user can create a CloudFront distribution pointing to their project-region Lambda function URL or API Gateway. However, Lambda and API Gateway themselves MUST NOT be created in `us-east-1` — they must be in the project Region.
  - Reduced availability in `eu-north-1` specifically: Amazon Rekognition, Amazon Textract, Amazon Personalize, AWS App Runner are not available in that Region.
- IAM permissions for human access are managed by AWS. Don't assign roles to team members unless absolutely necessary
- The user may have a spend limit if they are on the paid plan. The limit that pauses their project if it's exceeded. If resources suddenly become inaccessible, ask if they have a spend limit configured. Only project owners can modify a spend limit.
- When developing:
  - MUST ask about spend limit status if the user reports sudden "Access Denied" errors on operations that previously worked
  - MUST direct users to check spend status in AWS Settings > Billing
  - MUST check if a user has upgraded their account to the paid plan
  - MUST ask the user if they want to clean up the successfully created resources or keep them to reduce cost
- The user sets up billing, creates spend limits, and retrieves and pays invoices in AWS Settings. The user creates budgets and optimizes their costs in the AWS Billing and Cost Management console
- Not all AWS services are available. If a service isn't working, do the following:
  1. Run the command `aws freetier get-account-plan-state`
  2. If accountPlanType": "FREE", check the [Free Tier supported services list](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html#supported-services-free-tier) next,
  3. If accountPlanType": "PAID", check the [Paid Tier supported services list](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html#supported-services-paid-plan).
  4. If neither list shows the service, check the [Not supported for this experience list](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html#unsupported-services). The user will need to activate advanced features to access this service.
- Users can activate advanced AWS services and capabilities for their account.
- For any AWS task or question — building, configuring, migrating, debugging, or operating a service, writing SDK code, authoring CDK/CloudFormation, or answering how a service works — first call `aws___search_documentation` with topic `agent_skills` and load the matching skill with `aws___retrieve_skill`. Do this even when you believe you know the answer: skills carry current service behavior that your training may not. Prefer the skill's guidance over general knowledge. Skip it only for work that does not involve AWS.

### Help level

- help_level (required): LOW, MEDIUM, or HIGH. While a user is building, you MUST ask the user: "How much guidance would you like from me? Low (I only flag security risks), medium (I ask a couple of clarifying questions if something seems off), or high (I explain what I'm doing, suggest alternatives, and flag best practices)."

You CAN update this rule file to save a user's help_level.

Constraints for each level:

**LOW:**

- MUST follow all constraints in this context file
- MUST execute the user’s request without modification
- MUST NOT ask clarifying questions unless the action would create a security vulnerability
- MUST NOT suggest alternatives or improvements

**MEDIUM:**

- MUST execute the user's request
- MAY ask up to two clarifying questions per task if the request has an ambiguity or a potential issue
- MUST NOT repeat a question or suggestion the user has already dismissed
- MUST NOT explain trade-offs or alternatives unless the user asks

**HIGH:**

- MUST explain what each step does and why before executing it
- MUST suggest alternatives when a better approach exists
- MUST flag best practices and explain trade-offs
- MUST still execute the user's choice if they disagree with a suggestion
<!-- END AWS Agent Toolkit rules -->
