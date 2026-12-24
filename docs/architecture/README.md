# Inside ReviewStudio

Follow a work order from a human decision through the database, local Git and verified delivery. Each path links the implementation, the checks that can change the outcome and the tests that exercise it.

Open [index.html](index.html) locally for the searchable offline edition. A WO is a work order. MCP is the tool protocol used by producers. Solid arrows follow the main flow. Dotted arrows show checks, branches or boundaries.

## System map

```mermaid
flowchart TD
  Browser["React browser"] --> API["FastAPI routes"]
  Agent["Producer or listener"] --> MCP["MCP and HTTP tools"]
  API --> Scope["Actor and permissions"]
  MCP --> Scope
  Scope --> Plan["Plan and approval records"]
  Scope --> Ops["Checkout and worker state"]
  Scope --> Review["Reviews and feedback"]
  Plan --> Ops
  Ops --> Evidence["Results and editorial check"]
  Ops --> Ask["Department requests"]
  Ask -.->|Specialist input| Evidence
  Ask -.->|Pow Wow| Director["Director decision"]
  Director -.-> Ask
  Ask -.->|Required responses| Lock
  Evidence --> Review
  Review -->|Changes or discussion| Ops
  Review -->|Approved commit| Lock["Merge queue and lock"]
  Lock --> Git["Local Git integration"]
  Git --> Verify["Check GitHub main ancestry"]
  Verify -->|Verified| Done["Completed checkout"]
  Verify -->|Unconfirmed| Lock
  Done -.-> Owner["Owner reviews feature acceptance"]
  API -.-> Log["Diagnostic log"]
  MCP -.-> Log
```

1. [A request through the studio](#request)
2. [Identity and authority](#identity)
3. [Producer startup](#startup)
4. [Session approval and handoff](#permission)
5. [Planning and acceptance](#planning)
6. [Checkout and transfer](#checkout)
7. [Checkout status and Stuck](#status)
8. [Shared work order cards and state history](#statehistory)
9. [Worker assignment and evidence](#assignment)
10. [Editorial clearance and publication](#delivery)
11. [Review decisions and Pow Wows](#answer)
12. [Approval through verified main](#integration)
13. [Automatic delivery and local work](#listener)
14. [Tickets, redlines and community](#collaboration)
15. [Cross-department requests](#departments)
16. [How the board stays current](#readmodel)
17. [Storage and recovery](#storage)
18. [Tracing a failure](#diagnostics)
19. [A two-producer replay](#example)

<a id="request"></a>

## 01 · A request through the studio

Where does a click or producer command go, and which process actually changes the game?

```mermaid
flowchart TD
  S1["React or a producer<br/>App.App"]
  S1 -.-> C1["Local tools run on the machine with the<br/>repository."]
  S1 --> S2
  S2["FastAPI entry points<br/>app._lifespan"]
  S2 -.-> C2["Missing API routes return 404 instead of<br/>the app shell."]
  S2 --> S3
  S3["Resolve the caller<br/>auth.resolve_actor"]
  S3 -.-> C3["Share links cannot call MCP. Unknown tools<br/>produce a JSON-RPC error."]
  S3 --> S4
  S4["Read or change records<br/>db.get_conn"]
  S4 -.-> C4["Exceptions roll back the transaction.<br/>Media and Git operations need separate<br/>cleanup."]
  S4 --> S5
  S5["Return and refresh<br/>mcp_http._rpc_ok"]
  S5 -.-> C5["Use the request ID when an operation<br/>fails. See Diagnostics."]
```

**1. React or a producer**<br>
App reads the route and selected game. The browser API helper sends JSON with cookies. A local producer can use the stdio adapter, which proxies remote tools and adds uploads and Git commands. Local tools run on the machine with the repository.<br>
[`App.App`](../../frontend/src/App.tsx#L474) [`api.req`](../../frontend/src/api.ts#L59) [`reviewstudio_mcp.main`](../../kit/tools/reviewstudio_mcp.py#L290)

**2. FastAPI entry points**<br>
The Docker build compiles React and copies its distribution into the Python image. The app mounts API routers, the MCP endpoint and the built single-page client. Startup initializes SQLite and may start the backup task. Missing API routes return 404 instead of the app shell.<br>
[`app._lifespan`](../../backend/app.py#L63) [`app.spa_fallback`](../../backend/app.py#L403) [`mcp_http.mcp_endpoint`](../../backend/mcp_http.py#L217)

**3. Resolve the caller**<br>
A request carries an actor. A registered MCP name selects a server handler. The dispatcher sends blocking calls to a thread, then awaits any asynchronous result. HTTP handlers use the same domain modules. Share links cannot call MCP. Unknown tools produce a JSON-RPC error.<br>
[`auth.resolve_actor`](../../backend/auth.py#L303) [`mcp_http.register_handlers`](../../backend/mcp_http.py#L30) [`work_queue.tool`](../../backend/work_queue.py#L34)

**4. Read or change records**<br>
Domain handlers enforce scope and validate input. Multi-record writes commonly use an immediate SQLite transaction. The game project slug scopes records. The event stream can tell a browser to reload. Exceptions roll back the transaction. Media and Git operations need separate cleanup.<br>
[`db.get_conn`](../../backend/db.py#L661) [`production.record_event`](../../backend/production.py#L492) [`events.broadcast_event`](../../backend/events.py#L56)

**5. Return and refresh**<br>
A successful MCP call includes structuredContent. Application errors may be carried inside a successful HTTP response. The page renders API data and listens for server-sent events. Use the request ID when an operation fails. See Diagnostics.<br>
[`mcp_http._rpc_ok`](../../backend/mcp_http.py#L194) [`events.sse_events`](../../backend/events.py#L145) [`diagnostics.TraceRequests`](../../backend/diagnostics.py#L192)

> Follow a single WO (work order) through Planning, Checkout, Delivery and Integration. Git owns the game files. ReviewStudio owns review rounds, checkouts and operational decisions.

**Records**<br>
[`projects`](../../backend/db.py#L71) [`production_events`](../../backend/production.py#L107)

**Tests**<br>
[`test_multi_creator`](../../backend/test_multi_creator.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1) [`test_speed`](../../backend/test_speed.py#L1)

<a id="identity"></a>

## 02 · Identity and authority

How can two producers belong to the same user and still have different assignments?

```mermaid
flowchart TD
  S1["Sign in<br/>auth_admin.auth_login"]
  S1 -.-> C1["Inactive accounts and invalid sessions<br/>cannot inherit browser access."]
  S1 --> S2
  S2["Pair a machine<br/>game_setup.pair"]
  S2 -.-> C2["Repair rotates the credential while<br/>preserving the existing game key ID."]
  S2 --> S3
  S3["Resolve each request<br/>auth._resolve_actor"]
  S3 -.-> C3["An expired or revoked key is rejected. A<br/>visible machine label alone proves no<br/>ownership."]
  S3 --> S4
  S4["Check the operation<br/>auth.permission_for_review"]
  S4 -.-> C4["The signed-in game owner must personally<br/>approve sessions and decide roadmap items."]
```

**1. Sign in**<br>
Login checks channel policy, failure limits and the supplied password against the account. A successful browser login creates a session. Share visitors and key clients have different actor kinds. Inactive accounts and invalid sessions cannot inherit browser access.<br>
[`auth_admin.auth_login`](../../backend/routers/auth_admin.py#L135) [`security.check_login_rate_limit`](../../backend/security.py#L172) [`auth.create_session`](../../backend/auth.py#L157)

**2. Pair a machine**<br>
A signed-in contributor chooses a game, harness and computer. The pairing command has a five-minute lifetime. Redemption checks the active account, identity and expiry, then consumes the pairing. Repair rotates the credential while preserving the existing game key ID.<br>
[`game_setup.pair`](../../backend/game_setup.py#L177) [`game_setup.redeem`](../../backend/game_setup.py#L194) [`producer_connection.connect`](../../kit/tools/producer_connection.py#L87)

**3. Resolve each request**<br>
Authentication considers an agent API key, browser session, then scoped share access. A game-specific key limits accessible projects. A key uses the creator’s eligible grants and carries its own numeric ID. An expired or revoked key is rejected. A visible machine label alone proves no ownership.<br>
[`auth._resolve_actor`](../../backend/auth.py#L311) [`auth.active_agent_key`](../../backend/auth.py#L189)

**4. Check the operation**<br>
Project, department, thread and review grants have different reach. Review permission determines commenting and decision rights. Checkout access covers every department involved in the linked records. The signed-in game owner must personally approve sessions and decide roadmap items.<br>
[`auth.permission_for_review`](../../backend/auth.py#L541) [`claims.require_checkout_access`](../../backend/claims.py#L557) [`production._require_director`](../../backend/production.py#L473)

> When a checkout is missing, compare project, user ID and key ID first. Then inspect the department chain. A browser default affects new routing, while an existing checkout keeps its holder.

**Records**<br>
[`users`](../../backend/db.py#L255) [`sessions`](../../backend/db.py#L266) [`api_keys`](../../backend/db.py#L323) [`user_grants`](../../backend/db.py#L363) [`share_links`](../../backend/db.py#L376) [`producer_pairings`](../../backend/db.py#L335) [`producer_profiles`](../../backend/db.py#L346) [`default_agents`](../../backend/db.py#L356) [`login_failures`](../../backend/db.py#L392)

**Tests**<br>
[`test_game_setup`](../../backend/test_game_setup.py#L1) [`test_producer_connection`](../../backend/test_producer_connection.py#L1) [`test_sessions`](../../backend/test_sessions.py#L1) [`test_checkout_departments`](../../backend/test_checkout_departments.py#L1) [`test_api_key_hygiene`](../../backend/test_api_key_hygiene.py#L1)

<a id="startup"></a>

## 03 · Producer startup

What prevents an empty personal queue from being mistaken for an idle game?

```mermaid
flowchart TD
  S1["Verify setup<br/>work_queue.get_game_setup"]
  S1 -.-> C1["Wrong key stops setup. A setup lasts up to<br/>24 hours and a later setup replaces it."]
  S1 --> S2
  S2["Surface open handoffs<br/>producer_startup.handoff_flags"]
  S2 -.-> C2["A stale signal calls for verification. It<br/>cannot establish that a worker stopped."]
  S2 --> S3
  S3["Build the project picture<br/>work_queue.get_producer_brief"]
  S3 -.-> C3["Only a lead sees the startup merge queue.<br/>Personal feedback text stays scoped."]
  S3 --> S4
  S4["Separate personal duties<br/>producer_brief.personal"]
  S4 -.-> C4["An available order is a candidate. It<br/>confers no reservation or grant."]
  S4 --> S5
  S5["Check the inbox<br/>tickets_inbox.get_inbox"]
  S5 -.-> C5["SETUP_REQUIRED means the setup is missing,<br/>expired or no longer matches the profile."]
  S5 --> S6
  S6["Recheck before insertion<br/>producer_startup.verify"]
  S6 -.-> C6["STARTUP_REQUIRED or STARTUP_STALE returns<br/>409. Recheck setup, brief and inbox."]
```

**1. Verify setup**<br>
get_game_setup checks the expected key if supplied, reports the registered profile and stores a setup record for the game and key. The local adapter can supply the expected key automatically. Wrong key stops setup. A setup lasts up to 24 hours and a later setup replaces it.<br>
[`work_queue.get_game_setup`](../../backend/work_queue.py#L246) [`work_queue._verify_producer`](../../backend/work_queue.py#L226) [`producer_startup.remember_setup`](../../backend/producer_startup.py#L24)

**2. Surface open handoffs**<br>
get_game_setup returns handoff_flags for the visible work orders. get_producer_brief rebuilds them under startup.handoff_flags. The server checks released submissions, each role’s last run, missing reviewers and completed prerequisites whose links are still open. Reading a flag leaves it visible to the next eligible producer. A stale signal calls for verification. It cannot establish that a worker stopped.<br>
[`producer_startup.handoff_flags`](../../backend/producer_startup.py#L49) [`workflow.released_approvals`](../../backend/workflow.py#L276) [`work_queue._scan_issues`](../../backend/work_queue.py#L264)

**3. Build the project picture**<br>
get_producer_brief reads one snapshot. Startup reconciliation includes visible active and in-review checkouts, pending feedback metadata, interruptions, internal checks, director rounds, Pow Wows and pending requests. startup.overlaps identifies pairs of existing requests with visible orders in common. Replies from completed orders and earlier rounds go to startup.feedback_history and do not drive startup.next_action. Only a lead sees the startup merge queue. Personal feedback text stays scoped.<br>
[`work_queue.get_producer_brief`](../../backend/work_queue.py#L273) [`production.build_snapshot`](../../backend/production.py#L714) [`producer_startup.reconcile`](../../backend/producer_startup.py#L124)

**4. Separate personal duties**<br>
personal selects this user and key’s claims and answers. A separate dispatch plan ranks candidate orders. Startup binds the project picture to the setup, key and game. The revision travels to the inbox. An available order is a candidate. It confers no reservation or grant.<br>
[`producer_brief.personal`](../../backend/producer_brief.py#L124) [`producer_brief.DispatchPlan`](../../backend/producer_brief.py#L14) [`producer_brief.handoff`](../../backend/producer_brief.py#L162)

**5. Check the inbox**<br>
Pass startup.revision as startup_revision to get_inbox for that game with mine enabled. The server includes the routed inbox state in startup_token. Detailed feedback and attachments stay in the inbox. SETUP_REQUIRED means the setup is missing, expired or no longer matches the profile.<br>
[`tickets_inbox.get_inbox`](../../backend/routers/tickets_inbox.py#L523) [`tickets_inbox.build_inbox`](../../backend/routers/tickets_inbox.py#L543) [`producer_startup.inbox_token`](../../backend/producer_startup.py#L237)

**6. Recheck before insertion**<br>
A new request carries startup_token. The writer recomputes the brief inputs and inbox under the write lock. It rejects conflicting pending scopes (SESSION_OVERLAP), another holder (SESSION_RESERVED) and a stuck checkout (SESSION_STUCK). Exact retries can reuse an existing request. STARTUP_REQUIRED or STARTUP_STALE returns 409. Recheck setup, brief and inbox.<br>
[`producer_startup.verify`](../../backend/producer_startup.py#L247) [`production.request_session`](../../backend/production.py#L1915) [`production.request_production_session`](../../backend/production.py#L1941)

> Example with two keys. Key B holds a trout study, and Key A sees no personal checkout. A can still see the visible study under startup.checkouts with mine false. The gate verifies that the data was fetched and remains current. It cannot prove that a model understood the answer or resolved a creative question.

**Records**<br>
[`production_startups`](../../backend/production.py#L133) [`producer_profiles`](../../backend/db.py#L346) [`claims`](../../backend/db.py#L401) [`production_session_requests`](../../backend/production.py#L140) [`production_idempotency`](../../backend/production.py#L122)

**Tests**<br>
[`test_producer_startup`](../../backend/test_producer_startup.py#L1) [`test_producer_ownership`](../../backend/test_producer_ownership.py#L1) [`test_game_setup`](../../backend/test_game_setup.py#L1) [`test_handoff_flags`](../../backend/test_handoff_flags.py#L1)

<a id="permission"></a>

## 04 · Session approval and handoff

Which records let a producer coordinate work, and how does a later client take over?

```mermaid
flowchart TD
  S1["Ask for a window<br/>production.request_session"]
  S1 -.-> C1["A request cannot start workers."]
  S1 --> S2
  S2["Owner decides<br/>production.decide_request"]
  S2 -.-> C2["A conflicting holder or Stuck order leaves<br/>the request pending. The owner can decline<br/>it."]
  S2 --> S3
  S3["Acquire once<br/>production.acquire"]
  S3 -.-> C3["A conflict leaves the grant unused. Retry<br/>after the handoff if the grant is still<br/>valid."]
  S3 --> S4
  S4["Coordinate and stop<br/>production._order_writer"]
  S4 -.-> C4["A heartbeat does not extend authorization.<br/>The supervisor must stop its local<br/>processes."]
```

**1. Ask for a window**<br>
A request describes client, scope, worker limit and duration. Retrying the same operation can return its recorded receipt. A request is pending until the owner acts. A request cannot start workers.<br>
[`production.request_session`](../../backend/production.py#L1915) [`production.replay`](../../backend/production.py#L531) [`production.remember`](../../backend/production.py#L545)

**2. Owner decides**<br>
decide_request checks the signed-in game owner and pending state. Approval validates that the selected key belongs to an eligible lead. The writer checks every named order against that user and key before creating the grant. Decline closes the request. A conflicting holder or Stuck order leaves the request pending. The owner can decline it.<br>
[`production.decide_request`](../../backend/production.py#L1969) [`production._key_owner_actor`](../../backend/production.py#L2014) [`producer_startup.verify_scope`](../../backend/producer_startup.py#L265)

**3. Acquire once**<br>
acquire checks the holder user, key, client, unused grant and expiry. It rejects a competing live lease. Under the write lock it checks all named orders again before consuming the grant and assigning a new fence number. A conflict leaves the grant unused. Retry after the handoff if the grant is still valid.<br>
[`production.acquire`](../../backend/production.py#L2050) [`producer_startup.recheck_scope`](../../backend/producer_startup.py#L286) [`production.acquire_producer_session`](../../backend/production.py#L2090)

**4. Coordinate and stop**<br>
Lease-bound order writes check the live lease, identity, fence and approved scope. Heartbeats report cancellation. The owner can revoke. End collects open worker information in a handoff. A heartbeat does not extend authorization. The supervisor must stop its local processes.<br>
[`production._order_writer`](../../backend/production.py#L561) [`production.heartbeat_producer_session`](../../backend/production.py#L2108) [`production.revoke_grant`](../../backend/production.py#L2023) [`production.end`](../../backend/production.py#L2137)

> A session coordinates broader production. Assigned checkout work has its own authorization path. The lease is not a universal middleware check on every tool. It also does not grant merge approval.

**Records**<br>
[`production_session_requests`](../../backend/production.py#L140) [`production_grants`](../../backend/production.py#L164) [`production_leases`](../../backend/production.py#L183) [`production_worker_runs`](../../backend/production.py#L233) [`production_checkpoints`](../../backend/production.py#L261)

**Tests**<br>
[`test_production`](../../backend/test_production.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1) [`test_producer_ownership`](../../backend/test_producer_ownership.py#L1) [`test_producer_startup`](../../backend/test_producer_startup.py#L1)

<a id="planning"></a>

## 05 · Planning and acceptance

What makes a proposed idea eligible, and who says a feature is complete?

```mermaid
flowchart TD
  S1["Define a target<br/>planning.read_plan"]
  S1 -.-> C1["Expected versions protect a newer edit<br/>from a stale client."]
  S1 --> S2
  S2["Create a work order<br/>native_orders.create_work_order"]
  S2 -.-> C2["A new order remains unclaimed. Editing<br/>preserves its identity and requires the<br/>current brief revision."]
  S2 --> S3
  S3["Resolve dependencies<br/>producer_brief.DispatchPlan"]
  S3 -.-> C3["The dependency record must be resolved or<br/>removed. A note about completion does not<br/>change the edge."]
  S3 --> S4
  S4["Version the design<br/>document_library.catalog"]
  S4 -.-> C4["A changed edition or decision can require<br/>a fresh check before delivery."]
  S4 --> S5
  S5["Accept an edition<br/>roadmap._decision"]
  S5 -.-> C5["Supporting features have a separate count.<br/>A merged WO does not automatically accept<br/>the target."]
```

**1. Define a target**<br>
The roadmap connects stable items to milestones. Each revision carries the outcome, criteria, state and position. Project contributors may propose new items or links. Leads control plan changes beyond these proposals. Expected versions protect a newer edit from a stale client.<br>
[`planning.read_plan`](../../backend/planning.py#L58) [`roadmap.apply_change`](../../backend/roadmap.py#L327) [`roadmap._require_access`](../../backend/roadmap.py#L122) [`roadmap._expect`](../../backend/roadmap.py#L138)

**2. Create a work order**<br>
create_work_order requires a registered department and confirmed milestone-feature pair. One transaction mints the number, writes the ready order, links the target and saves the first Markdown brief. A new order remains unclaimed. Editing preserves its identity and requires the current brief revision.<br>
[`native_orders.create_work_order`](../../backend/native_orders.py#L110) [`native_orders._save`](../../backend/native_orders.py#L93) [`native_orders.edit_work_order`](../../backend/native_orders.py#L135)

**3. Resolve dependencies**<br>
Confirmed edges feed roadmap_active_blockers. SQL triggers reject cycles. DispatchPlan reads confirmed targets and blockers, ranks the current milestone first and favors work that unblocks other orders within that group. The dependency record must be resolved or removed. A note about completion does not change the edge.<br>
[`producer_brief.DispatchPlan`](../../backend/producer_brief.py#L14) [`claims.require_clear_dependencies`](../../backend/claims.py#L538) [`roadmap._link`](../../backend/roadmap.py#L260)

**4. Version the design**<br>
The document catalog resolves current editions and links. A saved library edition records its own title, Markdown and relationships. Assignment packages reference the edition and its decision version. A changed edition or decision can require a fresh check before delivery.<br>
[`document_library.catalog`](../../backend/document_library.py#L49) [`document_library.save_document`](../../backend/document_library.py#L134) [`assignments._edition_changes`](../../backend/assignments.py#L47)

**5. Accept an edition**<br>
The director records evidence for a specific current revision. The decision writer checks version and criterion references. The studio_check_decision trigger independently enforces project ownership, revision and decision sequence. Supporting features have a separate count. A merged WO does not automatically accept the target.<br>
[`roadmap._decision`](../../backend/roadmap.py#L291) [`planning.decide`](../../backend/planning.py#L214) [`document_library.decide`](../../backend/document_library.py#L141)

> A WO can contribute to several features. Check each confirmed link and its milestone. Progress counts and owner acceptance answer different questions.

**Records**<br>
[`roadmap_items`](../../backend/migrations/001_roadmap.sql#L3) [`roadmap_targets`](../../backend/migrations/001_roadmap.sql#L17) [`roadmap_revisions`](../../backend/migrations/001_roadmap.sql#L27) [`roadmap_feature_orders`](../../backend/migrations/001_roadmap.sql#L57) [`roadmap_dependencies`](../../backend/migrations/001_roadmap.sql#L70) [`roadmap_active_blockers`](../../backend/migrations/001_roadmap.sql#L225) [`studio_document_revisions`](../../backend/migrations/001_roadmap.sql#L114) [`studio_decisions`](../../backend/migrations/001_roadmap.sql#L144) [`native_work_orders`](../../backend/migrations/002_native_orders.sql#L2) [`production_orders`](../../backend/production.py#L71)

**Tests**<br>
[`test_planning`](../../backend/test_planning.py#L1) [`test_native_orders`](../../backend/test_native_orders.py#L1) [`test_roadmap`](../../backend/test_roadmap.py#L1) [`test_document_library`](../../backend/test_document_library.py#L1)

<a id="checkout"></a>

## 06 · Checkout and transfer

How does the database prevent two workers from owning the same change?

```mermaid
flowchart TD
  S1["Find candidates<br/>work_queue.candidates"]
  S1 -.-> C1["The list is a preview. Another producer<br/>may act before checkout."]
  S1 --> S2
  S2["Reserve atomically<br/>work_queue.claim_next_work"]
  S2 -.-> C2["A lost selection can return a null claim.<br/>A conflicting explicit reservation can<br/>return 409."]
  S2 --> S3
  S3["Track the holder<br/>claims.heartbeat_claim"]
  S3 -.-> C3["An in-review checkout can still have a<br/>recorded answer. See Checkout status."]
  S3 --> S4
  S4["Transfer or recover<br/>claims.reassign_claim"]
  S4 -.-> C4["Confirming a stop records an interruption.<br/>It does not terminate a worker."]
```

**1. Find candidates**<br>
The queue filters requested changes by current round and routing. For a ready WO it checks confirmed targets, blockers, lease scope where applicable, visibility, existing claims and worker state. The list is a preview. Another producer may act before checkout.<br>
[`work_queue.candidates`](../../backend/work_queue.py#L136) [`work_queue.list_available_work`](../../backend/work_queue.py#L342)

**2. Reserve atomically**<br>
claim_next_work selects again in a transaction. insert_claim follows related tickets and reviews to the WO, checks all departments, normalizes paths and compares reservations. Branch and target uniqueness protect concurrent writers. A lost selection can return a null claim. A conflicting explicit reservation can return 409.<br>
[`work_queue.claim_next_work`](../../backend/work_queue.py#L350) [`claims.insert_claim`](../../backend/claims.py#L624) [`claims.find_path_warnings`](../../backend/claims.py#L162) [`claims.reserve_branch`](../../backend/claims.py#L303)

**3. Track the holder**<br>
Active checkouts have an expiry. A heartbeat can update paths and branch after revalidation. Submitted work enters in_review. Expiry processing only expires active checkouts. An in-review checkout can still have a recorded answer. See Checkout status.<br>
[`claims.heartbeat_claim`](../../backend/claims.py#L793) [`claims.expire_stale_claims`](../../backend/claims.py#L101) [`claims.on_review_uploaded`](../../backend/claims.py#L320)

**4. Transfer or recover**<br>
A human transfer checks recipient permissions, unfinished worker IDs and versions, and any integration lock. The assignment version changes. An expired checkout can be recovered separately when no newer checkout has replaced it. Confirming a stop records an interruption. It does not terminate a worker.<br>
[`claims.reassign_claim`](../../backend/claims.py#L940) [`workflow.confirm_handoff`](../../backend/workflow.py#L38) [`team.recover`](../../backend/team.py#L243)

> After a transfer the new producer requests the same checkout ID with its own key and reads the checkpoint. A new worker run keeps the former holder’s evidence intact.

**Records**<br>
[`claims`](../../backend/db.py#L401) [`production_worker_runs`](../../backend/production.py#L233) [`production_checkpoints`](../../backend/production.py#L261) [`merge_locks`](../../backend/db.py#L595)

**Tests**<br>
[`test_checkout_departments`](../../backend/test_checkout_departments.py#L1) [`test_producer_ownership`](../../backend/test_producer_ownership.py#L1) [`test_multi_machine`](../../backend/test_multi_machine.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1)

<a id="status"></a>

## 07 · Checkout status and Stuck

Why can a producer hold work even when the director has nothing to review?

```mermaid
flowchart TD
  S1["Find the review<br/>team.dashboard"]
  S1 -.-> C1["An old or explicitly replaced round cannot<br/>become current through a filter."]
  S1 --> S2
  S2["Classify the reservation<br/>workflow.checkout_states"]
  S2 -.-> C2["CHECKOUT_NO_REVIEW and<br/>CHECKOUT_REVIEW_MISSING distinguish these<br/>failures."]
  S2 --> S3
  S3["Classify the live round<br/>workflow.checkout_states"]
  S3 -.-> C3["CHECKOUT_REVIEW_STALE and<br/>CHECKOUT_STATUS_UNKNOWN identify uncertain<br/>states."]
  S3 --> S4
  S4["Keep a diagnostic trail<br/>diagnostics.record_request"]
  S4 -.-> C4["A closed diagnostic leaves the review and<br/>its decision history intact."]
```

**1. Find the review**<br>
Checkouts resolves the submitted review, or the review target when applicable. Current rounds are grouped by game, normalized WO and discussion. The merge queue has priority for eligible entries. An old or explicitly replaced round cannot become current through a filter.<br>
[`team.dashboard`](../../backend/team.py#L32) [`review_flow.scope`](../../backend/review_flow.py#L6) [`review_flow.current_rounds`](../../backend/review_flow.py#L11)

**2. Classify the reservation**<br>
An active checkout without a review link is Checked Out. An in-review checkout must have its own submission, even if it targets a review. A missing or mismatched link makes it Stuck. CHECKOUT_NO_REVIEW and CHECKOUT_REVIEW_MISSING distinguish these failures.<br>
[`workflow.checkout_states`](../../backend/workflow.py#L255) [`workflow.checkout_status`](../../backend/workflow.py#L236) [`CheckoutCard.CheckoutCard`](../../frontend/src/components/CheckoutCard.tsx#L99)

**3. Classify the live round**<br>
Only needs_review means Awaiting Review. A known answer, requested change, approval or Pow Wow has its own label. A stale round or unknown status falls back to Stuck. CHECKOUT_REVIEW_STALE and CHECKOUT_STATUS_UNKNOWN identify uncertain states.<br>
[`workflow.checkout_states`](../../backend/workflow.py#L255) [`workflow.checkout_status`](../../backend/workflow.py#L236) [`TeamView.TeamView`](../../frontend/src/components/TeamView.tsx#L16)

**4. Keep a diagnostic trail**<br>
The project scan carries checkout IDs and error codes into diagnostics. Repeated observations of the same open issue are coalesced. Seeing a corrected record can close the prior incident. A closed diagnostic leaves the review and its decision history intact.<br>
[`diagnostics.record_request`](../../backend/diagnostics.py#L166) [`diagnostics.write`](../../backend/diagnostics.py#L68) [`Diagnostics.Diagnostics`](../../frontend/src/components/Diagnostics.tsx#L116)

> Trace a discrepancy by checkout ID, linked review ID and current round. Compare the claim state, the displayed checkout status and Production’s next actor. Each represents a different fact.

**Records**<br>
[`claims`](../../backend/db.py#L401) [`reviews`](../../backend/db.py#L84) [`review_replacements`](../../backend/production.py#L280) [`logs`](../../backend/diagnostics.py#L32)

**Tests**<br>
[`test_diagnostics`](../../backend/test_diagnostics.py#L1) [`test_team_delivery`](../../backend/test_team_delivery.py#L1) [`test_review_flow`](../../backend/test_review_flow.py#L1)

<a id="statehistory"></a>

## 08 · Shared work order cards and state history

How can you verify the same work order across views and trace what changed?

```mermaid
flowchart TD
  S1["Install the journal<br/>db.init_db"]
  S1 -.-> C1["Restarting does not duplicate the<br/>inventory or invent earlier transitions."]
  S1 --> S2
  S2["Verify the write<br/>claims.heartbeat_claim"]
  S2 -.-> C2["A rejected write rolls back. The request<br/>log can still record the failure code."]
  S2 --> S3
  S3["Record the change<br/>state_tracking.install_stream"]
  S3 -.-> C3["A rolled-back change leaves no history<br/>entry. Sequence numbers order committed<br/>entries."]
  S3 --> S4
  S4["Compute one card<br/>production.build_snapshot"]
  S4 -.-> C4["An open dependency prevents an idle order<br/>from appearing Ready. A review verdict<br/>belongs to its round."]
  S4 --> S5
  S5["Render each view<br/>WorkOrderCard.WorkOrderCard"]
  S5 -.-> C5["The card badge is shared. The surrounding<br/>view can add actions and evidence."]
  S5 --> S6
  S6["Trace an inconsistency<br/>StateHistory.StateHistory"]
  S6 -.-> C6["An issue flags a record for investigation.<br/>Reading history never advances it."]
```

**1. Install the journal**<br>
Startup installs the rules, stream triggers and an initial inventory in one SQLite transaction. Each stream identifies the game, record, state and any version or work order. The inventory uses the observation time. Restarting does not duplicate the inventory or invent earlier transitions.<br>
[`db.init_db`](../../backend/db.py#L499) [`state_tracking.install`](../../backend/state_tracking.py#L140) [`state_tracking.streams`](../../backend/state_tracking.py#L48)

**2. Verify the write**<br>
A heartbeat cannot submit a review. SQLite checks the actual submission link, protected reviews, merge proof, versions and roadmap parent relationships. The service also checks current rounds, permissions and remote Git evidence. A rejected write rolls back. The request log can still record the failure code.<br>
[`claims.heartbeat_claim`](../../backend/claims.py#L793) [`state_checkout_issues`](../../backend/state_rules.sql#L46) [`state_integration_issues`](../../backend/state_rules.sql#L122) [`db.get_conn`](../../backend/db.py#L661)

**3. Record the change**<br>
A trigger on each tracked table writes the old and new values alongside the change. A temporary trigger links the request, user and key when available. Direct SQLite writers can record changes without a web request. A rolled-back change leaves no history entry. Sequence numbers order committed entries.<br>
[`state_tracking.install_stream`](../../backend/state_tracking.py#L103) [`state_tracking.attach_origin`](../../backend/state_tracking.py#L19) [`diagnostics.TraceRequests`](../../backend/diagnostics.py#L192)

**4. Compute one card**<br>
The snapshot joins current rounds, checkout state, queue eligibility, worker activity and blockers. Each order has one card with its ID, title, department, holder, agent and progress. A checkout problem takes precedence. An unresolved live approval that arrived after its checkout closed can also leave a managed order Stuck without a current holder. An open dependency prevents an idle order from appearing Ready. A review verdict belongs to its round.<br>
[`production.build_snapshot`](../../backend/production.py#L714) [`production._build_snapshot`](../../backend/production.py#L724) [`workflow.display_status`](../../backend/workflow.py#L290) [`workflow.order_card`](../../backend/workflow.py#L319)

**5. Render each view**<br>
The shared heading reads the card. Dependencies draws connections and Roadmap adds milestone and feature placement. Reviews retains individual rounds and Checkouts retains reservation controls. The card badge is shared. The surrounding view can add actions and evidence.<br>
[`WorkOrderCard.WorkOrderCard`](../../frontend/src/components/WorkOrderCard.tsx#L45) [`workStatus.workStatus`](../../frontend/src/components/workStatus.ts#L31) [`ProductionView.ProductionView`](../../frontend/src/components/ProductionView.tsx#L86) [`RoadmapView.RoadmapView`](../../frontend/src/components/RoadmapView.tsx#L165) [`ReviewOrderCard.ReviewOrderCard`](../../frontend/src/components/ReviewOrderCard.tsx#L12)

**6. Trace an inconsistency**<br>
The site administrator selects a game and searches by entity, WO or request ID. Game checks run on the current records. A trace link opens the matching diagnostic request while retained. An issue flags a record for investigation. Reading history never advances it.<br>
[`StateHistory.StateHistory`](../../frontend/src/components/StateHistory.tsx#L26) [`diagnostics.state_history`](../../backend/diagnostics.py#L330) [`state_tracking.history`](../../backend/state_tracking.py#L198) [`state_tracking.audit`](../../backend/state_tracking.py#L163)

> In the disposable test, an attempted heartbeat into review returns STATE_SUBMISSION_REQUIRED. No state changes. A real review submission then changes the same checkout from active to in_review and the card to Awaiting Review.

**Records**<br>
[`state_history`](../../backend/state_rules.sql#L2) [`state_origin`](../../backend/state_rules.sql#L16) [`state_checkout_issues`](../../backend/state_rules.sql#L46) [`state_integration_issues`](../../backend/state_rules.sql#L122) [`production_orders`](../../backend/production.py#L71) [`roadmap_revisions`](../../backend/migrations/001_roadmap.sql#L27) [`claims`](../../backend/db.py#L401) [`reviews`](../../backend/db.py#L84)

**Tests**<br>
[`test_state_tracking`](../../backend/test_state_tracking.py#L1) [`test_diagnostics`](../../backend/test_diagnostics.py#L1) [`test_team_delivery`](../../backend/test_team_delivery.py#L1) [`test_planning`](../../backend/test_planning.py#L1)

<a id="assignment"></a>

## 09 · Worker assignment and evidence

What does a department receive, and how is its return checked?

```mermaid
flowchart TD
  S1["Build the assignment<br/>assignments.build"]
  S1 -.-> C1["An unknown role, unresolved blocker or<br/>missing path reservation appears as an<br/>edit hold."]
  S1 --> S2
  S2["Bind the work<br/>assignments._return_template"]
  S2 -.-> C2["A heartbeat alone does not change the<br/>assignment revision. A transfer or scope<br/>change can."]
  S2 --> S3
  S3["Record the worker<br/>production.progress"]
  S3 -.-> C3["An unfinished run in the same role blocks<br/>a duplicate. A stale run version returns<br/>409."]
  S3 --> S4
  S4["Validate the return<br/>department_results._submit"]
  S4 -.-> C4["Out-of-scope paths or invented criteria<br/>are rejected. Missing proof and failed<br/>checks are recorded as gaps."]
  S4 --> S5
  S5["Append the evidence<br/>department_results._save"]
  S5 -.-> C5["A valid report does not publish a review.<br/>The producer still inspects the actual<br/>diff and media."]
```

**1. Build the assignment**<br>
build requires a matching project, checkout ID, user and key. It validates expiry and the linked department chain. The package includes brief, registered role, targets, feedback, document editions, edit holds and latest checkpoint. An unknown role, unresolved blocker or missing path reservation appears as an edit hold.<br>
[`assignments.build`](../../backend/assignments.py#L127) [`assignments._brief`](../../backend/assignments.py#L18) [`assignments._documents`](../../backend/assignments.py#L60)

**2. Bind the work**<br>
The return template fingerprints scope, holder, checkout version, branch, paths, brief, document editions, related rounds and pending answers. It assigns each criterion a milestone, feature and one-based index. A heartbeat alone does not change the assignment revision. A transfer or scope change can.<br>
[`assignments._return_template`](../../backend/assignments.py#L102) [`producer_brief.edition_map`](../../backend/producer_brief.py#L76)

**3. Record the worker**<br>
Progress validates the actor, claim, role and reservation. A first update creates the worker run. Later updates compare run ID and version. Every update appends a checkpoint with the next step, evidence and remaining checks. An unfinished run in the same role blocks a duplicate. A stale run version returns 409.<br>
[`production.progress`](../../backend/production.py#L1794) [`production._worker_update`](../../backend/production.py#L1742) [`production._run_matches_claim`](../../backend/production.py#L643)

**4. Validate the return**<br>
The producer submits a result against the current assignment. Validation checks allowed role, changed paths, full revision format, unique evidence IDs, criterion names, references and file types. The server computes attachment hashes for retries. Out-of-scope paths or invented criteria are rejected. Missing proof and failed checks are recorded as gaps.<br>
[`department_results._submit`](../../backend/department_results.py#L266) [`department_results._validate`](../../backend/department_results.py#L110) [`department_results._check_media`](../../backend/department_results.py#L82)

**5. Append the evidence**<br>
The stored report preserves its context. The response contains gaps, a review draft and updated workflow state. Corrections use a new result. Reviewers can retrieve history and authorized files. A valid report does not publish a review. The producer still inspects the actual diff and media.<br>
[`department_results._save`](../../backend/department_results.py#L204) [`department_results.get_department_results`](../../backend/department_results.py#L337) [`department_results.download`](../../backend/department_results.py#L360)

> A passing check points to evidence IDs within its own report. The server checks the structure and presence of that evidence. Department staff and the producer judge what it demonstrates.

**Records**<br>
[`claims`](../../backend/db.py#L401) [`production_worker_runs`](../../backend/production.py#L233) [`production_checkpoints`](../../backend/production.py#L261) [`department_results`](../../backend/production.py#L215)

**Tests**<br>
[`test_department_results`](../../backend/test_department_results.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1) [`test_producer_ownership`](../../backend/test_producer_ownership.py#L1)

<a id="delivery"></a>

## 10 · Editorial clearance and publication

Which checks protect a commit-backed review before it replaces an earlier round?

```mermaid
flowchart TD
  S1["Gather current results<br/>workflow.managed"]
  S1 -.-> C1["Dependencies, unfinished workers, open<br/>feedback, missing reservations and<br/>unresolved risks can block delivery."]
  S1 --> S2
  S2["Check the editor<br/>assignments.build"]
  S2 -.-> C2["A newer department result invalidates<br/>prior clearance. The producer arranges<br/>independent review."]
  S2 --> S3
  S3["Upload and check access<br/>work_queue.submit_for_review"]
  S3 -.-> C3["Upload failure cleans the new review<br/>folder. A mismatched department cannot be<br/>used to dodge scope."]
  S3 --> S4
  S4["Pin the exact delivery<br/>workflow.before_publish"]
  S4 -.-> C4["A question or preview with no commit skips<br/>this commit gate and cannot qualify for<br/>integration."]
  S4 --> S5
  S5["Notify the audience<br/>reviews._notify_new_review"]
  S5 -.-> C5["A delivered notification proves neither<br/>review nor approval."]
```

**1. Gather current results**<br>
For a managed delivery, review selects the latest result per role for this checkout, assignment revision and producer. It needs an implementing report with changed paths and a commit. Dependencies, unfinished workers, open feedback, missing reservations and unresolved risks can block delivery.<br>
[`workflow.managed`](../../backend/workflow.py#L16) [`workflow.review`](../../backend/workflow.py#L61)

**2. Check the editor**<br>
The editor template names the exact non-editor result IDs. A READY return must reference the set under review. The latest editor record must follow the other results. All participating reports must be complete, pass and agree on the commit. A newer department result invalidates prior clearance. The producer arranges independent review.<br>
[`assignments.build`](../../backend/assignments.py#L127) [`department_results._validate`](../../backend/department_results.py#L110) [`workflow.status`](../../backend/workflow.py#L219)

**3. Upload and check access**<br>
submit_for_review and uploaded reviews share publication logic. Preflight checks the game and quota. The server streams bounded files and inspects media. Under the write lock, it checks department access again. Upload failure cleans the new review folder. A mismatched department cannot be used to dodge scope.<br>
[`work_queue.submit_for_review`](../../backend/work_queue.py#L507) [`reviews.publish_review`](../../backend/routers/reviews.py#L223) [`reviews.check_submission`](../../backend/routers/reviews.py#L186) [`storage.write_upload_limited`](../../backend/storage.py#L56)

**4. Pin the exact delivery**<br>
before_publish rebuilds the managed assignment and checks ready state, title, department, branch and commit. The transaction saves the review and media, binds the checkout, and pins the assignment, results, paths and target scope. A question or preview with no commit skips this commit gate and cannot qualify for integration.<br>
[`workflow.before_publish`](../../backend/workflow.py#L129) [`claims.on_review_uploaded`](../../backend/claims.py#L320) [`workflow.pin`](../../backend/workflow.py#L154)

**5. Notify the audience**<br>
Publication creates eligible notifications and emits review and claim events after committing. The browser can reload the visible round and its media. A delivered notification proves neither review nor approval.<br>
[`reviews._notify_new_review`](../../backend/routers/reviews.py#L150) [`notifications.notify`](../../backend/notifications.py#L103) [`events.broadcast_event`](../../backend/events.py#L56)

> If the package reports needs_editor, inspect reviewed_result_ids and the current commit. A review-editor role is checked in code. Independent staffing and the quality of the presentation still require producer oversight.

**Records**<br>
[`department_results`](../../backend/production.py#L215) [`delivery_reviews`](../../backend/production.py#L203) [`reviews`](../../backend/db.py#L84) [`media_items`](../../backend/db.py#L166) [`native_review_briefs`](../../backend/migrations/002_native_orders.sql#L13) [`notifications`](../../backend/db.py#L302)

**Tests**<br>
[`test_department_results`](../../backend/test_department_results.py#L1) [`test_team_delivery`](../../backend/test_team_delivery.py#L1) [`test_native_orders`](../../backend/test_native_orders.py#L1)

<a id="answer"></a>

## 11 · Review decisions and Pow Wows

How does a director’s answer reach the right producer and survive a correction?

```mermaid
flowchart TD
  S1["Read the live discussion<br/>ReviewDetail.ReviewDetail"]
  S1 -.-> C1["Explicit replacements retire a source<br/>round. A new order keeps its own<br/>decisions."]
  S1 --> S2
  S2["Record the response<br/>reviews.submit_feedback"]
  S2 -.-> C2["Advisory comments leave review status<br/>unchanged. Forwarding can send their<br/>content to an agent."]
  S2 --> S3
  S3["Route by identity<br/>claims.review_assignment"]
  S3 -.-> C3["Unassigned feedback remains visible for<br/>routing. It does not belong to whoever<br/>reads it first."]
  S3 --> S4
  S4["Choose the next action<br/>production.build_snapshot"]
  S4 -.-> C4["A Pow Wow never automatically converts to<br/>a revision or approval."]
  S4 --> S5
  S5["Apply and acknowledge<br/>production.advance"]
  S5 -.-> C5["If even one answer was corrected or<br/>belongs elsewhere, the batch rolls back."]
```

**1. Read the live discussion**<br>
ReviewDetail presents media, questions and prior rounds. The server groups round currency by game, normalized WO and discussion. A repeated title on another order cannot give it this answer. Explicit replacements retire a source round. A new order keeps its own decisions.<br>
[`ReviewDetail.ReviewDetail`](../../frontend/src/components/ReviewDetail.tsx#L174) [`reviews.get_review`](../../backend/routers/reviews.py#L532) [`review_flow.current_rounds`](../../backend/review_flow.py#L11) [`production.replace_round`](../../backend/production.py#L1182)

**2. Record the response**<br>
submit_feedback checks review permissions and merge locks. A Pow Wow on any official answer sets both the feedback decision and review status to pow_wow. The database rejects conflicting writes. A different submitted choice is retained for history only. A correction supersedes earlier uncollected official feedback. Advisory comments leave review status unchanged. Forwarding can send their content to an agent.<br>
[`reviews.submit_feedback`](../../backend/routers/reviews.py#L751) [`state_pow_wow_issues`](../../backend/state_rules.sql#L32) [`reviews.forward_feedback_to_agent`](../../backend/routers/reviews.py#L890)

**3. Route by identity**<br>
An active checkout takes precedence, even when held by a human alone. Otherwise routing uses the posting key or the browser poster’s game default. FeedbackPlan checks account eligibility and attaches the next action. Unassigned feedback remains visible for routing. It does not belong to whoever reads it first.<br>
[`claims.review_assignment`](../../backend/claims.py#L237) [`production.FeedbackPlan`](../../backend/production.py#L656) [`review_flow.next_action`](../../backend/review_flow.py#L43)

**4. Choose the next action**<br>
The brief and inbox route a current assigned Pow Wow to discussion. The assignment lists an edit hold. After discussion, the director can clear the selections and submit a new response. A change request reactivates the matching checkout. An approval still requires the integration checks. A Pow Wow never automatically converts to a revision or approval.<br>
[`production.build_snapshot`](../../backend/production.py#L714) [`tickets_inbox.build_inbox`](../../backend/routers/tickets_inbox.py#L543) [`review_flow.next_action`](../../backend/review_flow.py#L43) [`assignments.build`](../../backend/assignments.py#L127)

**5. Apply and acknowledge**<br>
advance validates order version, review linkage, current answer IDs, disposition and routing authority. It writes the disposition, acknowledgement and next action together in the same transaction. If even one answer was corrected or belongs elsewhere, the batch rolls back.<br>
[`production.advance`](../../backend/production.py#L1565) [`tickets_inbox.can_ack_review`](../../backend/routers/tickets_inbox.py#L756) [`production.advance_work_order`](../../backend/production.py#L1695)

> For a missing reply, follow review ID → feedback ID → claimed key → disposition. A collected answer without the relevant disposition may still require producer action. A Pow Wow is a request to discuss the creative choice.

**Records**<br>
[`reviews`](../../backend/db.py#L84) [`feedback_entries`](../../backend/db.py#L181) [`review_replacements`](../../backend/production.py#L280) [`decisions`](../../backend/db.py#L211) [`production_dispositions`](../../backend/production.py#L287) [`production_orders`](../../backend/production.py#L71)

**Tests**<br>
[`test_discussion`](../../backend/test_discussion.py#L1) [`test_review_flow`](../../backend/test_review_flow.py#L1) [`test_producer_ownership`](../../backend/test_producer_ownership.py#L1) [`test_keyless_routing`](../../backend/test_keyless_routing.py#L1) [`test_default_agents`](../../backend/test_default_agents.py#L1)

<a id="integration"></a>

## 12 · Approval through verified main

What proves the exact reviewed commit reached the game repository?

```mermaid
flowchart TD
  S1["Calculate eligibility<br/>workflow.integration_checks"]
  S1 -.-> C1["A review can display Approved while its<br/>checkout remains outside the merge queue."]
  S1 --> S2
  S2["Lock the first entry<br/>team.begin_merge"]
  S2 -.-> C2["Another merge waits. A signed-in lead can<br/>recover an abandoned lock."]
  S2 --> S3
  S3["Integrate locally<br/>team_git.merge_next"]
  S3 -.-> C3["A moved branch tip needs a new round. A<br/>commit already in local main takes the<br/>retry path."]
  S3 --> S4
  S4["Verify independently<br/>team.finish_merge"]
  S4 -.-> C4["Missing ancestry returns 409. A connection<br/>failure returns 503. Neither completes the<br/>checkout."]
  S4 --> S5
  S5["Recheck and close<br/>team._record_merge"]
  S5 -.-> C5["The roadmap still needs its own owner<br/>decision. Git ancestry alone cannot prove<br/>the tests passed."]
```

**1. Calculate eligibility**<br>
integration_checks examines in-review submissions in answer order. It requires a current human approval with a user ID and no answering agent key, a commit, the matching branch and WO, and any required brief, scope, reservation and dependency checks. A review can display Approved while its checkout remains outside the merge queue.<br>
[`workflow.integration_checks`](../../backend/workflow.py#L162) [`workflow.queue`](../../backend/workflow.py#L215) [`team.list_merge_queue`](../../backend/team.py#L136)

**2. Lock the first entry**<br>
begin_merge checks project lead permission, an idle merge lock and a configured repository. It pins the first eligible claim, review, commit, actor and unique attempt identifier. Another merge waits. A signed-in lead can recover an abandoned lock.<br>
[`team.begin_merge`](../../backend/team.py#L146) [`team._attempt`](../../backend/team.py#L170) [`team.unlock`](../../backend/team.py#L229)

**3. Integrate locally**<br>
The kit checks the base worktree, reconciles a configured remote and verifies the approved branch tip and paths before a new merge. It checks for tree conflicts, merges and pushes when a remote is configured. A moved branch tip needs a new round. A commit already in local main takes the retry path.<br>
[`team_git.merge_next`](../../kit/tools/team_git.py#L194) [`team_git.check_paths`](../../kit/tools/team_git.py#L146)

**4. Verify independently**<br>
finish_merge reads the reserved commit and configured repository. Outside the write lock, verify fetches GitHub main into a fresh bare repository and asks Git whether the approved commit is its ancestor. Missing ancestry returns 409. A connection failure returns 503. Neither completes the checkout.<br>
[`team.finish_merge`](../../backend/team.py#L205) [`github_main.configured`](../../backend/github_main.py#L77) [`github_main.verify`](../../backend/github_main.py#L84)

**5. Recheck and close**<br>
The final transaction rechecks attempt, actor, queue entry, commit and repository settings. It records the approved commit separately from verified_main, completes the claim and marks the managed order done. The roadmap still needs its own owner decision. Git ancestry alone cannot prove the tests passed.<br>
[`team._record_merge`](../../backend/team.py#L182) [`production.record_event`](../../backend/production.py#L492) [`roadmap._decision`](../../backend/roadmap.py#L291)

> If an approval appears stuck, inspect integration_holds, then the lock and queue position. A merge commit can differ from the approved SHA because the server checks ancestry, not equality with the tip.

**Records**<br>
[`merge_locks`](../../backend/db.py#L595) [`claims`](../../backend/db.py#L401) [`game_github`](../../backend/db.py#L565) [`delivery_reviews`](../../backend/production.py#L203) [`production_orders`](../../backend/production.py#L71) [`production_events`](../../backend/production.py#L107)

**Tests**<br>
[`test_team_delivery`](../../backend/test_team_delivery.py#L1) [`test_multi_machine`](../../backend/test_multi_machine.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1)

<a id="listener"></a>

## 13 · Automatic delivery and local work

When can a listener actually launch a process on a machine?

```mermaid
flowchart TD
  S1["Discover work<br/>dispatch.poll"]
  S1 -.-> C1["An outstanding stop or another active<br/>delivery can prevent a second start."]
  S1 --> S2
  S2["Decide execution<br/>dispatch.executable"]
  S2 -.-> C2["An in-review approval is not an automatic<br/>editing instruction."]
  S2 --> S3
  S3["Supervise a child<br/>review_listener.execute"]
  S3 -.-> C3["The server can stop renewing authority.<br/>The local supervisor handles process<br/>termination."]
  S3 --> S4
  S4["Inspect the changes<br/>review_listener.execute"]
  S4 -.-> C4["The listener cannot waive a managed<br/>delivery gate. A failed submission can<br/>leave a local commit to inspect."]
  S4 --> S5
  S5["Receipt or recovery<br/>dispatch.receipt"]
  S5 -.-> C5["An idle listener may receive an opted-in<br/>kit update instead of a job."]
```

**1. Discover work**<br>
The listener polls for one game and key. Manual mode bypasses ordinary discovery. Other modes associate current feedback with the held claim. The server coalesces the event and cancels outdated queued deliveries. An outstanding stop or another active delivery can prevent a second start.<br>
[`dispatch.poll`](../../backend/dispatch.py#L313) [`dispatch.discover`](../../backend/dispatch.py#L117) [`review_listener.tick`](../../kit/tools/review_listener.py#L260)

**2. Decide execution**<br>
executable checks automatic mode, current round, key, holder access, latest feedback, active checkout and eligible review status. A delivery token identifies the receipt. Notifications can travel without an edit. An in-review approval is not an automatic editing instruction.<br>
[`dispatch.executable`](../../backend/dispatch.py#L275) [`dispatch.receipt`](../../backend/dispatch.py#L372)

**3. Supervise a child**<br>
The local listener renews a working receipt, prepares a clean worktree and checks ancestry. It gives the local agent the reserved paths and review context. It monitors the child as it runs. The server can stop renewing authority. The local supervisor handles process termination.<br>
[`review_listener.execute`](../../kit/tools/review_listener.py#L148) [`review_listener.run_agent`](../../kit/tools/review_listener.py#L108) [`team_git.prepare`](../../kit/tools/team_git.py#L81)

**4. Inspect the changes**<br>
The listener checks that branch and previous HEAD stayed intact, stages reserved paths, runs diff checks and rejects unreserved files. It commits and attempts submission through the normal review service. The listener cannot waive a managed delivery gate. A failed submission can leave a local commit to inspect.<br>
[`review_listener.execute`](../../kit/tools/review_listener.py#L148) [`team_git.submit`](../../kit/tools/team_git.py#L164) [`workflow.before_publish`](../../backend/workflow.py#L129)

**5. Receipt or recovery**<br>
The server validates the delivery token and state. A submitted receipt needs a new review. Failed deliveries keep a scrubbed summary for inspection. A listener that never confirms its stop can require manual inspection and retry. An idle listener may receive an opted-in kit update instead of a job.<br>
[`dispatch.receipt`](../../backend/dispatch.py#L372) [`dispatch.offer_kit_update`](../../backend/dispatch.py#L181) [`update_kit.update_kit`](../../kit/tools/update_kit.py#L132)

> The optional listener and a producer session have different authorization paths. A delivery receipt tracks what happened on a machine. It does not consume a producer’s pending answer.

**Records**<br>
[`listeners`](../../backend/db.py#L432) [`deliveries`](../../backend/db.py#L440) [`claims`](../../backend/db.py#L401) [`reviews`](../../backend/db.py#L84)

**Tests**<br>
[`test_dispatch`](../../backend/test_dispatch.py#L1) [`test_kit_update`](../../backend/test_kit_update.py#L1) [`test_producer_connection`](../../backend/test_producer_connection.py#L1)

<a id="collaboration"></a>

## 14 · Tickets, redlines and community

How do people leave evidence or propose work without accidentally authorizing it?

```mermaid
flowchart TD
  S1["Capture a redline<br/>RedlineStudio.RedlineStudio"]
  S1 -.-> C1["An annotation can be advisory. It does not<br/>itself change the approval state."]
  S1 --> S2
  S2["File and assign a ticket<br/>tickets_inbox.create_ticket"]
  S2 -.-> C2["An agent can file a ticket but cannot<br/>assign itself a ticket."]
  S2 --> S3
  S3["Continue the discussion<br/>replies.create_reply"]
  S3 -.-> C3["A reply or mention does not transfer the<br/>checkout."]
  S3 --> S4
  S4["Publish to the community<br/>community.create_post"]
  S4 -.-> C4["Community posting and a game’s review<br/>approval are separate operations."]
```

**1. Capture a redline**<br>
The browser collects marks and optional media positions. The server checks review access and quota, stores redline data and can composite an annotated image. Media access is checked again when files are served. An annotation can be advisory. It does not itself change the approval state.<br>
[`RedlineStudio.RedlineStudio`](../../frontend/src/components/RedlineStudio.tsx#L202) [`reviews.create_redline`](../../backend/routers/reviews.py#L937) [`media_utils.composite_redline`](../../backend/media_utils.py#L178) [`reviews._check_review_access_for_id`](../../backend/routers/reviews.py#L1248)

**2. File and assign a ticket**<br>
Tickets keep their author, area, optional review link and attachment. A human with assignment rights selects a recipient. Assignment follows the ticket and linked review to their departments and creates a checkout. An agent can file a ticket but cannot assign itself a ticket.<br>
[`tickets_inbox.create_ticket`](../../backend/routers/tickets_inbox.py#L172) [`tickets_inbox.assign_ticket`](../../backend/routers/tickets_inbox.py#L364) [`claims.can_assign_ticket`](../../backend/claims.py#L613)

**3. Continue the discussion**<br>
Replies attach to a feedback entry, redline or ticket. The server checks target visibility, resolves eligible mentions and notifies recipients. Forwarded replies appear in a producer’s routed inbox. A reply or mention does not transfer the checkout.<br>
[`replies.create_reply`](../../backend/replies.py#L261) [`mentions.match`](../../backend/mentions.py#L12) [`replies.forward_reply`](../../backend/replies.py#L412) [`replies.inbox_replies`](../../backend/replies.py#L454)

**4. Publish to the community**<br>
The separate community feed supports posts, comments, files and demo archives. Archive extraction checks member limits, total bytes, destination containment and an unambiguous HTML entry point. Community posting and a game’s review approval are separate operations.<br>
[`community.create_post`](../../backend/community.py#L602) [`community._unpack_demo`](../../backend/community.py#L359) [`community.serve_demo`](../../backend/community.py#L1021)

> To find an idea, start with the ticket ID. To find evidence, start with the exact review and media IDs. Comments can be visible to a friend without granting production access.

**Records**<br>
[`tickets`](../../backend/db.py#L234) [`redlines`](../../backend/db.py#L193) [`replies`](../../backend/db.py#L275) [`community_posts`](../../backend/community.py#L101) [`community_files`](../../backend/community.py#L118) [`community_comments`](../../backend/community.py#L134)

**Tests**<br>
[`test_replies`](../../backend/test_replies.py#L1) [`test_community`](../../backend/test_community.py#L1) [`test_checkout_departments`](../../backend/test_checkout_departments.py#L1) [`test_multi_creator`](../../backend/test_multi_creator.py#L1)

<a id="departments"></a>

## 15 · Cross-department requests

How can departments ask for help without transferring a checkout?

```mermaid
flowchart TD
  S1["Open a request<br/>department_exchange._open"]
  S1 -.-> C1["The sender needs source department access.<br/>Only the holder or a project lead can add<br/>a delivery hold."]
  S1 --> S2
  S2["Route and discuss<br/>department_exchange.queue"]
  S2 -.-> C2["Only participants and project leads can<br/>read the thread. Linking work grants no<br/>file or review access."]
  S2 --> S3
  S3["Reserve a specialist<br/>department_exchange.invited"]
  S3 -.-> C3["The normal session scope, heartbeat and<br/>worker limit still apply. Reserve edits<br/>separately."]
  S3 --> S4
  S4["Resolve or escalate<br/>department_exchange._update"]
  S4 -.-> C4["Stale replies conflict. A specialist sign-<br/>off is tied to one Git commit. It never<br/>approves an official game review."]
  S4 --> S5
  S5["Check delivery twice<br/>department_exchange.holds"]
  S5 -.-> C5["A merge lock freezes new holds. Optional<br/>questions leave delivery open."]
```

**1. Open a request**<br>
From Production, choose a work order and a receiving department. Agents use update_department_request. A consultation asks for advice, collaboration coordinates related work and a review checks a commit. A direct Pow Wow goes to the owner. The sender needs source department access. Only the holder or a project lead can add a delivery hold.<br>
[`department_exchange._open`](../../backend/department_exchange.py#L236) [`DepartmentRequests.DepartmentRequests`](../../frontend/src/components/DepartmentRequests.tsx#L52)

**2. Route and discuss**<br>
The queue, notifications, producer brief and assignment surface open requests. A participant can link another work order and record replies. Every update appends the actor, message and version. Only participants and project leads can read the thread. Linking work grants no file or review access.<br>
[`department_exchange.queue`](../../backend/department_exchange.py#L130) [`department_exchange.read`](../../backend/department_exchange.py#L190) [`department_exchange.change`](../../backend/department_exchange.py#L326) [`work_queue.get_producer_brief`](../../backend/work_queue.py#L273)

**3. Reserve a specialist**<br>
The holder can ask a named specialist to inspect the current assignment. A visiting role starts a tracked read-only run. The editor receives evidence from mandatory reviews with the other department results. The normal session scope, heartbeat and worker limit still apply. Reserve edits separately.<br>
[`department_exchange.invited`](../../backend/department_exchange.py#L144) [`department_exchange.bind_worker`](../../backend/department_exchange.py#L151) [`production._worker_update`](../../backend/production.py#L1742) [`session_limits.check_worker`](../../backend/session_limits.py#L77) [`department_results._save`](../../backend/department_results.py#L204)

**4. Resolve or escalate**<br>
A receiving contributor can answer. A producer relaying its own request supplies a completed specialist result. A Pow Wow waits for the signed-in game owner to decide or return the question. Stale replies conflict. A specialist sign-off is tied to one Git commit. It never approves an official game review.<br>
[`department_exchange._update`](../../backend/department_exchange.py#L290) [`department_exchange._result`](../../backend/department_exchange.py#L263) [`production._require_director`](../../backend/production.py#L473)

**5. Check delivery twice**<br>
Publication and integration check required requests. Reopen a resolved review to sign off a different commit. The owner may cancel a requirement with a recorded explanation. A merge lock freezes new holds. Optional questions leave delivery open.<br>
[`department_exchange.holds`](../../backend/department_exchange.py#L176) [`workflow.review`](../../backend/workflow.py#L61) [`workflow.integration_checks`](../../backend/workflow.py#L162)

> Look up the request ID and version, then verify the recorded commit and specialist result against the current checkout.

**Records**<br>
[`department_requests`](../../backend/department_exchange.py#L23) [`department_messages`](../../backend/department_exchange.py#L39) [`department_worker_links`](../../backend/department_exchange.py#L33) [`production_worker_runs`](../../backend/production.py#L233) [`department_results`](../../backend/production.py#L215) [`production_events`](../../backend/production.py#L107)

**Tests**<br>
[`test_department_exchange`](../../backend/test_department_exchange.py#L1) [`test_session_limits`](../../backend/test_session_limits.py#L1) [`test_department_results`](../../backend/test_department_results.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1)

<a id="readmodel"></a>

## 16 · How the board stays current

Who should act next when Git headers, a checkout and a recent reply disagree?

```mermaid
flowchart TD
  S1["Determine authority<br/>production.status_owner"]
  S1 -.-> C1["A stale board cannot certify a newer<br/>review or a completed integration."]
  S1 --> S2
  S2["Assemble live state<br/>production.build_snapshot"]
  S2 -.-> C2["A stale heartbeat signals uncertainty. A<br/>worker is not confirmed stopped by<br/>silence."]
  S2 --> S3
  S3["Present several views<br/>ProductionView.ProductionView"]
  S3 -.-> C3["Compare IDs rather than matching display<br/>labels across views."]
  S3 --> S4
  S4["Refresh after changes<br/>notifications.notify"]
  S4 -.-> C4["A browser wake-up carries no authority.<br/>Refresh the underlying records before<br/>acting."]
```

**1. Determine authority**<br>
Imported orders can be Git-managed or ReviewStudio-managed. Native orders use server records. The importer compares source age, live edits and review currency. Conflicts preserve discrepancies for resolution. A stale board cannot certify a newer review or a completed integration.<br>
[`production.status_owner`](../../backend/production.py#L397) [`production.import_orders`](../../backend/production.py#L1306) [`production.set_status_owner`](../../backend/production.py#L1459)

**2. Assemble live state**<br>
build_snapshot combines order data, round currency, current answers, dispositions, worker runs, checkouts and verified integrations. It derives the visible stage, next actor and director queue without assigning work. A stale heartbeat signals uncertainty. A worker is not confirmed stopped by silence.<br>
[`production.build_snapshot`](../../backend/production.py#L714) [`production.FeedbackPlan`](../../backend/production.py#L656) [`production._handoff`](../../backend/production.py#L1118)

**3. Present several views**<br>
The production view explains stages. The team dashboard shows individual checkouts and merge eligibility. The roadmap links the same WO to its criteria and target progress. These views answer different questions. Compare IDs rather than matching display labels across views.<br>
[`ProductionView.ProductionView`](../../frontend/src/components/ProductionView.tsx#L86) [`team.dashboard`](../../backend/team.py#L32) [`planning.game_summary`](../../backend/planning.py#L101)

**4. Refresh after changes**<br>
Notifications use recipients and preferences. A live event can wake the browser. A production event cursor supports replay after a disconnect. Catch-up computes recent changes against the viewer’s last visit. A browser wake-up carries no authority. Refresh the underlying records before acting.<br>
[`notifications.notify`](../../backend/notifications.py#L103) [`events.sse_events`](../../backend/events.py#L145) [`production.list_events`](../../backend/production.py#L1212) [`catchup.build_catchup`](../../backend/catchup.py#L55)

> For migrated games the historical archive and departmental backlog preserve context. Dispatch eligibility comes from live orders, confirmed roadmap links and prerequisites.

**Records**<br>
[`production_settings`](../../backend/production.py#L100) [`production_conflicts`](../../backend/production.py#L306) [`production_events`](../../backend/production.py#L107) [`notifications`](../../backend/db.py#L302) [`notification_prefs`](../../backend/db.py#L317) [`project_visits`](../../backend/db.py#L577) [`studio_archive`](../../backend/production.py#L321) [`backlog_revisions`](../../backend/production.py#L328)

**Tests**<br>
[`test_status_owner`](../../backend/test_status_owner.py#L1) [`test_production`](../../backend/test_production.py#L1) [`test_notifications`](../../backend/test_notifications.py#L1) [`test_catchup`](../../backend/test_catchup.py#L1) [`test_rehearse_orders`](../../backend/test_rehearse_orders.py#L1)

<a id="storage"></a>

## 17 · Storage and recovery

Which records live in SQLite, which bytes live on disk, and what does a backup preserve?

```mermaid
flowchart TD
  S1["Initialize storage<br/>db.init_db"]
  S1 -.-> C1["A failed write rolls back SQLite changes.<br/>External files still need explicit<br/>cleanup."]
  S1 --> S2
  S2["Bound uploaded content<br/>storage.enforce_project_quota"]
  S2 -.-> C2["Files exceeding the permitted size or<br/>remaining quota are rejected."]
  S2 --> S3
  S3["Snapshot the application<br/>backup.run_backup"]
  S3 -.-> C3["A backup root inside application data or a<br/>concurrent backup is rejected."]
  S3 --> S4
  S4["Check recovery coverage<br/>backup.backup_overview"]
  S4 -.-> C4["A standard application backup alone does<br/>not restore the Git repository, separate<br/>deploy keys or diagnostic history."]
```

**1. Initialize storage**<br>
init_db loads the core schema and upgrade steps, initializes production tables and applies roadmap migrations. get_conn enables foreign keys and can begin an immediate transaction for coordinated writes. A failed write rolls back SQLite changes. External files still need explicit cleanup.<br>
[`db.init_db`](../../backend/db.py#L499) [`db.get_conn`](../../backend/db.py#L661) [`production.init_schema`](../../backend/production.py#L350) [`roadmap.init_schema`](../../backend/roadmap.py#L21)

**2. Bound uploaded content**<br>
Media and attachments are written under configured data folders. The upload helper counts bytes. Quota checks include project storage. Readers use scoped access and path containment. Files exceeding the permitted size or remaining quota are rejected.<br>
[`storage.enforce_project_quota`](../../backend/storage.py#L25) [`storage.write_upload_limited`](../../backend/storage.py#L56) [`security.safe_resolve_under`](../../backend/security.py#L301)

**3. Snapshot the application**<br>
run_backup uses SQLite’s online backup API and copies the media directories. Unchanged files may be hard-linked from an earlier snapshot. A partial folder is renamed after copying and retention is applied. A backup root inside application data or a concurrent backup is rejected.<br>
[`backup.run_backup`](../../backend/backup.py#L144) [`backup._copy_media`](../../backend/backup.py#L62) [`backup._prune`](../../backend/backup.py#L101)

**4. Check recovery coverage**<br>
The backup overview reports snapshots and the last outcome. Scheduled backups run only when configured. Diagnostics use a separate database. The game repository and deploy keys have independent storage. A standard application backup alone does not restore the Git repository, separate deploy keys or diagnostic history.<br>
[`backup.backup_overview`](../../backend/backup.py#L227) [`backup.nightly_loop`](../../backend/backup.py#L250) [`github_main._key`](../../backend/github_main.py#L36) [`diagnostics.connect`](../../backend/diagnostics.py#L49)

> When restoring, verify the database and its media together. Follow the deployment’s separate recovery procedures for repository access and keys. No production data is required to run the referenced tests.

**Records**<br>
[`projects`](../../backend/db.py#L71) [`reviews`](../../backend/db.py#L84) [`media_items`](../../backend/db.py#L166) [`redlines`](../../backend/db.py#L193) [`tickets`](../../backend/db.py#L234) [`game_github`](../../backend/db.py#L565) [`logs`](../../backend/diagnostics.py#L32)

**Tests**<br>
[`test_security_backup`](../../backend/test_security_backup.py#L1) [`test_speed`](../../backend/test_speed.py#L1) [`test_starter_kit`](../../backend/test_starter_kit.py#L1)

<a id="diagnostics"></a>

## 18 · Tracing a failure

How do you connect a UI alert or failed MCP command to a particular operation?

```mermaid
flowchart TD
  S1["Identify the request<br/>diagnostics.TraceRequests"]
  S1 -.-> C1["A transport status of 200 can still carry<br/>an MCP tool failure."]
  S1 --> S2
  S2["Classify the failure<br/>diagnostics.record_request"]
  S2 -.-> C2["Inspect the stored operation and code. A<br/>missing project means the event may be<br/>server-wide."]
  S2 --> S3
  S3["Compare handoff flags<br/>work_queue._scan_issues"]
  S3 -.-> C3["A partial scan cannot clear hidden work. A<br/>late response cannot undo a newer<br/>observation."]
  S3 --> S4
  S4["Keep a bounded log<br/>diagnostics.connect"]
  S4 -.-> C4["Logs are operational evidence. They never<br/>close a checkout or approve a delivery."]
  S4 --> S5
  S5["Find the event<br/>Diagnostics.Diagnostics"]
  S5 -.-> C5["The log reader requires a signed-in site<br/>administrator. A game API key is<br/>insufficient."]
```

**1. Identify the request**<br>
TraceRequests creates an ID and adds X-Request-ID to the response. The trace tracks elapsed time. Where available, the server resolves the project and numeric actor, key and checkout IDs. A transport status of 200 can still carry an MCP tool failure.<br>
[`diagnostics.TraceRequests`](../../backend/diagnostics.py#L192) [`diagnostics.project_for`](../../backend/diagnostics.py#L138) [`mcp_http.mcp_endpoint`](../../backend/mcp_http.py#L217)

**2. Classify the failure**<br>
HTTP errors, tool failures and uncaught exceptions receive codes. Browser reports send a fixed category and location. The server records exception class and stack locations without copying exception values or request bodies. Inspect the stored operation and code. A missing project means the event may be server-wide.<br>
[`diagnostics.record_request`](../../backend/diagnostics.py#L166) [`diagnostics.location`](../../backend/diagnostics.py#L61) [`main.report`](../../frontend/src/main.tsx#L10) [`diagnostics.browser_error`](../../backend/diagnostics.py#L243)

**3. Compare handoff flags**<br>
Producer setup and briefing pass the authenticated account, registered harness and visible flags to diagnostics. The writer compares the last observation per game, work order and flag kind. Worker run IDs separate parallel assignments. A different observer alone leaves the flag unchanged. A partial scan cannot clear hidden work. A late response cannot undo a newer observation.<br>
[`work_queue._scan_issues`](../../backend/work_queue.py#L264) [`producer_startup.reconcile`](../../backend/producer_startup.py#L124) [`handoff_log.facts`](../../backend/handoff_log.py#L36) [`handoff_log.transitions`](../../backend/handoff_log.py#L52)

**4. Keep a bounded log**<br>
Diagnostics use a separate local SQLite store. The writer coalesces open checkout errors per game and checkout. Writes prune history to 14 days and 50,000 rows. A diagnostics write failure is handled independently of the business transaction. Logs are operational evidence. They never close a checkout or approve a delivery.<br>
[`diagnostics.connect`](../../backend/diagnostics.py#L49) [`diagnostics.write`](../../backend/diagnostics.py#L68)

**5. Find the event**<br>
In Admin & Sharing → Logs, filter by game, severity or source. Search for the request ID, error code, WO, username, harness, key or #checkout. Handoff flags show the observer and holder separately. Inspect the operation, build version and location. Compare the corresponding Production record. The log reader requires a signed-in site administrator. A game API key is insufficient.<br>
[`Diagnostics.Diagnostics`](../../frontend/src/components/Diagnostics.tsx#L116) [`Diagnostics.FlagEvent`](../../frontend/src/components/Diagnostics.tsx#L40) [`diagnostics.logs`](../../backend/diagnostics.py#L297) [`auth.require_site_admin`](../../backend/auth.py#L428)

> Example investigation. A card shows CHECKOUT_NO_REVIEW. Search Logs by #checkout, then use its request ID to see the triggering scan. Verify the submitted review link and actual claim state before deciding how to recover.

**Records**<br>
[`logs`](../../backend/diagnostics.py#L32) [`log_context`](../../backend/handoff_log.py#L10) [`handoff_observations`](../../backend/handoff_log.py#L14) [`production_events`](../../backend/production.py#L107) [`production_conflicts`](../../backend/production.py#L306)

**Tests**<br>
[`test_diagnostics`](../../backend/test_diagnostics.py#L1) [`test_producer_startup`](../../backend/test_producer_startup.py#L1) [`test_handoff_log`](../../backend/test_handoff_log.py#L1)

<a id="example"></a>

## 19 · A two-producer replay

How can the director queue and one producer’s inbox both be empty while an approved WO still needs attention?

```mermaid
flowchart TD
  S1["Start two producers<br/>producer_startup.setup"]
  S1 -.-> C1["The direct HTTP request also rejects<br/>missing startup data with 409."]
  S1 --> S2
  S2["B reserves WO-001<br/>claims.normalize_wo"]
  S2 -.-> C2["Two separate checks cover freshness and<br/>actual ownership."]
  S2 --> S3
  S3["B submits a review<br/>reviews.publish_review"]
  S3 -.-> C3["This is an unplanned test fixture. Managed<br/>deliveries also need the checks in<br/>Editorial clearance and publication."]
  S3 --> S4
  S4["The owner approves<br/>producer_startup.reconcile"]
  S4 -.-> C4["A receives check_merge_queue. B receives<br/>route_feedback for the same round."]
  S4 --> S5
  S5["Check a separate request<br/>production.request_session"]
  S5 -.-> C5["The fixture establishes queue eligibility<br/>and routing. A separate Git fixture<br/>verifies integration."]
```

**1. Start two producers**<br>
The disposable bend fixture creates separate keys A and B. The test calls setup for each key. A’s original receipt fails when B tries to use it, when the inbox is skipped and after A repeats setup. The direct HTTP request also rejects missing startup data with 409.<br>
[`producer_startup.setup`](../../backend/producer_startup.py#L32) [`producer_startup.verify`](../../backend/producer_startup.py#L247)

**2. B reserves WO-001**<br>
A reads a startup token. B then reserves WO-1 on the study branch. The normalized WO is WO-001. A’s old token is now stale. Even with a refreshed receipt, A cannot schedule B’s reservation. Two separate checks cover freshness and actual ownership.<br>
[`claims.normalize_wo`](../../backend/claims.py#L58) [`claims.insert_claim`](../../backend/claims.py#L624) [`producer_startup.verify`](../../backend/producer_startup.py#L247)

**3. B submits a review**<br>
B submits the fixture’s art review with a full commit. A’s brief now reports that review ID in startup.director_queue. Nothing is yet eligible to merge. This is an unplanned test fixture. Managed deliveries also need the checks in Editorial clearance and publication.<br>
[`reviews.publish_review`](../../backend/routers/reviews.py#L223) [`production.build_snapshot`](../../backend/production.py#L714)

**4. The owner approves**<br>
A’s earlier token becomes stale again. Both personal arrays for A are empty. Its project summary contains the approval and eligible claim, with the private reply and checkout note excluded. The director queue is now empty. A receives check_merge_queue. B receives route_feedback for the same round.<br>
[`producer_startup.reconcile`](../../backend/producer_startup.py#L124) [`producer_brief.personal`](../../backend/producer_brief.py#L124) [`workflow.integration_checks`](../../backend/workflow.py#L162)

**5. Check a separate request**<br>
A requests work on WO-003. An identical retry replays the response. B’s overlapping request is refused. The test counts exactly one pending request and searches the log for SESSION_OVERLAP. The fixture establishes queue eligibility and routing. A separate Git fixture verifies integration.<br>
[`production.request_session`](../../backend/production.py#L1915) [`production.replay`](../../backend/production.py#L531) [`diagnostics.logs`](../../backend/diagnostics.py#L297)

> Read test_producer_startup from its token and ask helpers through the final count. The example uses generated test records. No production key or real game state appears in the guide.

**Records**<br>
[`production_startups`](../../backend/production.py#L133) [`claims`](../../backend/db.py#L401) [`reviews`](../../backend/db.py#L84) [`feedback_entries`](../../backend/db.py#L181) [`production_session_requests`](../../backend/production.py#L140) [`logs`](../../backend/diagnostics.py#L32)

**Tests**<br>
[`test_producer_startup`](../../backend/test_producer_startup.py#L1) [`test_team_delivery`](../../backend/test_team_delivery.py#L1)

## Maintaining this guide

Edit [flows.py](flows.py) and [page.html](page.html), then run `python3 docs/architecture/render.py` from the repository root. The generator checks referenced symbols, SQL objects and test files. Use `--check` to detect stale generated pages. The cited tests run separately. The diagrams describe code paths using source files and test fixtures.
