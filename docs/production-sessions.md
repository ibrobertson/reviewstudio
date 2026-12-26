# Production sessions across AI clients

## Current behavior in 1.49

Separately approved sessions can run at the same time on disjoint, named orders with separate producers and runner keys. An unrestricted session needs the whole supervised slot. Each grant retains its own deadline, capacity, heartbeat and Stop control. See [Producer autonomy](producer-autonomy.md) for the operating procedure. The earlier design notes below document the pilot.

## Proposed shared pool recovery

See [Resuming interrupted work from the shared pool](shared-pool-resume.md)
for the proposed checkout policy, recovery record and director experience.
The proposal has no effect on current sessions or checkout rules.

## Session limits and recovery in 1.44

A producer with a named scope can act only on those orders during its session. This applies to direct and queue checkouts, existing claims, progress, department results, publication and integration. An independent producer can keep working on another checkout outside that scope. Empty scope keeps the existing unrestricted selection and ordinary ownership checks.

The server binds the holder’s matching checkouts to the lease. Ending, revoking or expiring the lease preserves the reservations and checkpoint history. The owner can grant a new session to that key or explicitly transfer the work after confirming worker shutdown. Only a successful new acquisition rebinds those checkouts automatically. A retry retains its original receipt.

Running and checkpointed workers and executable listener reservations share the approved capacity. Production shows the count and warns after two minutes without a producer heartbeat. Unconfirmed work stays reserved. A fresh heartbeat restores contact within the original authorization window. Inspect the original process and worktree before resuming. Revoking the producer key also revokes its grants and leases.

Managed automatic deliveries require the selected client and key and an updated listener that advertises `session_deadline`. A blocked job remains queued. A notification cannot become executable by changing delivery mode. The listener measures the remaining grant time from the start of the poll using a monotonic clock. It checks permission before launching, while working, before committing and before submitting. A stop takes effect on the next renewal. ReviewStudio cannot terminate a separately launched client. Roles outside a session keep their existing manual and reply-driven workflows.

Run `backend/test_session_limits.py`, `backend/test_dispatch.py` and `kit/tools/test_listener_limits.py` alongside the producer workflow suite. They use temporary data and local processes without model accounts.

## Implemented startup checks in 1.42

Follow [mandatory producer startup](../kit/TEAM.md#mandatory-producer-startup) before requesting a session. The [startup diagram](architecture/README.md#startup) traces the checks. A setup fetch replaces the per-game, per-key startup record. The context expires after 24 hours or a profile change. A new setup invalidates earlier receipts for that key. Unregistered computers stay unknown.

The brief reads visible project work across producers before returning individual assignments. It also lists overlaps among existing pending requests. Only current replies on unfinished work or unlinked reviews enter `startup.pending_feedback`. Replies retained from completed orders and earlier rounds appear under `startup.feedback_history` with a reason. They cannot trigger the suggested next action. Personal feedback remains available for follow-up.

The key-scoped inbox combines the brief revision with the routed inbox items. The session writer checks both again under the SQLite write lock before inserting a new request. It rejects changed state, overlapping pending scopes, another holder’s work and Stuck checkouts in the proposed scope. An exact retry returns its recorded receipt. Existing pending requests remain for the owner to decide.

These checks establish which state the caller retrieved. The producer still has to read the director’s response, verify local workers and reconcile the worktree. A successful startup cannot approve a session or transfer a checkout. See [diagnostic codes](diagnostics.md#producer-session-errors).

## Product promise

The director chooses when work runs, which producer runs it and how much it may do. ReviewStudio can accept answers, preserve progress and recommend a session while every AI client is closed. A different client can pick up the next session from the same records.

Start with manual sessions. Add optional permission requests once handoffs work across two clients. Add unattended execution only for a specifically authorized window on a capable, connected machine.

## Director experience

| State | What ReviewStudio does | What can run |
|---|---|---|
| Paused, the default | Stores replies and shows outstanding work. No prompts to start. | Only the work the director's answers request |
| Ask first | Groups actionable changes into one recommendation with scope, available runners, conflicts, proposed duration and worker limit. Offers Start, Later and Dismiss. | No AI work until Start |
| Authorized session | Displays producer, machine, tasks, limits, elapsed time, last contact and Stop. | Only the selected producer and its workers inside the grant |

Keep Paused and Ask first as saved preferences. Authorized session is temporary and returns to the saved preference. An answer is permission for the producer to act on it: revise, verify or integrate that round. An available machine, a login or an expired timer never constitutes permission, and an answer does not authorize unrelated work. Dismissal suppresses repeat prompts for the same batch. Use an in-app request by default. Do not spend model calls deciding whether to ask.

Two ways to start:

- **From a client.** The director explicitly requests work. The client proposes a session through MCP. A trusted local launcher with a human-operated control can issue a one-use authorization. Until that exists, show a single confirmation in ReviewStudio. A plain API key or model-authored statement cannot grant permission.
- **From ReviewStudio.** Select a connected runner and a named client or custom adapter. Preview the scope and limits, then Start. If no runner is online, offer a manual connection. Never silently substitute another client or run a stale request on reconnect.

Keep creative questions in Reviews. Put production controls, internal checks and blocked work in Production. Distinguish informational previews from unanswered decisions. Show the next actor, reason and date on each row. Avoid routine chat summaries.

## Reuse and boundaries

| Existing component | Change |
|---|---|
| backend/db.py, claims.py, work_queue.py | Add operational records alongside claims. Reuse path reservations, visibility rules, work order IDs and prioritization. |
| backend/dispatch.py, events.py, notifications.py | Add permission requests, session leases, versioned events and grouped notifications. Reuse delivery receipts and reconnect handling. |
| backend/mcp_http.py, app.py, routers | Expose the same service through MCP and HTTP. Keep grant approval and revocation under authenticated human control. |
| kit/tools/review_listener.py, reviewstudio_mcp.py, team_git.py | Advertise client capabilities, run authorized work, supervise cancellation and preserve isolated worktrees, media and revision evidence. |
| kit/tools/board.py, queue_audit.py, order_evidence.py | Add versioned import and export. Keep local checks and the offline board. |
| frontend/src/components/AgentDispatch.tsx, BoardView.tsx, App.tsx, api.ts and types.ts | Add a Production view and permission flow. Reuse existing worker setup and links to reviews. |
| kit/skills/producer/SKILL.md and kit/TEAM.md | Document the same startup, feedback, handoff and stop procedure for every client. |

ReviewStudio owns live assignments, review state, next actions and session history. Git owns source, assets, design decisions, acceptance criteria, tests and versioned reports. Import existing orders by game and ID, including completed orders omitted from the published board. Use a version number on operational updates. A stale board upload produces a conflict for reconciliation and cannot overwrite a newer answer or reopen an old round. Export a readable Git snapshot at each checkpoint. Keep the existing board authoritative until the pilot passes.

## Delivery sequence

### 1. Build a read-only production dashboard

Combine work orders, claims, outstanding feedback, review rounds, blockers and known runner capacity. Distinguish claimed, running, awaiting a check, awaiting the director and ready to integrate. Show an unknown worker state when no heartbeat exists. Keep pending replies visible until the producer records their disposition. Count exact rounds once.

**Exit test** — Replay the two historical Mend River boards at f19b9cfc and a74f933f with their matching branch tips. Explain each of the 23 original review rows, surface later answers and separate internal work from director questions. No database mutations or agent launches from dashboard reads.

### 2. Persist production state and portable handoffs

Add project-scoped tables for order state, session requests, execution grants, producer leases, worker runs, checkpoints and ordered events. Link existing claims, reviews and delivery receipts by ID. Persist role, client, revision, paths, next step, gate, evidence references, last meaningful progress and interruption reason. Store an optional native resume ID as a convenience. A new client must succeed using the portable record alone.

Use atomic version checks and idempotency keys for mutations. Commit a routed answer and its next action before acknowledging the inbox entry. Preserve the original answer and revision. Do not broaden key-scoped inbox access. Require the existing human reassignment flow for another key’s checkout.

**Exit test** — Stop client A after saving work, then take over with client B under a fresh authorization. The second producer finds the exact branch, incomplete checks and latest reply without a chat transcript. Duplicate events and an old client retry cause no duplicate assignment or publication.

### 3. Enforce session authorization and stopping

One active lease per producer in a game. Require disjoint named scopes for simultaneous sessions. Bind each grant to the user, game, selected client and runner, permitted work, expiration and maximum concurrent workers. Support a spend cap only where the adapter can enforce one. Show unsupported controls before Start. A heartbeat renews liveness, never the authorization window. Recheck authorization at dispatch, claim, heartbeat, submission and integration. Keep human approval of pinned merges separate.

For managed games, the production gate must also cover legacy automatic deliveries, retries and custom adapters. Notify-only mode cannot launch work. A stop or expiry rejects new work immediately, signals cancellation, allows bounded checkpointing and records outcomes. If a runner disconnects, stop issuing work and suspend affected paths until the old process is confirmed stopped. Local supervisors enforce expiry even offline. An MCP server cannot terminate an unrelated, independently launched CLI. Only offer managed execution where a runner can supervise it.

**Exit test** — Two producers race for the same scope and only one acquires it. Both can acquire independently approved, disjoint named scopes. Pause during a render, expire a session offline, revoke a key and restart a listener. No unauthorized start or duplicate worker occurs. A missing heartbeat never counts as proof of shutdown.

### 4. Dispatch and route reviews within a session

Prioritize requested changes, blocked checks that can resume, editor-ready packages and independent roadmap work. Rank by milestone and director priority. Choose the smallest limit among authorized capacity, actual free workers, repository branch budget, machine resources and eligible work. Revalidate dependencies, paths, shared design rules and resource lanes when claiming each task. Use one dispatch owner per worker to avoid launching from both a native client and the listener.

On completion, record the evidence, route to the next reviewer and refill the free slot. Waiting on a person consumes no worker. On feedback, match the exact round, preserve the response, assign a revision or verification step, then acknowledge it. On approval, verify the exact commit and remaining gates. Never infer acceptance from an answer, age or merge. Run the existing 48-hour audit on meaningful progress and route stale items internally. Use event notifications as wake-ups and replay a durable cursor after disconnects.

**Exit test** — Run at least four independent assignments in a disposable game. Hold a fifth that conflicts. Return one for revision, approve another and leave one unanswered. Verify unrelated work continues, only the right round reopens and the queue refills without a chat prompt.

### 5. Add Ask first and pilot the migration

Use deterministic triggers such as newly actionable replies, released dependencies or a selectable batch of ready work. Coalesce events and respect snooze. Preview the proposed batch again before starting. A material change of scope needs fresh permission. Declining leaves the work intact.

Start on a disposable project, then mirror Mend River read-only for two handoffs. Compare counts, review IDs, next actors, outstanding claims and commits. Enable manual sessions first. Enable Ask first and optional managed runners separately after stop and recovery tests pass. Leave other projects unchanged.

**Rollback** — Disable dispatch, revoke outstanding grants, confirm worker shutdown, export current dispositions and switch the project back to the existing board and manual workflow. Preserve reviews, branches, checkpoints and event history. Test backup restoration before migration.

## Proposed API surface

Reuse get_my_work, get_inbox, ack_inbox, list_available_work, claim_work, heartbeat_claim, check_conflicts, submit_for_review and the existing merge queue. Start with a small set of new operations.

| Operation | Purpose |
|---|---|
| get_production_snapshot | Return work, workers, decisions, blockers, current session and next event cursor. |
| get_dispatch_plan | Preview eligible assignments and explain exclusions. No reservations or launches. |
| request_production_session | Create or reuse a pending request. Cannot authorize it. |
| acquire_producer_session | Atomically consume an approved grant for the selected client and issue a fenced lease. |
| heartbeat_producer_session | Renew liveness, return cancellation and remaining limits. |
| record_worker_progress | Record a worker checkpoint, evidence and next action without extending the grant. |
| advance_work_order | Validate a transition against the expected revision, actor, feedback and required evidence. |
| end_production_session | Stop issuing work, record the handoff and release the lease after reconciliation. |

Expose human approval, pause and revoke through the authenticated director interface. Keep runner registration and local process management separate from the model-facing tools. Add endpoints only when pilot evidence shows a missing capability.

## Release criteria

- While paused or awaiting permission, the only AI executions are those acting on the director's answers, including through legacy listeners.
- Every open review has an exact round, one next actor and a specific next step. No answered round remains in the director queue.
- No overlapping writes or duplicated deliveries during concurrent starts, retries or reconnects.
- Demonstrate a client switch, a full revision cycle and a verified stop using two different clients. Include a custom adapter in compatibility tests.
- Every completed order has the required tests, accepted revision and pushed integration evidence. ReviewStudio records why capacity was unused.

> **Amended December 20, 2026:** live status moves from Git to ReviewStudio before phase 3. See docs/status-ownership.md.

## Implementation status (December 20, 2026)

Phases 1 and 2 are built on branch `production-sessions`. Nothing in them launches, dispatches or supervises work.

| Phase | Built | Exit test |
|---|---|---|
| 1. Read-only dashboard | `backend/production.py` snapshot (HTTP `GET /api/projects/{game}/production`, MCP `get_production_snapshot`), Production view in the web app | Replayed `f19b9cfc` and `a74f933f` with `scripts/replay_production.py`: all 23 in-review rows explained, none is a director question, 0 open director rounds at both commits, and the five answers given afterwards (WO-383 to WO-387) surface as uncollected answers awaiting the producer. `test_production.py` proves a read changes no row. |
| 2. Production state and handoffs | Tables `production_orders`, `_events`, `_idempotency`, `_session_requests`, `_grants`, `_leases`, `_worker_runs`, `_checkpoints`, `_dispositions`, `_conflicts`. MCP tools `request_production_session`, `acquire_producer_session`, `heartbeat_producer_session`, `record_worker_progress`, `advance_work_order`, `end_production_session`, `get_production_events`. `board.py --export-orders`, `send_review.py --import-orders`. | `test_production.py`: Codex saves work and ends; Claude takes over under a fresh owner approval and finds the branch, incomplete checks and latest reply from the record alone. Replays, stale versions, old fences and stale imports cause no duplicate or overwrite. |

Decisions made while building:

- Only the game's owner, signed in from a browser, approves or stops a session. The owner's own API key, leads, share links and setup mode are refused.
- Writes without a lease keep working while no session is active, so today's manual producer workflow and other games are unchanged. While a session is live, only its holder writes.
- Dashboard reads use a `query_only` SQLite connection. Signing in still updates session bookkeeping, as on every request.
- Overlong text in an imported order is shortened, not rejected.
- An answer collected before this feature counts as settled when Git recorded the order after it. Uncollected answers always show until a disposition is recorded.

## Review against the existing implementation

- **Automatic listeners act on answers without a session, as intended.** An answer is permission to act on it (corrected December 20, 2026), so `dispatch.py` running the round's revision when an answer arrives is correct. Phase 3 should keep that path open and gate only work no answer asked for. The dashboard lists which runners act on answers.
- **Some GET routes write.** `GET /dispatch/{key}` queues deliveries and `work_queue.context` expires claims. The snapshot avoids both. Keep them out of any future read path.
- **Board uploads cannot approve rounds.** ReviewStudio ignores legacy `resolved_reviews` for all review types.
- **The published board omits done orders** and most header fields, so the server could not explain closed work. The versioned export fills that gap.
- **"Matching branch tips" cannot be rebuilt exactly.** The export reads today's remote refs, so a branch merged since the snapshot shows as merged. The two-day age findings are also measured from today.
- **Name clash:** the existing `sessions` table holds browser logins, so all new tables use the `production_` prefix.
- **Phase 3 update (1.44):** See Session limits and recovery above for worker limits, scope checks, listener expiry and notification handling.

## Department results in 1.32

Each work order assignment has a stable dispatch revision and a result
template. The revision covers the checkout and holder, branch, reserved
paths, brief, order version, prerequisites, registered roles, checks,
confirmed targets, document editions, review rounds and feedback IDs.
Lease renewals and worker progress alone leave it unchanged. Standalone
tickets and reviews stay in triage until they have a WO.

`submit_department_result` verifies the active holder and scope in the
same write transaction that appends the report and its receipt. Supplying
the worker run ID and version also records its final checkpoint. A partial
or blocked return records an interruption. Other workers keep their state.
The result includes the actor, assignment context, changed paths, commit,
checks and criterion IDs, evidence, gaps, risks and proposed next action.
Corrections append a new result. The same idempotency key and bytes replay
the receipt. Reusing the key for different content fails.

Uploaded evidence lives under the game's uploads directory and counts
against its storage quota. The database stores the descriptions, file
digests and references. Access requires contributor permissions. The local
MCP adapter only reads paths explicitly passed in the producer's files
array. A filename alone leaves an attachment gap. ReviewStudio checks the
reported paths, structure, evidence references and basic file formats.
Producers still verify the actual diff, test outcomes and media content.

Production shows results under expanded orders. `get_department_results`
returns the same history newest first, including after handoff or release.
The generated draft is a starting point for review-editor. A return never
publishes a review, accepts a feature, releases the checkout or confirms
integration. See the [kit procedure](../kit/TEAM.md#returning-department-results).

## Workflow enforcement in 1.33

See [the kit procedure](../kit/TEAM.md#delivery-and-handoff-checks). For new
commit-backed deliveries, the server checks the current holder and assignment,
latest result per role, outstanding risks, evidence gaps, matching branch and
commit, and the exact results cleared by review-editor. It applies those
checks before superseding any round. The review and its result IDs, reservation
and document and target revisions are stored in one transaction. Existing
submissions retain their approvals and are never given fabricated reports.

The same eligibility function supplies the merge queue, dashboard, MCP and
integration recheck. A live human-approved round, matching branch, current
scope and cleared prerequisites are required. GitHub main remains the final
authority for completion. A decision-only review cannot enter the queue.

For a human-confirmed transfer or release the browser sends the observed
unfinished run IDs and versions in `stopped_workers`. A new progress event
invalidates that confirmation. The server records only a confirmed stop.
No listener, automatic transfer, background poll or AI approval is involved.

## Producer workflow regression test

Run `python backend/test_producer_workflow.py` with the backend dependencies,
Git and a configured Git author. The test uses a temporary database, loopback
HTTP server, four separate user keys, the shipped stdio adapter and a local
bare Git remote. It needs no model accounts or production credentials.

It races four producers for one checkout, transfers it across the four client
identities and back, and checks that a stale worker cannot resume. It exercises
parallel QA, interruption, feedback routing, department results, review editing,
two review rounds and verification against the test remote's main branch.
Completion updates roadmap counts while feature and milestone decisions stay
unchanged. Test each installed harness separately for native MCP connectivity.
