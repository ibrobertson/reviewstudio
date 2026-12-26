# Inside ReviewStudio

Each arrow names a specific operation. A call may be conditional. A database read points from the record to the reader. A prompt describes the requested action, which the harness can still decline. Sibling branches can be alternatives. Select a connection for its source evidence.

Open [index.html](index.html) for the interactive edition or [connections.json](connections.json) for the source evidence. The producer loop below belongs to the paired Codex supervisor. Browser updates, the optional watcher and the review listener run separately.

## System map

```mermaid
flowchart TD
  N0["producer_session.run"]
  N1["producer_session.connect"]
  N2["producer_session.beat"]
  N3["producer_session.answers"]
  N4["producer_session.dispatch"]
  N5["work_queue.get_producer_brief"]
  N6["work_queue.wait_for_producer_change"]
  N7["producer_session.restore"]
  N8["producer_session.provision"]
  N9["producer_session.turn"]
  N10["producer_session.launch"]
  N11["producer_session.pause_task"]
  N12["producer_session.reconcile"]
  N13["producer_session.observe"]
  N14["producer_session.isolate"]
  N15["producer_session.finish_turn"]
  N16["Next iteration"]
  N17["End of window"]
  N0 -->|"Call · Establish the window before the loop"| N1
  N0 -->|"Call · Check cancellation and remaining time"| N2
  N0 -->|"Call · Choose work when the slot is free"| N3
  N0 -->|"Call · Start the selected order or a revalidated retry"| N4
  N0 -->|"MCP · Read the current revision and ranked hints"| N5
  N0 -->|"MCP · Wait on idle, busy, quota or retry paths"| N6
  N4 -->|"Call · Returned order • verify the branch and restore"| N7
  N4 -->|"Call · Fresh order • prepare a dedicated worktree"| N8
  N4 -->|"Call · Existing or newly prepared worktree"| N9
  N9 -->|"Call · Run Codex with a single order and scoped instructions"| N10
  N9 -->|"Call · Failed turn and confirmed quota reset time"| N11
  N9 -->|"Call · Inspect a returned outcome outside the compute pause path"| N12
  N12 -->|"Call · Compare ownership, capacity, Git and Studio"| N13
  N12 -->|"Call · Local edits or changed interrupted turn"| N14
  N12 -->|"Call · Saved publication or completed turn with a result"| N15
  N0 -.->|"Control · After dispatch returns normally, repeat the checks"| N16
  N0 -.->|"Stop · With no holds or pending task, ask Studio to end the session"| N17
```

<details><summary>Connection evidence</summary>

- **Call** · `producer_session.run` → `producer_session.connect` · Establish the window before the loop · [producer_session.py L711](../../kit/tools/producer_session.py#L711) [producer_session.py L242](../../kit/tools/producer_session.py#L242)
- **Call** · `producer_session.run` → `producer_session.beat` · Check cancellation and remaining time · [producer_session.py L732](../../kit/tools/producer_session.py#L732) [producer_session.py L309](../../kit/tools/producer_session.py#L309)
- **Call** · `producer_session.run` → `producer_session.answers` · Choose work when the slot is free · [producer_session.py L752](../../kit/tools/producer_session.py#L752) [producer_session.py L760](../../kit/tools/producer_session.py#L760) [producer_session.py L768](../../kit/tools/producer_session.py#L768) [producer_session.py L597](../../kit/tools/producer_session.py#L597)
- **Call** · `producer_session.run` → `producer_session.dispatch` · Start the selected order or a revalidated retry · [producer_session.py L756](../../kit/tools/producer_session.py#L756) [producer_session.py L771](../../kit/tools/producer_session.py#L771) [producer_session.py L650](../../kit/tools/producer_session.py#L650)
- **MCP** · `producer_session.run` → `work_queue.get_producer_brief` · Read the current revision and ranked hints · [producer_session.py L733](../../kit/tools/producer_session.py#L733) [producer_session.py L765](../../kit/tools/producer_session.py#L765) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L325](../../backend/app.py#L325) [work_queue.py L38](../../backend/work_queue.py#L38) [work_queue.py L336](../../backend/work_queue.py#L336) [work_queue.py L337](../../backend/work_queue.py#L337)
- **MCP** · `producer_session.run` → `work_queue.wait_for_producer_change` · Wait on idle, busy, quota or retry paths · [producer_session.py L791](../../kit/tools/producer_session.py#L791) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L325](../../backend/app.py#L325) [work_queue.py L38](../../backend/work_queue.py#L38) [work_queue.py L677](../../backend/work_queue.py#L677) [work_queue.py L678](../../backend/work_queue.py#L678)
- **Call** · `producer_session.dispatch` → `producer_session.restore` · Returned order • verify the branch and restore · [producer_session.py L656](../../kit/tools/producer_session.py#L656) [producer_session.py L132](../../kit/tools/producer_session.py#L132)
- **Call** · `producer_session.dispatch` → `producer_session.provision` · Fresh order • prepare a dedicated worktree · [producer_session.py L658](../../kit/tools/producer_session.py#L658) [producer_session.py L160](../../kit/tools/producer_session.py#L160)
- **Call** · `producer_session.dispatch` → `producer_session.turn` · Existing or newly prepared worktree · [producer_session.py L668](../../kit/tools/producer_session.py#L668) [producer_session.py L670](../../kit/tools/producer_session.py#L670)
- **Call** · `producer_session.turn` → `producer_session.launch` · Run Codex with a single order and scoped instructions · [producer_session.py L703](../../kit/tools/producer_session.py#L703) [producer_session.py L315](../../kit/tools/producer_session.py#L315)
- **Call** · `producer_session.turn` → `producer_session.pause_task` · Failed turn and confirmed quota reset time · [producer_session.py L706](../../kit/tools/producer_session.py#L706) [producer_session.py L453](../../kit/tools/producer_session.py#L453)
- **Call** · `producer_session.turn` → `producer_session.reconcile` · Inspect a returned outcome outside the compute pause path · [producer_session.py L708](../../kit/tools/producer_session.py#L708) [producer_session.py L523](../../kit/tools/producer_session.py#L523)
- **Call** · `producer_session.reconcile` → `producer_session.observe` · Compare ownership, capacity, Git and Studio · [producer_session.py L530](../../kit/tools/producer_session.py#L530) [producer_session.py L411](../../kit/tools/producer_session.py#L411)
- **Call** · `producer_session.reconcile` → `producer_session.isolate` · Local edits or changed interrupted turn · [producer_session.py L534](../../kit/tools/producer_session.py#L534) [producer_session.py L539](../../kit/tools/producer_session.py#L539) [producer_session.py L569](../../kit/tools/producer_session.py#L569) [producer_session.py L497](../../kit/tools/producer_session.py#L497)
- **Call** · `producer_session.reconcile` → `producer_session.finish_turn` · Saved publication or completed turn with a result · [producer_session.py L541](../../kit/tools/producer_session.py#L541) [producer_session.py L564](../../kit/tools/producer_session.py#L564) [producer_session.py L444](../../kit/tools/producer_session.py#L444)
- **Control** · `producer_session.run` → `Next iteration` · After dispatch returns normally, repeat the checks · [producer_session.py L731](../../kit/tools/producer_session.py#L731) [producer_session.py L769](../../kit/tools/producer_session.py#L769)
- **Stop** · `producer_session.run` → `End of window` · With no holds or pending task, ask Studio to end the session · [producer_session.py L794](../../kit/tools/producer_session.py#L794) [producer_session.py L795](../../kit/tools/producer_session.py#L795)

</details>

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
20. [What happens after each turn](#continuity)

<a id="request"></a>

## 01 · A request through the studio

Where does a click or producer command go, and which process actually changes the game?

```mermaid
flowchart TD
  N0["reviewstudio_mcp.main"]
  N1["reviewstudio_mcp._post_remote_mcp"]
  N2["reviewstudio_mcp.local_worktree"]
  N3["reviewstudio_mcp._handle_local_create_review"]
  N4["producer_session.call"]
  N5["mcp_http.mcp_endpoint"]
  N6["auth.resolve_actor"]
  N7["mcp_http._rpc_ok"]
  N8["app"]
  N0 -->|"Call · Forward a remote tool"| N1
  N0 -->|"Call · Handle a local Git operation"| N2
  N0 -->|"Call · Read local media for create_review"| N3
  N4 -->|"Call · Supervisor sends HTTP directly"| N1
  N1 -->|"HTTP · JSON-RPC over POST /mcp"| N5
  N5 -->|"Call · Authenticate before dispatch"| N6
  N5 -->|"Call · Return structured data or a tool error"| N7
  N8 -.->|"Binding · Register handlers, look up the requested name, invoke it and await async results"| N5
```

<details><summary>Connection evidence</summary>

- **Call** · `reviewstudio_mcp.main` → `reviewstudio_mcp._post_remote_mcp` · Forward a remote tool · [reviewstudio_mcp.py L370](../../kit/tools/reviewstudio_mcp.py#L370) [reviewstudio_mcp.py L411](../../kit/tools/reviewstudio_mcp.py#L411) [reviewstudio_mcp.py L86](../../kit/tools/reviewstudio_mcp.py#L86)
- **Call** · `reviewstudio_mcp.main` → `reviewstudio_mcp.local_worktree` · Handle a local Git operation · [reviewstudio_mcp.py L395](../../kit/tools/reviewstudio_mcp.py#L395) [reviewstudio_mcp.py L164](../../kit/tools/reviewstudio_mcp.py#L164)
- **Call** · `reviewstudio_mcp.main` → `reviewstudio_mcp._handle_local_create_review` · Read local media for create_review · [reviewstudio_mcp.py L393](../../kit/tools/reviewstudio_mcp.py#L393) [reviewstudio_mcp.py L228](../../kit/tools/reviewstudio_mcp.py#L228)
- **Call** · `producer_session.call` → `reviewstudio_mcp._post_remote_mcp` · Supervisor sends HTTP directly · [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L86](../../kit/tools/reviewstudio_mcp.py#L86)
- **HTTP** · `reviewstudio_mcp._post_remote_mcp` → `mcp_http.mcp_endpoint` · JSON-RPC over POST /mcp · [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L372](../../backend/app.py#L372)
- **Call** · `mcp_http.mcp_endpoint` → `auth.resolve_actor` · Authenticate before dispatch · [mcp_http.py L230](../../backend/mcp_http.py#L230) [auth.py L303](../../backend/auth.py#L303)
- **Call** · `mcp_http.mcp_endpoint` → `mcp_http._rpc_ok` · Return structured data or a tool error · [mcp_http.py L266](../../backend/mcp_http.py#L266) [mcp_http.py L275](../../backend/mcp_http.py#L275) [mcp_http.py L277](../../backend/mcp_http.py#L277) [mcp_http.py L296](../../backend/mcp_http.py#L296) [mcp_http.py L310](../../backend/mcp_http.py#L310) [mcp_http.py L194](../../backend/mcp_http.py#L194)
- **Binding** · `app` → `mcp_http.mcp_endpoint` · Register handlers, look up the requested name, invoke it and await async results · [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [mcp_http.py L295](../../backend/mcp_http.py#L295)

</details>

**1. React or a producer**<br>
App reads the route and selected game. The browser API helper sends JSON with cookies. A local producer can use the stdio adapter, which proxies remote tools and adds uploads and Git commands. Local tools run on the machine with the repository.<br>
[`App.App`](../../frontend/src/App.tsx#L470) [`api.req`](../../frontend/src/api.ts#L60) [`reviewstudio_mcp.main`](../../kit/tools/reviewstudio_mcp.py#L298)

**2. FastAPI entry points**<br>
The Docker build compiles React and copies its distribution into the Python image. The app mounts API routers, the MCP endpoint and the built single-page client. Startup initializes SQLite and may start the backup task. Missing API routes return 404 instead of the app shell.<br>
[`app._lifespan`](../../backend/app.py#L64) [`app.spa_fallback`](../../backend/app.py#L408) [`mcp_http.mcp_endpoint`](../../backend/mcp_http.py#L217)

**3. Resolve the caller**<br>
A request carries an actor. A registered MCP name selects a server handler. The dispatcher sends blocking calls to a thread, then awaits any asynchronous result. HTTP handlers use the same domain modules. Share links cannot call MCP. Unknown tools produce a JSON-RPC error.<br>
[`auth.resolve_actor`](../../backend/auth.py#L303) [`mcp_http.register_handlers`](../../backend/mcp_http.py#L30) [`work_queue.tool`](../../backend/work_queue.py#L35)

**4. Read or change records**<br>
Domain handlers enforce scope and validate input. Multi-record writes commonly use an immediate SQLite transaction. The game project slug scopes records. The event stream can tell a browser to reload. Exceptions roll back the transaction. Media and Git operations need separate cleanup.<br>
[`db.get_conn`](../../backend/db.py#L688) [`production.record_event`](../../backend/production.py#L496) [`events.broadcast_event`](../../backend/events.py#L56)

**5. Return and refresh**<br>
A successful MCP call includes structuredContent. Application errors may be carried inside a successful HTTP response. The page renders API data and listens for server-sent events. Use the request ID when an operation fails. See Diagnostics.<br>
[`mcp_http._rpc_ok`](../../backend/mcp_http.py#L194) [`events.sse_events`](../../backend/events.py#L145) [`diagnostics.TraceRequests`](../../backend/diagnostics.py#L192)

> Follow a single WO (work order) through Planning, Checkout, Delivery and Integration. Git owns the game files. ReviewStudio owns review rounds, checkouts and operational decisions.

**Records**<br>
[`projects`](../../backend/db.py#L71) [`production_events`](../../backend/production.py#L110)

**Tests**<br>
[`test_multi_creator`](../../backend/test_multi_creator.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1) [`test_speed`](../../backend/test_speed.py#L1)

<a id="identity"></a>

## 02 · Identity and authority

How can two producers belong to the same user and still have different assignments?

```mermaid
flowchart TD
  N0["auth_admin.auth_login"]
  N1["security.check_login_rate_limit"]
  N2["auth.create_session"]
  N3["game_setup.pair"]
  N4["producer_pairings"]
  N5["game_setup.redeem"]
  N6["auth.create_api_key"]
  N7["api_keys"]
  N8["auth.resolve_actor"]
  N9["auth._resolve_actor"]
  N10["producer_recovery.check_write"]
  N11["production.decide_request"]
  N12["production._require_director"]
  N13["game_setup.set_interactive"]
  N14["producer_profiles"]
  N15["HTTP 401"]
  N0 -->|"Call · Check the login attempt"| N1
  N0 -->|"Call · Issue a browser session after successful authentication"| N2
  N3 -.->|"Write · Issue a pairing record"| N4
  N5 -->|"Call · New pairing only • issue the key"| N6
  N5 -.->|"Write · Repair only • rotate credentials on the existing key"| N7
  N8 -->|"Call · Resolve the actor for this request"| N9
  N8 -->|"Call · Check relevant session-bound writes"| N10
  N11 -->|"Call · Require signed-in game owner"| N12
  N13 -.->|"Write · Game owner overrides or restores the default for this producer"| N14
  N9 -.->|"Stop · Reject a revoked or expired API key or disabled account"| N15
```

<details><summary>Connection evidence</summary>

- **Call** · `auth_admin.auth_login` → `security.check_login_rate_limit` · Check the login attempt · [auth_admin.py L139](../../backend/routers/auth_admin.py#L139) [security.py L172](../../backend/security.py#L172)
- **Call** · `auth_admin.auth_login` → `auth.create_session` · Issue a browser session after successful authentication · [auth_admin.py L158](../../backend/routers/auth_admin.py#L158) [auth.py L157](../../backend/auth.py#L157)
- **Write** · `game_setup.pair` → `producer_pairings` · Issue a pairing record · [game_setup.py L213](../../backend/game_setup.py#L213)
- **Call** · `game_setup.redeem` → `auth.create_api_key` · New pairing only • issue the key · [game_setup.py L246](../../backend/game_setup.py#L246) [auth.py L213](../../backend/auth.py#L213)
- **Write** · `game_setup.redeem` → `api_keys` · Repair only • rotate credentials on the existing key · [game_setup.py L241](../../backend/game_setup.py#L241)
- **Call** · `auth.resolve_actor` → `auth._resolve_actor` · Resolve the actor for this request · [auth.py L304](../../backend/auth.py#L304) [auth.py L314](../../backend/auth.py#L314)
- **Call** · `auth.resolve_actor` → `producer_recovery.check_write` · Check relevant session-bound writes · [auth.py L310](../../backend/auth.py#L310) [producer_recovery.py L69](../../backend/producer_recovery.py#L69)
- **Call** · `production.decide_request` → `production._require_director` · Require signed-in game owner · [production.py L2074](../../backend/production.py#L2074) [production.py L477](../../backend/production.py#L477)
- **Write** · `game_setup.set_interactive` → `producer_profiles` · Game owner overrides or restores the default for this producer · [game_setup.py L163](../../backend/game_setup.py#L163)
- **Stop** · `auth._resolve_actor` → `HTTP 401` · Reject a revoked or expired API key or disabled account · [auth.py L329](../../backend/auth.py#L329) [auth.py L331](../../backend/auth.py#L331) [auth.py L335](../../backend/auth.py#L335) [auth.py L338](../../backend/auth.py#L338)

</details>

**1. Sign in**<br>
Login checks channel policy, failure limits and the supplied password against the account. A successful browser login creates a session. Share visitors and key clients have different actor kinds. Inactive accounts and invalid sessions cannot inherit browser access.<br>
[`auth_admin.auth_login`](../../backend/routers/auth_admin.py#L135) [`security.check_login_rate_limit`](../../backend/security.py#L172) [`auth.create_session`](../../backend/auth.py#L157)

**2. Pair a machine**<br>
A signed-in contributor chooses a game, harness and computer. The pairing command has a five-minute lifetime. Redemption checks the active account, identity and expiry, then consumes the pairing. Repair rotates the credential while preserving the existing game key ID.<br>
[`game_setup.pair`](../../backend/game_setup.py#L205) [`game_setup.redeem`](../../backend/game_setup.py#L222) [`producer_connection.connect`](../../kit/tools/producer_connection.py#L87)

**3. Resolve each request**<br>
Authentication considers an agent API key, browser session, then scoped share access. A game-specific key limits accessible projects. A key uses the creator’s eligible grants and carries its own numeric ID. An expired or revoked key is rejected. A visible machine label alone proves no ownership.<br>
[`auth._resolve_actor`](../../backend/auth.py#L314) [`auth.active_agent_key`](../../backend/auth.py#L189)

**4. Check the operation**<br>
Project, department, thread and review grants have different reach. Review permission determines commenting and decision rights. Checkout access covers every department involved in the linked records. The signed-in game owner must personally approve sessions and decide roadmap items.<br>
[`auth.permission_for_review`](../../backend/auth.py#L544) [`claims.require_checkout_access`](../../backend/claims.py#L575) [`production._require_director`](../../backend/production.py#L477)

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
  N0["work_queue.get_producer_brief"]
  N1["session_limits.interactive"]
  N2["work_queue.compact_brief"]
  N3["producer_session.startup"]
  N4["work_queue.get_game_setup"]
  N5["tickets_inbox.get_inbox"]
  N6["producer_startup.remember_setup"]
  N7["producer_startup.reconcile"]
  N8["production.build_snapshot"]
  N9["work_queue.producer_needs"]
  N10["producer_startup.inbox_token"]
  N11["production.request_session"]
  N12["producer_startup.verify"]
  N13["work_queue.candidates"]
  N14["producer_pool.revision"]
  N15["Ready or restore hints"]
  N16["Owned checkout"]
  N17["producer_session.answers"]
  N18["Resume changed work"]
  N19["Cleared question"]
  N20["Named order or backlog"]
  N0 -->|"Call · Resolve the direct request default, saved delivery and owner override"| N1
  N0 -->|"Call · Optional summary of the same visible choices"| N2
  N3 -->|"MCP · Check project and paired key"| N4
  N3 -->|"MCP · Read startup state and queue"| N0
  N3 -->|"MCP · Request personal inbox with the startup revision"| N5
  N4 -->|"Call · Store the pairing context"| N6
  N4 -->|"Call · Inspect outstanding handoffs"| N7
  N0 -->|"Call · Read production state"| N8
  N0 -->|"Call · Recompute startup revision"| N7
  N0 -->|"Call · Rank filtered hints for this producer"| N9
  N5 -->|"Call · Issue a token on the startup path"| N10
  N11 -->|"Call · Validate a new request before insert"| N12
  N0 -->|"Call · Collect available orders"| N13
  N0 -->|"Call · Read the game revision in the same snapshot"| N14
  N9 -.->|"Branch · Exclude protected orders and enforce scope before offering new work"| N15
  N9 -.->|"Branch · Offer an active checkout in scope when worker, department, handoff and edit checks permit"| N16
  N17 -.->|"Branch · Match the last checkout and assignment, then require a resolution, newer version or additional result"| N18
  N17 -.->|"Branch · A new editor clearance can wake a known order unless it is unsafe or isolated"| N19
  N17 -.->|"Branch · Try available named orders before authorized ready or restore hints"| N20
```

<details><summary>Connection evidence</summary>

- **Call** · `work_queue.get_producer_brief` → `session_limits.interactive` · Resolve the direct request default, saved delivery and owner override · [work_queue.py L396](../../backend/work_queue.py#L396) [session_limits.py L23](../../backend/session_limits.py#L23)
- **Call** · `work_queue.get_producer_brief` → `work_queue.compact_brief` · Optional summary of the same visible choices · [work_queue.py L431](../../backend/work_queue.py#L431) [work_queue.py L436](../../backend/work_queue.py#L436)
- **MCP** · `producer_session.startup` → `work_queue.get_game_setup` · Check project and paired key · [producer_session.py L200](../../kit/tools/producer_session.py#L200) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L325](../../backend/app.py#L325) [work_queue.py L38](../../backend/work_queue.py#L38) [work_queue.py L257](../../backend/work_queue.py#L257) [work_queue.py L258](../../backend/work_queue.py#L258)
- **MCP** · `producer_session.startup` → `work_queue.get_producer_brief` · Read startup state and queue · [producer_session.py L205](../../kit/tools/producer_session.py#L205) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L325](../../backend/app.py#L325) [work_queue.py L38](../../backend/work_queue.py#L38) [work_queue.py L336](../../backend/work_queue.py#L336) [work_queue.py L337](../../backend/work_queue.py#L337)
- **MCP** · `producer_session.startup` → `tickets_inbox.get_inbox` · Request personal inbox with the startup revision · [producer_session.py L210](../../kit/tools/producer_session.py#L210) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L342](../../backend/app.py#L342) [tickets_inbox.py L523](../../backend/routers/tickets_inbox.py#L523)
- **Call** · `work_queue.get_game_setup` → `producer_startup.remember_setup` · Store the pairing context · [work_queue.py L266](../../backend/work_queue.py#L266) [producer_startup.py L24](../../backend/producer_startup.py#L24)
- **Call** · `work_queue.get_game_setup` → `producer_startup.reconcile` · Inspect outstanding handoffs · [work_queue.py L268](../../backend/work_queue.py#L268) [producer_startup.py L124](../../backend/producer_startup.py#L124)
- **Call** · `work_queue.get_producer_brief` → `production.build_snapshot` · Read production state · [work_queue.py L346](../../backend/work_queue.py#L346) [production.py L721](../../backend/production.py#L721)
- **Call** · `work_queue.get_producer_brief` → `producer_startup.reconcile` · Recompute startup revision · [work_queue.py L351](../../backend/work_queue.py#L351) [producer_startup.py L124](../../backend/producer_startup.py#L124)
- **Call** · `work_queue.get_producer_brief` → `work_queue.producer_needs` · Rank filtered hints for this producer · [work_queue.py L397](../../backend/work_queue.py#L397) [work_queue.py L284](../../backend/work_queue.py#L284)
- **Call** · `tickets_inbox.get_inbox` → `producer_startup.inbox_token` · Issue a token on the startup path · [tickets_inbox.py L539](../../backend/routers/tickets_inbox.py#L539) [producer_startup.py L241](../../backend/producer_startup.py#L241)
- **Call** · `production.request_session` → `producer_startup.verify` · Validate a new request before insert · [production.py L2021](../../backend/production.py#L2021) [producer_startup.py L251](../../backend/producer_startup.py#L251)
- **Call** · `work_queue.get_producer_brief` → `work_queue.candidates` · Collect available orders · [work_queue.py L387](../../backend/work_queue.py#L387) [work_queue.py L138](../../backend/work_queue.py#L138)
- **Call** · `work_queue.get_producer_brief` → `producer_pool.revision` · Read the game revision in the same snapshot · [work_queue.py L409](../../backend/work_queue.py#L409) [producer_pool.py L87](../../backend/producer_pool.py#L87)
- **Branch** · `work_queue.producer_needs` → `Ready or restore hints` · Exclude protected orders and enforce scope before offering new work · [work_queue.py L291](../../backend/work_queue.py#L291) [work_queue.py L327](../../backend/work_queue.py#L327) [work_queue.py L329](../../backend/work_queue.py#L329) [work_queue.py L332](../../backend/work_queue.py#L332)
- **Branch** · `work_queue.producer_needs` → `Owned checkout` · Offer an active checkout in scope when worker, department, handoff and edit checks permit · [work_queue.py L317](../../backend/work_queue.py#L317) [work_queue.py L321](../../backend/work_queue.py#L321) [work_queue.py L322](../../backend/work_queue.py#L322)
- **Branch** · `producer_session.answers` → `Resume changed work` · Match the last checkout and assignment, then require a resolution, newer version or additional result · [producer_session.py L629](../../kit/tools/producer_session.py#L629) [producer_session.py L631](../../kit/tools/producer_session.py#L631) [producer_session.py L633](../../kit/tools/producer_session.py#L633) [producer_session.py L634](../../kit/tools/producer_session.py#L634)
- **Branch** · `producer_session.answers` → `Cleared question` · A new editor clearance can wake a known order unless it is unsafe or isolated · [producer_session.py L603](../../kit/tools/producer_session.py#L603) [producer_session.py L620](../../kit/tools/producer_session.py#L620) [producer_session.py L621](../../kit/tools/producer_session.py#L621)
- **Branch** · `producer_session.answers` → `Named order or backlog` · Try available named orders before authorized ready or restore hints · [producer_session.py L639](../../kit/tools/producer_session.py#L639) [producer_session.py L640](../../kit/tools/producer_session.py#L640) [producer_session.py L643](../../kit/tools/producer_session.py#L643) [producer_session.py L646](../../kit/tools/producer_session.py#L646)

</details>

**1. Verify setup**<br>
get_game_setup checks the expected key if supplied, reports the registered profile and stores a setup record for the game and key. The local adapter can supply the expected key automatically. Wrong key stops setup. A setup lasts up to 24 hours and a later setup replaces it.<br>
[`work_queue.get_game_setup`](../../backend/work_queue.py#L258) [`work_queue._verify_producer`](../../backend/work_queue.py#L238) [`producer_startup.remember_setup`](../../backend/producer_startup.py#L24)

**2. Surface open handoffs**<br>
get_game_setup returns handoff_flags for the visible work orders. get_producer_brief rebuilds them under startup.handoff_flags. The server checks released submissions, each role’s last run, missing reviewers and completed prerequisites whose links are still open. Reading a flag leaves it visible to the next eligible producer. A stale signal calls for verification. It cannot establish that a worker stopped.<br>
[`producer_startup.handoff_flags`](../../backend/producer_startup.py#L49) [`workflow.released_approvals`](../../backend/workflow.py#L331) [`work_queue._scan_issues`](../../backend/work_queue.py#L276)

**3. Build the project picture**<br>
get_producer_brief reads one snapshot. Startup reconciliation includes visible active and in-review checkouts, pending feedback metadata, interruptions, internal checks, director rounds, Pow Wows and pending requests. startup.overlaps identifies pairs of existing requests with visible orders in common. Replies from completed orders and earlier rounds go to startup.feedback_history and do not drive startup.next_action. Only a lead sees the startup merge queue. Personal feedback text stays scoped.<br>
[`work_queue.get_producer_brief`](../../backend/work_queue.py#L337) [`production.build_snapshot`](../../backend/production.py#L721) [`producer_startup.reconcile`](../../backend/producer_startup.py#L124)

**4. Separate personal duties**<br>
personal selects this user and key’s claims and answers. A separate dispatch plan ranks candidate orders. Startup binds the project picture to the setup, key and game. The revision travels to the inbox. An available order is a candidate. It confers no reservation or grant.<br>
[`producer_brief.personal`](../../backend/producer_brief.py#L124) [`producer_brief.DispatchPlan`](../../backend/producer_brief.py#L14) [`producer_brief.handoff`](../../backend/producer_brief.py#L162)

**5. Choose the operating mode**<br>
A direct request uses the registered game key by default. An Automatic listener retains execution unless the owner explicitly prioritizes direct requests. The compact brief pages ready orders while retaining personal answers and safe continuations. The checkout write rechecks policy on a direct request. Older clients retain the full brief and existing independent operations. A wake never starts a direct run. Supervised work uses the full startup receipt, lease and capacity checks.<br>
[`game_setup.set_interactive`](../../backend/game_setup.py#L154) [`session_limits.interactive`](../../backend/session_limits.py#L23) [`work_queue.compact_brief`](../../backend/work_queue.py#L436) [`work_queue.claim_next_work`](../../backend/work_queue.py#L470)

**6. Check the inbox**<br>
For a supervised request, pass startup.revision as startup_revision to get_inbox for that game with mine enabled. The server includes the routed inbox state in startup_token. Detailed feedback and attachments stay in the inbox. SETUP_REQUIRED means the setup is missing, expired or no longer matches the profile.<br>
[`tickets_inbox.get_inbox`](../../backend/routers/tickets_inbox.py#L523) [`tickets_inbox.build_inbox`](../../backend/routers/tickets_inbox.py#L543) [`producer_startup.inbox_token`](../../backend/producer_startup.py#L241)

**7. Recheck before insertion**<br>
A new request carries startup_token. The writer recomputes the brief inputs and inbox under the write lock. It rejects conflicting pending scopes (SESSION_OVERLAP), another holder (SESSION_RESERVED) and a stuck checkout (SESSION_STUCK). Exact retries can reuse an existing request. STARTUP_REQUIRED or STARTUP_STALE returns 409. Recheck setup, brief and inbox.<br>
[`producer_startup.verify`](../../backend/producer_startup.py#L251) [`production.request_session`](../../backend/production.py#L2010) [`production.request_production_session`](../../backend/production.py#L2036)

> Example with two keys. Key B holds a trout study, and Key A sees no personal checkout. A can still see the visible study under startup.checkouts with mine false. The gate verifies that the data was fetched and remains current. It cannot prove that a model understood the answer or resolved a creative question.

**Records**<br>
[`production_startups`](../../backend/production.py#L136) [`producer_profiles`](../../backend/db.py#L346) [`claims`](../../backend/db.py#L401) [`production_session_requests`](../../backend/production.py#L143) [`production_idempotency`](../../backend/production.py#L125)

**Tests**<br>
[`test_producer_startup`](../../backend/test_producer_startup.py#L1) [`test_producer_ownership`](../../backend/test_producer_ownership.py#L1) [`test_game_setup`](../../backend/test_game_setup.py#L1) [`test_handoff_flags`](../../backend/test_handoff_flags.py#L1)

<a id="permission"></a>

## 04 · Session approval and handoff

Which records let a producer coordinate work, and how does a later client take over?

```mermaid
flowchart TD
  N0["producer_session.connect"]
  N1["production.request_production_session"]
  N2["production.request_session"]
  N3["events.push_notification_ping"]
  N4["production_session_requests"]
  N5["ProductionView.decide"]
  N6["production.decide_request"]
  N7["production_grants"]
  N8["production.acquire_producer_session"]
  N9["production.reconnect_producer_session"]
  N10["producer_recovery.verify"]
  N11["session_limits.occupied"]
  N12["production_leases"]
  N13["producer_session.beat"]
  N14["production.heartbeat_producer_session"]
  N15["producer_session.run"]
  N16["production.end_production_session"]
  N17["production.acquire"]
  N18["production.revoke_grant"]
  N19["producer_session.startup"]
  N20["producer_session.snapshot"]
  N21["work_queue.wait_for_producer_change"]
  N22["Unusable grant"]
  N0 -->|"MCP · No saved request • submit once"| N1
  N1 -->|"Call · Replay check precedes creation"| N2
  N1 -->|"Call · After commit, wake the owner for a new pending request"| N3
  N2 -.->|"Write · Store a request only"| N4
  N5 -.->|"Human · Owner clicks Approve or Decline in Production"| N6
  N6 -.->|"Write · Close pending request on either verdict"| N4
  N6 -.->|"Write · Approval only • bind holder, scope and deadline"| N7
  N0 -->|"MCP · Approved grant and no saved lease"| N8
  N0 -->|"MCP · Existing lease • same identity and deadline, fresh fence"| N9
  N9 -->|"Call · Check the original supervisor and generation"| N10
  N9 -->|"Call · Refuse reconnect while capacity is occupied"| N11
  N9 -.->|"Write · Increment the fence on a live lease"| N12
  N13 -->|"MCP · Check cancellation without extending expiry"| N14
  N15 -->|"MCP · Time threshold reached with no unfinished holds or task"| N16
  N6 -->|"Call · Wake owner tabs after approval or decline"| N3
  N8 -->|"Call · Recheck identity and consume the approved grant"| N17
  N17 -.->|"Write · Create a bounded producer lease"| N12
  N18 -.->|"Write · Owner revokes a grant"| N7
  N0 -->|"Call · Recheck startup before a request, acquisition or reconnect"| N19
  N0 -->|"Call · While waiting, check the request and the associated grant"| N20
  N0 -->|"MCP · Still pending • wait up to 20 seconds before checking again"| N21
  N0 -.->|"Stop · A request disappearing from pending does not establish approval"| N22
```

<details><summary>Connection evidence</summary>

- **MCP** · `producer_session.connect` → `production.request_production_session` · No saved request • submit once · [producer_session.py L260](../../kit/tools/producer_session.py#L260) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L327](../../backend/app.py#L327) [production.py L2417](../../backend/production.py#L2417) [production.py L2408](../../backend/production.py#L2408) [production.py L2036](../../backend/production.py#L2036)
- **Call** · `production.request_production_session` → `production.request_session` · Replay check precedes creation · [production.py L2043](../../backend/production.py#L2043) [production.py L2010](../../backend/production.py#L2010)
- **Call** · `production.request_production_session` → `events.push_notification_ping` · After commit, wake the owner for a new pending request · [production.py L2047](../../backend/production.py#L2047) [events.py L104](../../backend/events.py#L104)
- **Write** · `production.request_session` → `production_session_requests` · Store a request only · [production.py L2022](../../backend/production.py#L2022)
- **Human** · `ProductionView.decide` → `production.decide_request` · Owner clicks Approve or Decline in Production · [ProductionView.tsx L263](../../frontend/src/components/ProductionView.tsx#L263) [production.py L2068](../../backend/production.py#L2068) [production.py L2074](../../backend/production.py#L2074)
- **Write** · `production.decide_request` → `production_session_requests` · Close pending request on either verdict · [production.py L2083](../../backend/production.py#L2083) [production.py L2101](../../backend/production.py#L2101)
- **Write** · `production.decide_request` → `production_grants` · Approval only • bind holder, scope and deadline · [production.py L2103](../../backend/production.py#L2103)
- **MCP** · `producer_session.connect` → `production.acquire_producer_session` · Approved grant and no saved lease · [producer_session.py L279](../../kit/tools/producer_session.py#L279) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L327](../../backend/app.py#L327) [production.py L2420](../../backend/production.py#L2420) [production.py L2408](../../backend/production.py#L2408) [production.py L2197](../../backend/production.py#L2197)
- **MCP** · `producer_session.connect` → `production.reconnect_producer_session` · Existing lease • same identity and deadline, fresh fence · [producer_session.py L288](../../kit/tools/producer_session.py#L288) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L327](../../backend/app.py#L327) [production.py L2423](../../backend/production.py#L2423) [production.py L2408](../../backend/production.py#L2408) [production.py L2226](../../backend/production.py#L2226)
- **Call** · `production.reconnect_producer_session` → `producer_recovery.verify` · Check the original supervisor and generation · [production.py L2232](../../backend/production.py#L2232) [producer_recovery.py L57](../../backend/producer_recovery.py#L57)
- **Call** · `production.reconnect_producer_session` → `session_limits.occupied` · Refuse reconnect while capacity is occupied · [production.py L2239](../../backend/production.py#L2239) [session_limits.py L110](../../backend/session_limits.py#L110)
- **Write** · `production.reconnect_producer_session` → `production_leases` · Increment the fence on a live lease · [production.py L2243](../../backend/production.py#L2243)
- **MCP** · `producer_session.beat` → `production.heartbeat_producer_session` · Check cancellation without extending expiry · [producer_session.py L311](../../kit/tools/producer_session.py#L311) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L327](../../backend/app.py#L327) [production.py L2427](../../backend/production.py#L2427) [production.py L2408](../../backend/production.py#L2408) [production.py L2302](../../backend/production.py#L2302)
- **MCP** · `producer_session.run` → `production.end_production_session` · Time threshold reached with no unfinished holds or task · [producer_session.py L795](../../kit/tools/producer_session.py#L795) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L327](../../backend/app.py#L327) [production.py L2437](../../backend/production.py#L2437) [production.py L2408](../../backend/production.py#L2408) [production.py L2372](../../backend/production.py#L2372)
- **Call** · `production.decide_request` → `events.push_notification_ping` · Wake owner tabs after approval or decline · [production.py L2113](../../backend/production.py#L2113) [events.py L104](../../backend/events.py#L104)
- **Call** · `production.acquire_producer_session` → `production.acquire` · Recheck identity and consume the approved grant · [production.py L2207](../../backend/production.py#L2207) [production.py L2154](../../backend/production.py#L2154)
- **Write** · `production.acquire` → `production_leases` · Create a bounded producer lease · [production.py L2182](../../backend/production.py#L2182)
- **Write** · `production.revoke_grant` → `production_grants` · Owner revokes a grant · [production.py L2136](../../backend/production.py#L2136)
- **Call** · `producer_session.connect` → `producer_session.startup` · Recheck startup before a request, acquisition or reconnect · [producer_session.py L247](../../kit/tools/producer_session.py#L247) [producer_session.py L255](../../kit/tools/producer_session.py#L255) [producer_session.py L257](../../kit/tools/producer_session.py#L257) [producer_session.py L276](../../kit/tools/producer_session.py#L276) [producer_session.py L282](../../kit/tools/producer_session.py#L282) [producer_session.py L199](../../kit/tools/producer_session.py#L199)
- **Call** · `producer_session.connect` → `producer_session.snapshot` · While waiting, check the request and the associated grant · [producer_session.py L268](../../kit/tools/producer_session.py#L268) [producer_session.py L294](../../kit/tools/producer_session.py#L294) [producer_session.py L216](../../kit/tools/producer_session.py#L216)
- **MCP** · `producer_session.connect` → `work_queue.wait_for_producer_change` · Still pending • wait up to 20 seconds before checking again · [producer_session.py L272](../../kit/tools/producer_session.py#L272) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L325](../../backend/app.py#L325) [work_queue.py L38](../../backend/work_queue.py#L38) [work_queue.py L677](../../backend/work_queue.py#L677) [work_queue.py L678](../../backend/work_queue.py#L678)
- **Stop** · `producer_session.connect` → `Unusable grant` · A request disappearing from pending does not establish approval · [producer_session.py L270](../../kit/tools/producer_session.py#L270) [producer_session.py L273](../../kit/tools/producer_session.py#L273) [producer_session.py L274](../../kit/tools/producer_session.py#L274) [producer_session.py L223](../../kit/tools/producer_session.py#L223)

</details>

**1. Ask for a window**<br>
A request describes client, scope, worker limit and duration. Retrying the same operation can return its recorded receipt. A request is pending until the owner acts. A request cannot start workers.<br>
[`production.request_session`](../../backend/production.py#L2010) [`production.replay`](../../backend/production.py#L537) [`production.remember`](../../backend/production.py#L551)

**2. Owner decides**<br>
decide_request checks the signed-in game owner and pending state. Approval validates that the selected key belongs to an eligible lead. The writer checks every named order against that user and key before creating the grant. Decline closes the request. A conflicting holder or Stuck order leaves the request pending. The owner can decline it.<br>
[`production.decide_request`](../../backend/production.py#L2069) [`production._key_owner_actor`](../../backend/production.py#L2117) [`producer_startup.verify_scope`](../../backend/producer_startup.py#L269)

**3. Acquire once**<br>
acquire checks the holder user, key, client, unused grant and expiry. Simultaneous grants require disjoint named scopes and separate producer and runner keys. Under the write lock it checks all named orders again before consuming the grant and assigning a new fence number. A conflict leaves the grant unused. Retry after the handoff if the grant is still valid.<br>
[`production.acquire`](../../backend/production.py#L2154) [`producer_startup.recheck_scope`](../../backend/producer_startup.py#L290) [`production.acquire_producer_session`](../../backend/production.py#L2197)

**4. Coordinate and stop**<br>
Lease-bound order writes check the live lease, identity, fence and approved scope. Heartbeats report cancellation. The owner can revoke. End collects open worker information in a handoff. A heartbeat does not extend authorization. The supervisor must stop its local processes.<br>
[`production._order_writer`](../../backend/production.py#L567) [`production.heartbeat_producer_session`](../../backend/production.py#L2302) [`production.revoke_grant`](../../backend/production.py#L2126) [`production.end`](../../backend/production.py#L2345)

> A session coordinates broader production. Assigned checkout work has its own authorization path. The lease is not a universal middleware check on every tool. It also does not grant merge approval.

**Records**<br>
[`production_session_requests`](../../backend/production.py#L143) [`production_grants`](../../backend/production.py#L167) [`production_leases`](../../backend/production.py#L186) [`production_worker_runs`](../../backend/production.py#L237) [`production_checkpoints`](../../backend/production.py#L265)

**Tests**<br>
[`test_production`](../../backend/test_production.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1) [`test_producer_ownership`](../../backend/test_producer_ownership.py#L1) [`test_producer_startup`](../../backend/test_producer_startup.py#L1)

<a id="planning"></a>

## 05 · Planning and acceptance

What makes a proposed idea eligible, and who says a feature is complete?

```mermaid
flowchart TD
  N0["native_orders.create_work_order"]
  N1["roadmap.require_target"]
  N2["claims.mint_next_wo"]
  N3["native_orders._save"]
  N4["native_orders.edit_work_order"]
  N5["native_orders._locked"]
  N6["planning.decide"]
  N7["roadmap.apply_change"]
  N8["roadmap._require_access"]
  N9["roadmap._publish_edition"]
  N10["roadmap._decision"]
  N11["roadmap._link"]
  N12["roadmap._document"]
  N13["roadmap_dependencies"]
  N0 -->|"Call · Validate the selected roadmap target"| N1
  N0 -->|"Call · Allocate the work order ID"| N2
  N0 -->|"Call · Store the first brief"| N3
  N4 -->|"Call · Check edit locks"| N5
  N4 -->|"Call · Save the revision"| N3
  N6 -->|"Call · Apply the requested decision"| N7
  N7 -->|"Call · Check actor and operation"| N8
  N7 -->|"Call · Save library content and resolve the author from the connection"| N9
  N7 -->|"Call · Decision case"| N10
  N7 -->|"Call · Order or dependency link case"| N11
  N9 -->|"Call · Append text, producer credit and links"| N12
  N9 -->|"Call · Accept a human director’s own edit"| N10
  N11 -.->|"Write · Add dependency on the matching operation"| N13
```

<details><summary>Connection evidence</summary>

- **Call** · `native_orders.create_work_order` → `roadmap.require_target` · Validate the selected roadmap target · [native_orders.py L121](../../backend/native_orders.py#L121) [roadmap.py L275](../../backend/roadmap.py#L275)
- **Call** · `native_orders.create_work_order` → `claims.mint_next_wo` · Allocate the work order ID · [native_orders.py L122](../../backend/native_orders.py#L122) [claims.py L408](../../backend/claims.py#L408)
- **Call** · `native_orders.create_work_order` → `native_orders._save` · Store the first brief · [native_orders.py L131](../../backend/native_orders.py#L131) [native_orders.py L93](../../backend/native_orders.py#L93)
- **Call** · `native_orders.edit_work_order` → `native_orders._locked` · Check edit locks · [native_orders.py L143](../../backend/native_orders.py#L143) [native_orders.py L77](../../backend/native_orders.py#L77)
- **Call** · `native_orders.edit_work_order` → `native_orders._save` · Save the revision · [native_orders.py L151](../../backend/native_orders.py#L151) [native_orders.py L93](../../backend/native_orders.py#L93)
- **Call** · `planning.decide` → `roadmap.apply_change` · Apply the requested decision · [planning.py L218](../../backend/planning.py#L218) [roadmap.py L350](../../backend/roadmap.py#L350)
- **Call** · `roadmap.apply_change` → `roadmap._require_access` · Check actor and operation · [roadmap.py L354](../../backend/roadmap.py#L354) [roadmap.py L123](../../backend/roadmap.py#L123)
- **Call** · `roadmap.apply_change` → `roadmap._publish_edition` · Save library content and resolve the author from the connection · [roadmap.py L373](../../backend/roadmap.py#L373) [roadmap.py L254](../../backend/roadmap.py#L254)
- **Call** · `roadmap.apply_change` → `roadmap._decision` · Decision case · [roadmap.py L377](../../backend/roadmap.py#L377) [roadmap.py L314](../../backend/roadmap.py#L314)
- **Call** · `roadmap.apply_change` → `roadmap._link` · Order or dependency link case · [roadmap.py L379](../../backend/roadmap.py#L379) [roadmap.py L283](../../backend/roadmap.py#L283)
- **Call** · `roadmap._publish_edition` → `roadmap._document` · Append text, producer credit and links · [roadmap.py L261](../../backend/roadmap.py#L261) [roadmap.py L224](../../backend/roadmap.py#L224)
- **Call** · `roadmap._publish_edition` → `roadmap._decision` · Accept a human director’s own edit · [roadmap.py L264](../../backend/roadmap.py#L264) [roadmap.py L314](../../backend/roadmap.py#L314)
- **Write** · `roadmap._link` → `roadmap_dependencies` · Add dependency on the matching operation · [roadmap.py L306](../../backend/roadmap.py#L306)

</details>

**1. Define a target**<br>
The roadmap connects stable items to milestones. Each revision carries the outcome, criteria, state and position. Project contributors may propose new items or links. Leads control plan changes beyond these proposals. Expected versions protect a newer edit from a stale client.<br>
[`planning.read_plan`](../../backend/planning.py#L58) [`roadmap.apply_change`](../../backend/roadmap.py#L350) [`roadmap._require_access`](../../backend/roadmap.py#L123) [`roadmap._expect`](../../backend/roadmap.py#L139)

**2. Create a work order**<br>
create_work_order requires a registered department and confirmed milestone-feature pair. One transaction mints the number, writes the ready order, links the target and saves the first Markdown brief. A new order remains unclaimed. Editing preserves its identity and requires the current brief revision.<br>
[`native_orders.create_work_order`](../../backend/native_orders.py#L110) [`native_orders._save`](../../backend/native_orders.py#L93) [`native_orders.edit_work_order`](../../backend/native_orders.py#L135)

**3. Resolve dependencies**<br>
Confirmed edges feed roadmap_active_blockers. SQL triggers reject cycles. DispatchPlan reads confirmed targets and blockers, ranks the current milestone first and favors work that unblocks other orders within that group. The dependency record must be resolved or removed. A note about completion does not change the edge.<br>
[`producer_brief.DispatchPlan`](../../backend/producer_brief.py#L14) [`claims.require_clear_dependencies`](../../backend/claims.py#L556) [`roadmap._link`](../../backend/roadmap.py#L283)

**4. Version the design**<br>
The document catalog resolves current editions and links. A director save accepts its edition. A paired producer publishes immediately with a saved byline. Other contributors and imports submit pending editions. Assignment packages reference the edition and its decision version. A changed edition or decision can require a fresh check before delivery.<br>
[`document_library.catalog`](../../backend/document_library.py#L49) [`document_library.save_document`](../../backend/document_library.py#L130) [`assignments._edition_changes`](../../backend/assignments.py#L47)

**5. Accept an edition**<br>
The director records evidence for a specific current revision. The decision writer checks version and criterion references. The studio_check_decision trigger independently enforces project ownership, revision and decision sequence. Supporting features have a separate count. A merged WO does not automatically accept the target.<br>
[`roadmap._decision`](../../backend/roadmap.py#L314) [`planning.decide`](../../backend/planning.py#L214) [`document_library.decide`](../../backend/document_library.py#L137)

> A WO can contribute to several features. Check each confirmed link and its milestone. Progress counts and owner acceptance answer different questions.

**Records**<br>
[`roadmap_items`](../../backend/migrations/001_roadmap.sql#L3) [`roadmap_targets`](../../backend/migrations/001_roadmap.sql#L17) [`roadmap_revisions`](../../backend/migrations/001_roadmap.sql#L27) [`roadmap_feature_orders`](../../backend/migrations/001_roadmap.sql#L57) [`roadmap_dependencies`](../../backend/migrations/001_roadmap.sql#L70) [`roadmap_active_blockers`](../../backend/migrations/001_roadmap.sql#L225) [`studio_document_revisions`](../../backend/migrations/001_roadmap.sql#L114) [`studio_decisions`](../../backend/migrations/001_roadmap.sql#L144) [`native_work_orders`](../../backend/migrations/002_native_orders.sql#L2) [`production_orders`](../../backend/production.py#L74)

**Tests**<br>
[`test_planning`](../../backend/test_planning.py#L1) [`test_native_orders`](../../backend/test_native_orders.py#L1) [`test_roadmap`](../../backend/test_roadmap.py#L1) [`test_document_library`](../../backend/test_document_library.py#L1)

<a id="checkout"></a>

## 06 · Checkout and transfer

How does the database prevent two workers from owning the same change?

```mermaid
flowchart TD
  N0["work_queue.claim_next_work"]
  N1["session_limits.interactive"]
  N2["work_queue.list_available_work"]
  N3["work_queue.candidates"]
  N4["claims.insert_claim"]
  N5["claims.publish_claim"]
  N6["claims.find_path_warnings"]
  N7["session_limits.authorize"]
  N8["claims"]
  N9["claims.heartbeat_claim"]
  N10["claims.can_act_on_claim"]
  N11["claims.reserve_branch"]
  N12["producer_session.provision"]
  N13["git worktree add"]
  N14["producer_session.launch"]
  N15["codex exec"]
  N16["producer_session.turn"]
  N17["Codex instructions"]
  N0 -->|"Call · Recheck direct request policy for WO selection"| N1
  N2 -->|"Call · Compute available work"| N3
  N0 -->|"Call · Re-evaluate eligible candidates"| N3
  N0 -->|"Call · Reserve selected work under the write lock"| N4
  N0 -->|"Call · Publish the resulting claim"| N5
  N4 -->|"Call · Look for overlapping paths"| N6
  N4 -->|"Call · Check applicable session restrictions"| N7
  N4 -.->|"Write · Write the reservation"| N8
  N9 -->|"Call · Verify the current holder"| N10
  N9 -->|"Call · If a branch is supplied, reserve it"| N11
  N12 -->|"Process · Create a new local branch off the configured base. The producer must separately claim the order"| N13
  N14 -->|"Process · Child runs in the order worktree with a pinned MCP adapter"| N15
  N16 -.->|"Instruction · The prompt delegates work. Actual tool calls depend on the harness"| N17
```

<details><summary>Connection evidence</summary>

- **Call** · `work_queue.claim_next_work` → `session_limits.interactive` · Recheck direct request policy for WO selection · [work_queue.py L480](../../backend/work_queue.py#L480) [session_limits.py L23](../../backend/session_limits.py#L23)
- **Call** · `work_queue.list_available_work` → `work_queue.candidates` · Compute available work · [work_queue.py L466](../../backend/work_queue.py#L466) [work_queue.py L138](../../backend/work_queue.py#L138)
- **Call** · `work_queue.claim_next_work` → `work_queue.candidates` · Re-evaluate eligible candidates · [work_queue.py L488](../../backend/work_queue.py#L488) [work_queue.py L138](../../backend/work_queue.py#L138)
- **Call** · `work_queue.claim_next_work` → `claims.insert_claim` · Reserve selected work under the write lock · [work_queue.py L495](../../backend/work_queue.py#L495) [claims.py L642](../../backend/claims.py#L642)
- **Call** · `work_queue.claim_next_work` → `claims.publish_claim` · Publish the resulting claim · [work_queue.py L498](../../backend/work_queue.py#L498) [claims.py L552](../../backend/claims.py#L552)
- **Call** · `claims.insert_claim` → `claims.find_path_warnings` · Look for overlapping paths · [claims.py L736](../../backend/claims.py#L736) [claims.py L174](../../backend/claims.py#L174)
- **Call** · `claims.insert_claim` → `session_limits.authorize` · Check applicable session restrictions · [claims.py L761](../../backend/claims.py#L761) [session_limits.py L88](../../backend/session_limits.py#L88)
- **Write** · `claims.insert_claim` → `claims` · Write the reservation · [claims.py L767](../../backend/claims.py#L767)
- **Call** · `claims.heartbeat_claim` → `claims.can_act_on_claim` · Verify the current holder · [claims.py L837](../../backend/claims.py#L837) [claims.py L455](../../backend/claims.py#L455)
- **Call** · `claims.heartbeat_claim` → `claims.reserve_branch` · If a branch is supplied, reserve it · [claims.py L848](../../backend/claims.py#L848) [claims.py L315](../../backend/claims.py#L315)
- **Process** · `producer_session.provision` → `git worktree add` · Create a new local branch off the configured base. The producer must separately claim the order · [producer_session.py L168](../../kit/tools/producer_session.py#L168) [producer_session.py L171](../../kit/tools/producer_session.py#L171)
- **Process** · `producer_session.launch` → `codex exec` · Child runs in the order worktree with a pinned MCP adapter · [producer_session.py L324](../../kit/tools/producer_session.py#L324) [producer_session.py L345](../../kit/tools/producer_session.py#L345) [producer_session.py L327](../../kit/tools/producer_session.py#L327)
- **Instruction** · `producer_session.turn` → `Codex instructions` · The prompt delegates work. Actual tool calls depend on the harness · [producer_session.py L688](../../kit/tools/producer_session.py#L688) [producer_session.py L703](../../kit/tools/producer_session.py#L703) [producer_session.py L34](../../kit/tools/producer_session.py#L34)

</details>

**1. Find candidates**<br>
The queue filters requested changes by current round and routing. For a ready WO it checks confirmed targets, blockers, lease scope where applicable, visibility, existing claims and worker state. The list is a preview. Another producer may act before checkout.<br>
[`work_queue.candidates`](../../backend/work_queue.py#L138) [`work_queue.list_available_work`](../../backend/work_queue.py#L462)

**2. Reserve atomically**<br>
claim_next_work selects again in a transaction. insert_claim follows related tickets and reviews to the WO, checks all departments, normalizes paths and compares reservations. Branch and target uniqueness protect concurrent writers. A lost selection can return a null claim. A conflicting explicit reservation can return 409.<br>
[`work_queue.claim_next_work`](../../backend/work_queue.py#L470) [`claims.insert_claim`](../../backend/claims.py#L642) [`claims.find_path_warnings`](../../backend/claims.py#L174) [`claims.reserve_branch`](../../backend/claims.py#L315)

**3. Track the holder**<br>
Ordinary expiry respects active writers, open questions and merge locks. In the shared pool a warning allows continued work. Only unused reservations time out automatically. Submitted work enters in_review. An in-review checkout can still have a recorded answer. See Checkout status.<br>
[`claims.heartbeat_claim`](../../backend/claims.py#L822) [`claims.expire_stale_claims`](../../backend/claims.py#L108) [`claims.on_review_uploaded`](../../backend/claims.py#L332)

**4. Transfer or recover**<br>
A human transfer checks recipient permissions, unfinished worker IDs and versions, and any integration lock. The assignment version changes. An expired checkout can be recovered separately when no newer checkout has replaced it. Confirming a stop records an interruption. It does not terminate a worker.<br>
[`claims.reassign_claim`](../../backend/claims.py#L975) [`workflow.confirm_handoff`](../../backend/workflow.py#L38) [`team.recover`](../../backend/team.py#L243)

> After a transfer the new producer requests the same checkout ID with its own key and reads the checkpoint. A new worker run keeps the former holder’s evidence intact.

**Records**<br>
[`claims`](../../backend/db.py#L401) [`production_worker_runs`](../../backend/production.py#L237) [`production_checkpoints`](../../backend/production.py#L265) [`merge_locks`](../../backend/db.py#L616)

**Tests**<br>
[`test_checkout_departments`](../../backend/test_checkout_departments.py#L1) [`test_producer_ownership`](../../backend/test_producer_ownership.py#L1) [`test_multi_machine`](../../backend/test_multi_machine.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1)

<a id="status"></a>

## 07 · Checkout status and Stuck

Why can a producer hold work even when the director has nothing to review?

```mermaid
flowchart TD
  N0["team.dashboard"]
  N1["review_flow.current_rounds"]
  N2["workflow.checkout_states"]
  N3["workflow.integration_checks"]
  N4["workflow.checkout_status"]
  N5["review_flow.scope"]
  N0 -->|"Call · Resolve active rounds"| N1
  N0 -->|"Call · Derive status for the dashboard"| N2
  N0 -->|"Call · Compute delivery checks"| N3
  N2 -->|"Call · Classify individual checkouts"| N4
  N1 -->|"Call · Group related rounds"| N5
```

<details><summary>Connection evidence</summary>

- **Call** · `team.dashboard` → `review_flow.current_rounds` · Resolve active rounds · [team.py L109](../../backend/team.py#L109) [review_flow.py L11](../../backend/review_flow.py#L11)
- **Call** · `team.dashboard` → `workflow.checkout_states` · Derive status for the dashboard · [team.py L111](../../backend/team.py#L111) [workflow.py L310](../../backend/workflow.py#L310)
- **Call** · `team.dashboard` → `workflow.integration_checks` · Compute delivery checks · [team.py L110](../../backend/team.py#L110) [workflow.py L215](../../backend/workflow.py#L215)
- **Call** · `workflow.checkout_states` → `workflow.checkout_status` · Classify individual checkouts · [workflow.py L325](../../backend/workflow.py#L325) [workflow.py L291](../../backend/workflow.py#L291)
- **Call** · `review_flow.current_rounds` → `review_flow.scope` · Group related rounds · [review_flow.py L20](../../backend/review_flow.py#L20) [review_flow.py L6](../../backend/review_flow.py#L6)

</details>

**1. Find the review**<br>
Checkouts resolves the submitted review, or the review target when applicable. Current rounds are grouped by game, normalized WO and discussion. The merge queue has priority for eligible entries. An old or explicitly replaced round cannot become current through a filter.<br>
[`team.dashboard`](../../backend/team.py#L32) [`review_flow.scope`](../../backend/review_flow.py#L6) [`review_flow.current_rounds`](../../backend/review_flow.py#L11)

**2. Classify the reservation**<br>
An active checkout without a review link is Checked Out. An in-review checkout must have its own submission, even if it targets a review. A missing or mismatched link makes it Stuck. CHECKOUT_NO_REVIEW and CHECKOUT_REVIEW_MISSING distinguish these failures.<br>
[`workflow.checkout_states`](../../backend/workflow.py#L310) [`workflow.checkout_status`](../../backend/workflow.py#L291) [`CheckoutCard.CheckoutCard`](../../frontend/src/components/CheckoutCard.tsx#L103)

**3. Classify the live round**<br>
Only needs_review means Awaiting Review. A known answer, requested change, approval or Pow Wow has its own label. A stale round or unknown status falls back to Stuck. CHECKOUT_REVIEW_STALE and CHECKOUT_STATUS_UNKNOWN identify uncertain states.<br>
[`workflow.checkout_states`](../../backend/workflow.py#L310) [`workflow.checkout_status`](../../backend/workflow.py#L291) [`TeamView.TeamView`](../../frontend/src/components/TeamView.tsx#L16)

**4. Keep a diagnostic trail**<br>
The project scan carries checkout IDs and error codes into diagnostics. Repeated observations of the same open issue are coalesced. Seeing a corrected record can close the prior incident. A closed diagnostic leaves the review and its decision history intact.<br>
[`diagnostics.record_request`](../../backend/diagnostics.py#L166) [`diagnostics.write`](../../backend/diagnostics.py#L68) [`Diagnostics.Diagnostics`](../../frontend/src/components/Diagnostics.tsx#L116)

> Trace a discrepancy by checkout ID, linked review ID and current round. Compare the claim state, the displayed checkout status and Production’s next actor. Each represents a different fact.

**Records**<br>
[`claims`](../../backend/db.py#L401) [`reviews`](../../backend/db.py#L84) [`review_replacements`](../../backend/production.py#L284) [`logs`](../../backend/diagnostics.py#L32)

**Tests**<br>
[`test_diagnostics`](../../backend/test_diagnostics.py#L1) [`test_team_delivery`](../../backend/test_team_delivery.py#L1) [`test_review_flow`](../../backend/test_review_flow.py#L1)

<a id="statehistory"></a>

## 08 · Shared work order cards and state history

How can you verify the same work order across views and trace what changed?

```mermaid
flowchart TD
  N0["db.init_db"]
  N1["state_tracking.install"]
  N2["state_tracking.install_stream"]
  N3["db.get_conn"]
  N4["state_tracking.attach_origin"]
  N5["diagnostics.state_history"]
  N6["state_tracking.history"]
  N7["state_tracking.audit"]
  N8["production._build_snapshot"]
  N9["workflow.order_card"]
  N0 -->|"Call · Install tracking during initialization"| N1
  N1 -->|"Call · Build per-stream tracking"| N2
  N3 -->|"Call · Bind the request origin"| N4
  N5 -->|"Call · Load state transitions"| N6
  N6 -->|"Call · Include integrity findings"| N7
  N8 -->|"Call · Project an order into its card"| N9
```

<details><summary>Connection evidence</summary>

- **Call** · `db.init_db` → `state_tracking.install` · Install tracking during initialization · [db.py L639](../../backend/db.py#L639) [state_tracking.py L140](../../backend/state_tracking.py#L140)
- **Call** · `state_tracking.install` → `state_tracking.install_stream` · Build per-stream tracking · [state_tracking.py L154](../../backend/state_tracking.py#L154) [state_tracking.py L103](../../backend/state_tracking.py#L103)
- **Call** · `db.get_conn` → `state_tracking.attach_origin` · Bind the request origin · [db.py L694](../../backend/db.py#L694) [state_tracking.py L19](../../backend/state_tracking.py#L19)
- **Call** · `diagnostics.state_history` → `state_tracking.history` · Load state transitions · [diagnostics.py L342](../../backend/diagnostics.py#L342) [state_tracking.py L198](../../backend/state_tracking.py#L198)
- **Call** · `state_tracking.history` → `state_tracking.audit` · Include integrity findings · [state_tracking.py L219](../../backend/state_tracking.py#L219) [state_tracking.py L163](../../backend/state_tracking.py#L163)
- **Call** · `production._build_snapshot` → `workflow.order_card` · Project an order into its card · [production.py L1068](../../backend/production.py#L1068) [workflow.py L374](../../backend/workflow.py#L374)

</details>

**1. Install the journal**<br>
Startup installs the rules, stream triggers and an initial inventory in one SQLite transaction. Each stream identifies the game, record, state and any version or work order. The inventory uses the observation time. Restarting does not duplicate the inventory or invent earlier transitions.<br>
[`db.init_db`](../../backend/db.py#L517) [`state_tracking.install`](../../backend/state_tracking.py#L140) [`state_tracking.streams`](../../backend/state_tracking.py#L48)

**2. Verify the write**<br>
A heartbeat cannot submit a review. SQLite checks the actual submission link, protected reviews, merge proof, versions and roadmap parent relationships. The service also checks current rounds, permissions and remote Git evidence. A rejected write rolls back. The request log can still record the failure code.<br>
[`claims.heartbeat_claim`](../../backend/claims.py#L822) [`state_checkout_issues`](../../backend/state_rules.sql#L46) [`state_integration_issues`](../../backend/state_rules.sql#L123) [`db.get_conn`](../../backend/db.py#L688)

**3. Record the change**<br>
A trigger on each tracked table writes the old and new values alongside the change. A temporary trigger links the request, user and key when available. Direct SQLite writers can record changes without a web request. A rolled-back change leaves no history entry. Sequence numbers order committed entries.<br>
[`state_tracking.install_stream`](../../backend/state_tracking.py#L103) [`state_tracking.attach_origin`](../../backend/state_tracking.py#L19) [`diagnostics.TraceRequests`](../../backend/diagnostics.py#L192)

**4. Compute one card**<br>
The snapshot joins current rounds, checkout state, queue eligibility, worker activity and blockers. Each order has one card with its ID, title, department, holder, agent and progress. A checkout problem takes precedence. An unresolved live approval that arrived after its checkout closed can also leave a managed order Stuck without a current holder. An open dependency prevents an idle order from appearing Ready. A review verdict belongs to its round.<br>
[`production.build_snapshot`](../../backend/production.py#L721) [`production._build_snapshot`](../../backend/production.py#L731) [`workflow.display_status`](../../backend/workflow.py#L345) [`workflow.order_card`](../../backend/workflow.py#L374)

**5. Render each view**<br>
The shared heading reads the card. Dependencies draws connections and Roadmap adds milestone and feature placement. All Reviews groups by game and work order. Each matching round has its own preview, question and verdict beneath the order. Standalone reviews use the same preview. Checkouts retains reservation controls. The card badge is shared. The surrounding view can add actions and evidence.<br>
[`WorkOrderCard.WorkOrderCard`](../../frontend/src/components/WorkOrderCard.tsx#L45) [`workStatus.workStatus`](../../frontend/src/components/workStatus.ts#L31) [`ProductionView.ProductionView`](../../frontend/src/components/ProductionView.tsx#L173) [`RoadmapView.RoadmapView`](../../frontend/src/components/RoadmapView.tsx#L165) [`reviewGroups.groupReviews`](../../frontend/src/components/reviewGroups.ts#L35) [`ReviewOrderCard.ReviewOrderCard`](../../frontend/src/components/ReviewOrderCard.tsx#L89) [`ReviewOrderCard.ReviewPreview`](../../frontend/src/components/ReviewOrderCard.tsx#L47)

**6. Trace an inconsistency**<br>
The site administrator selects a game and searches by entity, WO or request ID. Game checks run on the current records. A trace link opens the matching diagnostic request while retained. An issue flags a record for investigation. Reading history never advances it.<br>
[`StateHistory.StateHistory`](../../frontend/src/components/StateHistory.tsx#L26) [`diagnostics.state_history`](../../backend/diagnostics.py#L330) [`state_tracking.history`](../../backend/state_tracking.py#L198) [`state_tracking.audit`](../../backend/state_tracking.py#L163)

> In the disposable test, an attempted heartbeat into review returns STATE_SUBMISSION_REQUIRED. No state changes. A real review submission then changes the same checkout from active to in_review and the card to Awaiting Review.

**Records**<br>
[`state_history`](../../backend/state_rules.sql#L2) [`state_origin`](../../backend/state_rules.sql#L16) [`state_checkout_issues`](../../backend/state_rules.sql#L46) [`state_integration_issues`](../../backend/state_rules.sql#L123) [`production_orders`](../../backend/production.py#L74) [`roadmap_revisions`](../../backend/migrations/001_roadmap.sql#L27) [`claims`](../../backend/db.py#L401) [`reviews`](../../backend/db.py#L84)

**Tests**<br>
[`test_state_tracking`](../../backend/test_state_tracking.py#L1) [`test_diagnostics`](../../backend/test_diagnostics.py#L1) [`test_team_delivery`](../../backend/test_team_delivery.py#L1) [`test_planning`](../../backend/test_planning.py#L1)

<a id="assignment"></a>

## 09 · Worker assignment and evidence

What does a department receive, and how is its return checked?

```mermaid
flowchart TD
  N0["assignments.build"]
  N1["assignments._brief"]
  N2["assignments._documents"]
  N3["assignments._return_template"]
  N4["production.progress"]
  N5["production._order_writer"]
  N6["production._worker_update"]
  N7["department_results._submit"]
  N8["department_results._save"]
  N9["department_results._validate_assignment"]
  N10["department_results._validate"]
  N11["department_results"]
  N0 -->|"Call · Read the order brief"| N1
  N0 -->|"Call · Resolve documents"| N2
  N0 -->|"Call · Build the expected return"| N3
  N4 -->|"Call · Check order write access"| N5
  N4 -->|"Call · Validate the worker update"| N6
  N7 -->|"Call · Reconstruct current assignment"| N0
  N7 -->|"Call · Record a non-replayed result"| N8
  N8 -->|"Call · Check assignment"| N9
  N8 -->|"Call · Check evidence"| N10
  N8 -->|"Call · Record corresponding progress"| N4
  N8 -.->|"Write · Persist the department result"| N11
```

<details><summary>Connection evidence</summary>

- **Call** · `assignments.build` → `assignments._brief` · Read the order brief · [assignments.py L175](../../backend/assignments.py#L175) [assignments.py L18](../../backend/assignments.py#L18)
- **Call** · `assignments.build` → `assignments._documents` · Resolve documents · [assignments.py L181](../../backend/assignments.py#L181) [assignments.py L60](../../backend/assignments.py#L60)
- **Call** · `assignments.build` → `assignments._return_template` · Build the expected return · [assignments.py L244](../../backend/assignments.py#L244) [assignments.py L102](../../backend/assignments.py#L102)
- **Call** · `production.progress` → `production._order_writer` · Check order write access · [production.py L1878](../../backend/production.py#L1878) [production.py L567](../../backend/production.py#L567)
- **Call** · `production.progress` → `production._worker_update` · Validate the worker update · [production.py L1904](../../backend/production.py#L1904) [production.py L1937](../../backend/production.py#L1937) [production.py L1822](../../backend/production.py#L1822)
- **Call** · `department_results._submit` → `assignments.build` · Reconstruct current assignment · [department_results.py L291](../../backend/department_results.py#L291) [assignments.py L133](../../backend/assignments.py#L133)
- **Call** · `department_results._submit` → `department_results._save` · Record a non-replayed result · [department_results.py L300](../../backend/department_results.py#L300) [department_results.py L204](../../backend/department_results.py#L204)
- **Call** · `department_results._save` → `department_results._validate_assignment` · Check assignment · [department_results.py L207](../../backend/department_results.py#L207) [department_results.py L101](../../backend/department_results.py#L101)
- **Call** · `department_results._save` → `department_results._validate` · Check evidence · [department_results.py L221](../../backend/department_results.py#L221) [department_results.py L110](../../backend/department_results.py#L110)
- **Call** · `department_results._save` → `production.progress` · Record corresponding progress · [department_results.py L224](../../backend/department_results.py#L224) [production.py L1874](../../backend/production.py#L1874)
- **Write** · `department_results._save` → `department_results` · Persist the department result · [department_results.py L258](../../backend/department_results.py#L258)

</details>

**1. Build the assignment**<br>
build requires a matching project, checkout ID, user and key. It validates expiry and the linked department chain. The package includes brief, registered role, targets, feedback, document editions, edit holds and latest checkpoint. An unknown role, unresolved blocker or missing path reservation appears as an edit hold.<br>
[`assignments.build`](../../backend/assignments.py#L133) [`assignments._brief`](../../backend/assignments.py#L18) [`assignments._documents`](../../backend/assignments.py#L60)

**2. Bind the work**<br>
The return template fingerprints scope, holder, checkout version, branch, paths, brief, document editions, related rounds and pending answers. It assigns each criterion a milestone, feature and one-based index. A heartbeat alone does not change the assignment revision. A transfer or scope change can.<br>
[`assignments._return_template`](../../backend/assignments.py#L102) [`producer_brief.edition_map`](../../backend/producer_brief.py#L76)

**3. Record the worker**<br>
Progress validates the actor, claim, role and reservation. A first update creates the worker run. Later updates compare run ID and version. Every update appends a checkpoint with the next step, evidence and remaining checks. An unfinished run in the same role blocks a duplicate. A stale run version returns 409.<br>
[`production.progress`](../../backend/production.py#L1874) [`production._worker_update`](../../backend/production.py#L1822) [`production._run_matches_claim`](../../backend/production.py#L650)

**4. Validate the return**<br>
The producer submits a result against the current assignment. Validation checks allowed role, changed paths, full revision format, unique evidence IDs, criterion names, references and file types. The server computes attachment hashes for retries. Out-of-scope paths or invented criteria are rejected. Missing proof and failed checks are recorded as gaps.<br>
[`department_results._submit`](../../backend/department_results.py#L270) [`department_results._validate`](../../backend/department_results.py#L110) [`department_results._check_media`](../../backend/department_results.py#L82)

**5. Append the evidence**<br>
The stored report preserves its context. The response contains gaps, a review draft and updated workflow state. Corrections use a new result. Reviewers can retrieve history and authorized files. A valid report does not publish a review. The producer still inspects the actual diff and media.<br>
[`department_results._save`](../../backend/department_results.py#L204) [`department_results.get_department_results`](../../backend/department_results.py#L343) [`department_results.download`](../../backend/department_results.py#L366)

> A passing check points to evidence IDs within its own report. The server checks the structure and presence of that evidence. Department staff and the producer judge what it demonstrates.

**Records**<br>
[`claims`](../../backend/db.py#L401) [`production_worker_runs`](../../backend/production.py#L237) [`production_checkpoints`](../../backend/production.py#L265) [`department_results`](../../backend/production.py#L219)

**Tests**<br>
[`test_department_results`](../../backend/test_department_results.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1) [`test_producer_ownership`](../../backend/test_producer_ownership.py#L1)

<a id="delivery"></a>

## 10 · Editorial clearance and publication

Which checks protect a commit-backed review before it replaces an earlier round?

```mermaid
flowchart TD
  N0["work_queue.submit_for_review"]
  N1["reviews.publish_review"]
  N2["department_results.ask_creative_question"]
  N3["reviewstudio_mcp._handle_local_create_review"]
  N4["reviews.create_review"]
  N5["reviews.check_submission"]
  N6["workflow.before_publish"]
  N7["claims.on_review_uploaded"]
  N8["workflow.pin"]
  N9["producer_recovery.record_publication"]
  N10["reviews._notify_new_review"]
  N11["workflow.review"]
  N12["workflow.creative_question"]
  N13["department_results.cleared_study"]
  N14["Preserve checkout"]
  N15["db.init_db"]
  N16["review_parents.install"]
  N17["review_parents.discussion_parent"]
  N18["review_parents.ensure_order"]
  N19["review_parents.create"]
  N20["claims.mint_next_wo"]
  N21["reviews.update_review"]
  N22["review_parents.require"]
  N23["production_orders"]
  N24["reviews"]
  N0 -->|"Call · Text-only checkout submission"| N1
  N2 -->|"Call · Question with saved evidence and a study receipt"| N1
  N3 -->|"HTTP · Multipart media upload"| N4
  N4 -->|"Call · Pass metadata and uploaded files"| N1
  N1 -->|"Call · Validate submission access"| N5
  N1 -->|"Call · Apply relevant workflow gates"| N6
  N1 -->|"Call · Update linked checkout"| N7
  N1 -->|"Call · Bind relevant delivery evidence"| N8
  N1 -->|"Call · Save a session receipt when applicable"| N9
  N1 -->|"Call · Notify relevant viewers"| N10
  N11 -->|"Call · Check the selected visual results independently of delivery"| N12
  N1 -->|"Call · Recheck the editor, media result and evidence IDs before committing a study"| N13
  N7 -.->|"Branch · A cleared study leaves the assignment active and preserves the delivery field"| N14
  N15 -->|"Call · Check legacy reviews and install same-game parent constraints"| N16
  N1 -->|"Call · Check for an unambiguous discussion parent"| N17
  N1 -->|"Call · Resolve the order inside the upload transaction"| N18
  N18 -->|"Call · Create a parent only when missing"| N19
  N19 -->|"Call · Allocate a project number for an unnamed order"| N20
  N21 -->|"Call · Validate an explicit reassignment"| N22
  N19 -.->|"Write · Store the parent before inserting its review"| N23
  N1 -.->|"Write · Create the review record"| N24
```

<details><summary>Connection evidence</summary>

- **Call** · `work_queue.submit_for_review` → `reviews.publish_review` · Text-only checkout submission · [work_queue.py L667](../../backend/work_queue.py#L667) [reviews.py L231](../../backend/routers/reviews.py#L231)
- **Call** · `department_results.ask_creative_question` → `reviews.publish_review` · Question with saved evidence and a study receipt · [department_results.py L467](../../backend/department_results.py#L467) [reviews.py L231](../../backend/routers/reviews.py#L231)
- **HTTP** · `reviewstudio_mcp._handle_local_create_review` → `reviews.create_review` · Multipart media upload · [reviewstudio_mcp.py L262](../../kit/tools/reviewstudio_mcp.py#L262) [reviews.py L220](../../backend/routers/reviews.py#L220)
- **Call** · `reviews.create_review` → `reviews.publish_review` · Pass metadata and uploaded files · [reviews.py L228](../../backend/routers/reviews.py#L228) [reviews.py L231](../../backend/routers/reviews.py#L231)
- **Call** · `reviews.publish_review` → `reviews.check_submission` · Validate submission access · [reviews.py L414](../../backend/routers/reviews.py#L414) [reviews.py L444](../../backend/routers/reviews.py#L444) [reviews.py L188](../../backend/routers/reviews.py#L188)
- **Call** · `reviews.publish_review` → `workflow.before_publish` · Apply relevant workflow gates · [reviews.py L476](../../backend/routers/reviews.py#L476) [workflow.py L182](../../backend/workflow.py#L182)
- **Call** · `reviews.publish_review` → `claims.on_review_uploaded` · Update linked checkout · [reviews.py L522](../../backend/routers/reviews.py#L522) [claims.py L332](../../backend/claims.py#L332)
- **Call** · `reviews.publish_review` → `workflow.pin` · Bind relevant delivery evidence · [reviews.py L531](../../backend/routers/reviews.py#L531) [workflow.py L207](../../backend/workflow.py#L207)
- **Call** · `reviews.publish_review` → `producer_recovery.record_publication` · Save a session receipt when applicable · [reviews.py L532](../../backend/routers/reviews.py#L532) [producer_recovery.py L108](../../backend/producer_recovery.py#L108)
- **Call** · `reviews.publish_review` → `reviews._notify_new_review` · Notify relevant viewers · [reviews.py L540](../../backend/routers/reviews.py#L540) [reviews.py L152](../../backend/routers/reviews.py#L152)
- **Call** · `workflow.review` → `workflow.creative_question` · Check the selected visual results independently of delivery · [workflow.py L132](../../backend/workflow.py#L132) [workflow.py L137](../../backend/workflow.py#L137)
- **Call** · `reviews.publish_review` → `department_results.cleared_study` · Recheck the editor, media result and evidence IDs before committing a study · [reviews.py L465](../../backend/routers/reviews.py#L465) [department_results.py L396](../../backend/department_results.py#L396)
- **Branch** · `claims.on_review_uploaded` → `Preserve checkout` · A cleared study leaves the assignment active and preserves the delivery field · [claims.py L348](../../backend/claims.py#L348) [claims.py L349](../../backend/claims.py#L349)
- **Call** · `db.init_db` → `review_parents.install` · Check legacy reviews and install same-game parent constraints · [db.py L641](../../backend/db.py#L641) [review_parents.py L77](../../backend/review_parents.py#L77)
- **Call** · `reviews.publish_review` → `review_parents.discussion_parent` · Check for an unambiguous discussion parent · [reviews.py L412](../../backend/routers/reviews.py#L412) [review_parents.py L36](../../backend/review_parents.py#L36)
- **Call** · `reviews.publish_review` → `review_parents.ensure_order` · Resolve the order inside the upload transaction · [reviews.py L442](../../backend/routers/reviews.py#L442) [review_parents.py L50](../../backend/review_parents.py#L50)
- **Call** · `review_parents.ensure_order` → `review_parents.create` · Create a parent only when missing · [review_parents.py L60](../../backend/review_parents.py#L60) [review_parents.py L61](../../backend/review_parents.py#L61) [review_parents.py L16](../../backend/review_parents.py#L16)
- **Call** · `review_parents.create` → `claims.mint_next_wo` · Allocate a project number for an unnamed order · [review_parents.py L20](../../backend/review_parents.py#L20) [claims.py L408](../../backend/claims.py#L408)
- **Call** · `reviews.update_review` → `review_parents.require` · Validate an explicit reassignment · [reviews.py L768](../../backend/routers/reviews.py#L768) [review_parents.py L28](../../backend/review_parents.py#L28)
- **Write** · `review_parents.create` → `production_orders` · Store the parent before inserting its review · [review_parents.py L21](../../backend/review_parents.py#L21)
- **Write** · `reviews.publish_review` → `reviews` · Create the review record · [reviews.py L481](../../backend/routers/reviews.py#L481)

</details>

**1. Gather current results**<br>
For a managed delivery, review selects the latest result per role for this checkout, producer and current assignment or matching native evidence context. Stage-only changes preserve evidence. New writes still require the current assignment revision. It needs an implementing report with changed paths and a commit. Dependencies, unfinished workers, open feedback, missing reservations and unresolved risks can block delivery.<br>
[`workflow.managed`](../../backend/workflow.py#L16) [`workflow.review`](../../backend/workflow.py#L61)

**2. Check the editor**<br>
The editor template names the exact non-editor result IDs. A READY return must reference the set under review. The latest editor record must follow the other results. All participating reports must be complete, pass and agree on the commit. A newer department result invalidates prior clearance. The producer arranges independent review.<br>
[`assignments.build`](../../backend/assignments.py#L133) [`department_results._validate`](../../backend/department_results.py#L110) [`workflow.status`](../../backend/workflow.py#L272)

**3. Upload and check access**<br>
submit_for_review and uploaded reviews share publication logic. Preflight checks the game and quota. The server streams bounded files and inspects media. Under the write lock, it checks department access again. Upload failure cleans the new review folder. A mismatched department cannot be used to dodge scope.<br>
[`work_queue.submit_for_review`](../../backend/work_queue.py#L636) [`reviews.publish_review`](../../backend/routers/reviews.py#L231) [`reviews.check_submission`](../../backend/routers/reviews.py#L188) [`storage.write_upload_limited`](../../backend/storage.py#L56)

**4. Bind the review to its work order**<br>
Every round needs an order in the same game. Under the upload lock, Studio checks the order or creates a parent for older producers. An unnumbered follow-up can reuse an unambiguous parent by discussion. Startup migrates legacy parentless reviews and their referenced reservations together. The parent and review commit together. The database rejects missing parents and detaching edits. A new parent alone does not schedule work, approve delivery or grant a checkout.<br>
[`review_parents.discussion_parent`](../../backend/review_parents.py#L36) [`review_parents.ensure_order`](../../backend/review_parents.py#L50) [`review_parents.create`](../../backend/review_parents.py#L16) [`review_parents.install`](../../backend/review_parents.py#L77) [`review_parents.require`](../../backend/review_parents.py#L28)

**5. Ask a visual question**<br>
A plain question without a commit is direction. A cleared visual study needs a current media result named by its editor. A partial visual-only result can defer unrun implementation checks. The publisher verifies the files, saves the selected IDs and uses a separate thread. The checkout retains its owner, state and delivery reference. The brief marks an open study as waiting and skips its resume hint. Independent orders remain available. Text alone cannot offer a visual question. A study approval cannot integrate a commit.<br>
[`work_queue.producer_needs`](../../backend/work_queue.py#L284) [`workflow.review`](../../backend/workflow.py#L61) [`workflow.creative_question`](../../backend/workflow.py#L137) [`department_results.cleared_study`](../../backend/department_results.py#L396) [`department_results.ask_creative_question`](../../backend/department_results.py#L410) [`claims.on_review_uploaded`](../../backend/claims.py#L332)

**6. Pin the exact delivery**<br>
before_publish rebuilds the managed assignment and checks ready state, title, department, branch and commit. The transaction saves the review and media, binds the checkout, and pins the assignment, results, paths and target scope. A question or preview with no commit skips this commit gate and cannot qualify for integration.<br>
[`workflow.before_publish`](../../backend/workflow.py#L182) [`claims.on_review_uploaded`](../../backend/claims.py#L332) [`workflow.pin`](../../backend/workflow.py#L207)

**7. Notify the audience**<br>
Publication creates eligible notifications and emits review and claim events after committing. The browser can reload the visible round and its media. A delivered notification proves neither review nor approval.<br>
[`reviews._notify_new_review`](../../backend/routers/reviews.py#L152) [`notifications.notify`](../../backend/notifications.py#L103) [`events.broadcast_event`](../../backend/events.py#L56)

> If the package reports needs_editor, inspect reviewed_result_ids and the current commit. A review-editor role is checked in code. Independent staffing and the quality of the presentation still require producer oversight.

**Records**<br>
[`department_results`](../../backend/production.py#L219) [`delivery_reviews`](../../backend/production.py#L207) [`reviews`](../../backend/db.py#L84) [`media_items`](../../backend/db.py#L166) [`native_review_briefs`](../../backend/migrations/002_native_orders.sql#L13) [`notifications`](../../backend/db.py#L302)

**Tests**<br>
[`test_department_results`](../../backend/test_department_results.py#L1) [`test_department_exchange`](../../backend/test_department_exchange.py#L1) [`test_team_delivery`](../../backend/test_team_delivery.py#L1) [`test_native_orders`](../../backend/test_native_orders.py#L1)

<a id="answer"></a>

## 11 · Review decisions and Pow Wows

How does a director’s answer reach the right producer and survive a correction?

```mermaid
flowchart TD
  N0["reviews.submit_feedback"]
  N1["feedback_entries"]
  N2["reviews"]
  N3["claims"]
  N4["tickets_inbox.build_inbox"]
  N5["production.FeedbackPlan"]
  N6["replies.inbox_replies"]
  N7["review_flow.next_action"]
  N8["claims.review_assignment"]
  N9["work_queue.get_producer_brief"]
  N10["producer_session.answers"]
  N11["production.advance"]
  N12["Route without moving"]
  N13["production.advance_work_order"]
  N14["ReviewDetail"]
  N15["tickets_inbox.get_inbox"]
  N16["discuss"]
  N17["wait"]
  N18["checkout_revision"]
  N19["revise"]
  N20["record_approval"]
  N21["reconcile"]
  N22["resolve_hold"]
  N23["merge_queue"]
  N24["Official decision and notes"]
  N25["Advisory response"]
  N0 -.->|"Write · Record the answer"| N1
  N0 -.->|"Write · Update review state when applicable"| N2
  N0 -.->|"Write · Update the checkout on applicable decisions"| N3
  N4 -->|"Call · Build per-game routing"| N5
  N4 -->|"Call · Include eligible replies"| N6
  N5 -->|"Call · Determine the action"| N7
  N5 -->|"Call · Resolve the recipient"| N8
  N9 -.->|"Data · Select one live review from the personal brief, including replies on ordinary holds"| N10
  N11 -.->|"Branch · Require current linked feedback, keep the order fields and advance the version"| N12
  N13 -->|"Call · Apply the requested disposition"| N11
  N11 -.->|"Write · Acknowledge the handled entries in the write"| N1
  N14 -.->|"Human · Send the review decision and any notes"| N0
  N15 -->|"Call · Build the requested inbox under the resolved identity"| N4
  N7 -.->|"Branch · Discussion request or applicable discussion state"| N16
  N7 -.->|"Branch · Dependencies block action"| N17
  N7 -.->|"Branch · Changes requested without a checkout"| N18
  N7 -.->|"Branch · Changes requested on checked-out work"| N19
  N7 -.->|"Branch · Approved review has no commit to merge"| N20
  N7 -.->|"Branch · Approved commit without an active checkout"| N21
  N7 -.->|"Branch · Integration has outstanding reasons"| N22
  N7 -.->|"Branch · Eligible and queued • still needs separate integration"| N23
  N0 -.->|"Branch · A Pow Wow answer overrides the submitted decision. Otherwise an approval can retain comments"| N24
  N0 -.->|"Branch · A commenter without decision permission goes down the advisory path"| N25
```

<details><summary>Connection evidence</summary>

- **Write** · `reviews.submit_feedback` → `feedback_entries` · Record the answer · [reviews.py L841](../../backend/routers/reviews.py#L841) [reviews.py L890](../../backend/routers/reviews.py#L890)
- **Write** · `reviews.submit_feedback` → `reviews` · Update review state when applicable · [reviews.py L911](../../backend/routers/reviews.py#L911)
- **Write** · `reviews.submit_feedback` → `claims` · Update the checkout on applicable decisions · [reviews.py L902](../../backend/routers/reviews.py#L902) [reviews.py L925](../../backend/routers/reviews.py#L925) [reviews.py L927](../../backend/routers/reviews.py#L927)
- **Call** · `tickets_inbox.build_inbox` → `production.FeedbackPlan` · Build per-game routing · [tickets_inbox.py L598](../../backend/routers/tickets_inbox.py#L598) [production.py L663](../../backend/production.py#L663)
- **Call** · `tickets_inbox.build_inbox` → `replies.inbox_replies` · Include eligible replies · [tickets_inbox.py L715](../../backend/routers/tickets_inbox.py#L715) [replies.py L454](../../backend/replies.py#L454)
- **Call** · `production.FeedbackPlan` → `review_flow.next_action` · Determine the action · [production.py L713](../../backend/production.py#L713) [review_flow.py L43](../../backend/review_flow.py#L43)
- **Call** · `production.FeedbackPlan` → `claims.review_assignment` · Resolve the recipient · [production.py L684](../../backend/production.py#L684) [claims.py L249](../../backend/claims.py#L249)
- **Data** · `work_queue.get_producer_brief` → `producer_session.answers` · Select one live review from the personal brief, including replies on ordinary holds · [work_queue.py L420](../../backend/work_queue.py#L420) [producer_session.py L733](../../kit/tools/producer_session.py#L733) [producer_session.py L759](../../kit/tools/producer_session.py#L759) [producer_session.py L610](../../kit/tools/producer_session.py#L610) [producer_session.py L611](../../kit/tools/producer_session.py#L611) [producer_session.py L613](../../kit/tools/producer_session.py#L613) [producer_session.py L617](../../kit/tools/producer_session.py#L617)
- **Branch** · `production.advance` → `Route without moving` · Require current linked feedback, keep the order fields and advance the version · [production.py L1648](../../backend/production.py#L1648) [production.py L1650](../../backend/production.py#L1650) [production.py L1708](../../backend/production.py#L1708) [production.py L1750](../../backend/production.py#L1750)
- **Call** · `production.advance_work_order` → `production.advance` · Apply the requested disposition · [production.py L1781](../../backend/production.py#L1781) [production.py L1613](../../backend/production.py#L1613)
- **Write** · `production.advance` → `feedback_entries` · Acknowledge the handled entries in the write · [production.py L1739](../../backend/production.py#L1739)
- **Human** · `ReviewDetail` → `reviews.submit_feedback` · Send the review decision and any notes · [ReviewDetail.tsx L523](../../frontend/src/components/ReviewDetail.tsx#L523) [api.ts L342](../../frontend/src/api.ts#L342) [reviews.py L812](../../backend/routers/reviews.py#L812)
- **Call** · `tickets_inbox.get_inbox` → `tickets_inbox.build_inbox` · Build the requested inbox under the resolved identity · [tickets_inbox.py L534](../../backend/routers/tickets_inbox.py#L534) [tickets_inbox.py L543](../../backend/routers/tickets_inbox.py#L543)
- **Branch** · `review_flow.next_action` → `discuss` · Discussion request or applicable discussion state · [review_flow.py L44](../../backend/review_flow.py#L44) [review_flow.py L54](../../backend/review_flow.py#L54)
- **Branch** · `review_flow.next_action` → `wait` · Dependencies block action · [review_flow.py L44](../../backend/review_flow.py#L44) [review_flow.py L56](../../backend/review_flow.py#L56)
- **Branch** · `review_flow.next_action` → `checkout_revision` · Changes requested without a checkout · [review_flow.py L44](../../backend/review_flow.py#L44) [review_flow.py L59](../../backend/review_flow.py#L59)
- **Branch** · `review_flow.next_action` → `revise` · Changes requested on checked-out work · [review_flow.py L44](../../backend/review_flow.py#L44) [review_flow.py L60](../../backend/review_flow.py#L60)
- **Branch** · `review_flow.next_action` → `record_approval` · Approved review has no commit to merge · [review_flow.py L44](../../backend/review_flow.py#L44) [review_flow.py L66](../../backend/review_flow.py#L66)
- **Branch** · `review_flow.next_action` → `reconcile` · Approved commit without an active checkout · [review_flow.py L44](../../backend/review_flow.py#L44) [review_flow.py L68](../../backend/review_flow.py#L68)
- **Branch** · `review_flow.next_action` → `resolve_hold` · Integration has outstanding reasons · [review_flow.py L44](../../backend/review_flow.py#L44) [review_flow.py L72](../../backend/review_flow.py#L72)
- **Branch** · `review_flow.next_action` → `merge_queue` · Eligible and queued • still needs separate integration · [review_flow.py L44](../../backend/review_flow.py#L44) [review_flow.py L74](../../backend/review_flow.py#L74)
- **Branch** · `reviews.submit_feedback` → `Official decision and notes` · A Pow Wow answer overrides the submitted decision. Otherwise an approval can retain comments · [reviews.py L880](../../backend/routers/reviews.py#L880) [reviews.py L881](../../backend/routers/reviews.py#L881) [reviews.py L893](../../backend/routers/reviews.py#L893) [reviews.py L898](../../backend/routers/reviews.py#L898)
- **Branch** · `reviews.submit_feedback` → `Advisory response` · A commenter without decision permission goes down the advisory path · [reviews.py L827](../../backend/routers/reviews.py#L827) [reviews.py L839](../../backend/routers/reviews.py#L839)

</details>

**1. Read the live discussion**<br>
ReviewDetail presents media, questions and prior rounds. The server groups round currency by game, normalized WO and discussion. A repeated title on another order cannot give it this answer. Explicit replacements retire a source round. A new order keeps its own decisions.<br>
[`ReviewDetail.ReviewDetail`](../../frontend/src/components/ReviewDetail.tsx#L174) [`reviews.get_review`](../../backend/routers/reviews.py#L585) [`review_flow.current_rounds`](../../backend/review_flow.py#L11) [`production.replace_round`](../../backend/production.py#L1211)

**2. Record the response**<br>
submit_feedback checks review permissions and merge locks. A Pow Wow on any official answer sets both the feedback decision and review status to pow_wow. The database rejects conflicting writes. A different submitted choice is retained for history only. A correction supersedes earlier uncollected official feedback. Advisory comments leave review status unchanged. Forwarding can send their content to an agent.<br>
[`reviews.submit_feedback`](../../backend/routers/reviews.py#L813) [`state_pow_wow_issues`](../../backend/state_rules.sql#L32) [`reviews.forward_feedback_to_agent`](../../backend/routers/reviews.py#L959)

**3. Route by identity**<br>
An active checkout takes precedence, even when held by a human alone. Otherwise routing uses the posting key or the browser poster’s game default. FeedbackPlan checks account eligibility and attaches the next action. Unassigned feedback remains visible for routing. It does not belong to whoever reads it first.<br>
[`claims.review_assignment`](../../backend/claims.py#L249) [`production.FeedbackPlan`](../../backend/production.py#L663) [`review_flow.next_action`](../../backend/review_flow.py#L43)

**4. Choose the next action**<br>
The brief and inbox route a current assigned Pow Wow to discussion. The assignment lists an edit hold. After discussion, the director can clear the selections and submit a new response. A change request reactivates the matching checkout. An approval still requires the integration checks. A Pow Wow never automatically converts to a revision or approval.<br>
[`production.build_snapshot`](../../backend/production.py#L721) [`tickets_inbox.build_inbox`](../../backend/routers/tickets_inbox.py#L543) [`review_flow.next_action`](../../backend/review_flow.py#L43) [`assignments.build`](../../backend/assignments.py#L133)

**5. Apply and acknowledge**<br>
advance validates order version, review linkage, current answer IDs, disposition and routing authority. It writes the disposition, acknowledgement and next action together. Omit to_stage for a live answer on the same WO to preserve the existing stage, blocker and evidence. If even one answer was corrected or belongs elsewhere, the batch rolls back.<br>
[`production.advance`](../../backend/production.py#L1613) [`tickets_inbox.can_ack_review`](../../backend/routers/tickets_inbox.py#L756) [`production.advance_work_order`](../../backend/production.py#L1775)

> For a missing reply, follow review ID → feedback ID → claimed key → disposition. A collected answer without the relevant disposition may still require producer action. A Pow Wow is a request to discuss the creative choice.

**Records**<br>
[`reviews`](../../backend/db.py#L84) [`feedback_entries`](../../backend/db.py#L181) [`review_replacements`](../../backend/production.py#L284) [`decisions`](../../backend/db.py#L211) [`production_dispositions`](../../backend/production.py#L291) [`production_orders`](../../backend/production.py#L74)

**Tests**<br>
[`test_discussion`](../../backend/test_discussion.py#L1) [`test_review_flow`](../../backend/test_review_flow.py#L1) [`test_producer_ownership`](../../backend/test_producer_ownership.py#L1) [`test_keyless_routing`](../../backend/test_keyless_routing.py#L1) [`test_default_agents`](../../backend/test_default_agents.py#L1)

<a id="integration"></a>

## 12 · Approval through verified main

What proves the exact reviewed commit reached the game repository?

```mermaid
flowchart TD
  N0["team.list_merge_queue"]
  N1["production.merge_queue"]
  N2["team.begin_merge"]
  N3["workflow.queue"]
  N4["workflow.integration_checks"]
  N5["merge_locks"]
  N6["team.finish_merge"]
  N7["team._attempt"]
  N8["github_main.verify"]
  N9["team._record_merge"]
  N10["claims"]
  N11["team_git.merge_next"]
  N0 -->|"Call · Read the eligible queue"| N1
  N2 -->|"Call · Check eligibility again before locking"| N1
  N1 -->|"Call · Get integration candidates"| N3
  N3 -->|"Call · Filter through integration checks"| N4
  N2 -.->|"Write · Reserve the next attempt"| N5
  N6 -->|"Call · Verify lock ownership"| N7
  N6 -->|"Call · Check remote ancestry when merged"| N8
  N6 -->|"Call · Record confirmed success"| N9
  N9 -.->|"Write · Complete the verified checkout"| N10
  N11 -->|"Tool · A separate integration command requests the lock"| N2
  N11 -->|"Tool · Report the attempt and its merge outcome"| N6
```

<details><summary>Connection evidence</summary>

- **Call** · `team.list_merge_queue` → `production.merge_queue` · Read the eligible queue · [team.py L142](../../backend/team.py#L142) [production.py L659](../../backend/production.py#L659)
- **Call** · `team.begin_merge` → `production.merge_queue` · Check eligibility again before locking · [team.py L154](../../backend/team.py#L154) [production.py L659](../../backend/production.py#L659)
- **Call** · `production.merge_queue` → `workflow.queue` · Get integration candidates · [production.py L660](../../backend/production.py#L660) [workflow.py L268](../../backend/workflow.py#L268)
- **Call** · `workflow.queue` → `workflow.integration_checks` · Filter through integration checks · [workflow.py L269](../../backend/workflow.py#L269) [workflow.py L215](../../backend/workflow.py#L215)
- **Write** · `team.begin_merge` → `merge_locks` · Reserve the next attempt · [team.py L162](../../backend/team.py#L162)
- **Call** · `team.finish_merge` → `team._attempt` · Verify lock ownership · [team.py L211](../../backend/team.py#L211) [team.py L218](../../backend/team.py#L218) [team.py L170](../../backend/team.py#L170)
- **Call** · `team.finish_merge` → `github_main.verify` · Check remote ancestry when merged · [team.py L214](../../backend/team.py#L214) [github_main.py L84](../../backend/github_main.py#L84)
- **Call** · `team.finish_merge` → `team._record_merge` · Record confirmed success · [team.py L220](../../backend/team.py#L220) [team.py L182](../../backend/team.py#L182)
- **Write** · `team._record_merge` → `claims` · Complete the verified checkout · [team.py L188](../../backend/team.py#L188)
- **Tool** · `team_git.merge_next` → `team.begin_merge` · A separate integration command requests the lock · [team_git.py L261](../../kit/tools/team_git.py#L261) [team.py L145](../../backend/team.py#L145) [team.py L17](../../backend/team.py#L17) [work_queue.py L38](../../backend/work_queue.py#L38) [app.py L325](../../backend/app.py#L325)
- **Tool** · `team_git.merge_next` → `team.finish_merge` · Report the attempt and its merge outcome · [team_git.py L302](../../kit/tools/team_git.py#L302) [team.py L204](../../backend/team.py#L204) [team.py L17](../../backend/team.py#L17) [work_queue.py L38](../../backend/work_queue.py#L38) [app.py L325](../../backend/app.py#L325)

</details>

**1. Calculate eligibility**<br>
integration_checks examines in-review submissions in answer order. It requires a current human approval with a user ID and no answering agent key, a commit, the matching branch and WO, and any required brief, scope, reservation and dependency checks. A review can display Approved while its checkout remains outside the merge queue.<br>
[`workflow.integration_checks`](../../backend/workflow.py#L215) [`workflow.queue`](../../backend/workflow.py#L268) [`team.list_merge_queue`](../../backend/team.py#L136)

**2. Lock the first entry**<br>
begin_merge checks project lead permission, an idle merge lock and a configured repository. It pins the first eligible claim, review, commit, actor and unique attempt identifier. Another merge waits. A signed-in lead can recover an abandoned lock.<br>
[`team.begin_merge`](../../backend/team.py#L146) [`team._attempt`](../../backend/team.py#L170) [`team.unlock`](../../backend/team.py#L229)

**3. Integrate locally**<br>
The kit checks the base worktree, reconciles a configured remote and verifies the approved branch tip and paths before a new merge. It checks for tree conflicts, merges and pushes when a remote is configured. A moved branch tip needs a new round. A commit already in local main takes the retry path.<br>
[`team_git.merge_next`](../../kit/tools/team_git.py#L246) [`team_git.check_paths`](../../kit/tools/team_git.py#L190)

**4. Verify independently**<br>
finish_merge reads the reserved commit and configured repository. Outside the write lock, verify fetches GitHub main into a fresh bare repository and asks Git whether the approved commit is its ancestor. Missing ancestry returns 409. A connection failure returns 503. Neither completes the checkout.<br>
[`team.finish_merge`](../../backend/team.py#L205) [`github_main.configured`](../../backend/github_main.py#L77) [`github_main.verify`](../../backend/github_main.py#L84)

**5. Recheck and close**<br>
The final transaction rechecks attempt, actor, queue entry, commit and repository settings. It records the approved commit separately from verified_main, completes the claim and marks the managed order done. The roadmap still needs its own owner decision. Git ancestry alone cannot prove the tests passed.<br>
[`team._record_merge`](../../backend/team.py#L182) [`production.record_event`](../../backend/production.py#L496) [`roadmap._decision`](../../backend/roadmap.py#L314)

> If an approval appears stuck, inspect integration_holds, then the lock and queue position. A merge commit can differ from the approved SHA because the server checks ancestry, not equality with the tip.

**Records**<br>
[`merge_locks`](../../backend/db.py#L616) [`claims`](../../backend/db.py#L401) [`game_github`](../../backend/db.py#L586) [`delivery_reviews`](../../backend/production.py#L207) [`production_orders`](../../backend/production.py#L74) [`production_events`](../../backend/production.py#L110)

**Tests**<br>
[`test_team_delivery`](../../backend/test_team_delivery.py#L1) [`test_multi_machine`](../../backend/test_multi_machine.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1)

<a id="listener"></a>

## 13 · Automatic delivery and local work

When can a listener actually launch a process on a machine?

```mermaid
flowchart TD
  N0["dispatch.poll"]
  N1["session_limits.delivery_mode"]
  N2["session_limits.supervised"]
  N3["session_limits.interactive"]
  N4["review_listener.tick"]
  N5["dispatch.discover"]
  N6["dispatch.executable"]
  N7["dispatch.execution_window"]
  N8["review_listener.execute"]
  N9["review_listener.run_agent"]
  N10["dispatch.receipt"]
  N11["producer_watch.watch"]
  N12["producer_watch.changes"]
  N13["producer_watch.main"]
  N14["work_queue.wait_for_producer_change"]
  N0 -->|"Call · Apply the producer’s actual delivery mode"| N1
  N1 -->|"Call · A paired supervisor keeps automatic delivery in notification mode"| N2
  N1 -->|"Call · An explicit direct request override reduces Automatic delivery to notifications"| N3
  N4 -->|"HTTP · Poll the configured game and key"| N0
  N0 -->|"Call · Find relevant review replies"| N5
  N0 -->|"Call · Check execution eligibility"| N6
  N0 -->|"Call · Check execution capacity"| N7
  N4 -->|"Call · Run only on an execution path"| N8
  N8 -->|"Call · Invoke the selected harness under supervision"| N9
  N4 -->|"HTTP · Return delivery receipts"| N10
  N11 -->|"Call · Separate watcher • compare brief and inbox signals"| N12
  N13 -.->|"Branch · Resume path only • recheck work and guard the lease"| N9
  N11 -.->|"Wait · Watch the revision and refresh on change or timed conditions"| N14
```

<details><summary>Connection evidence</summary>

- **Call** · `dispatch.poll` → `session_limits.delivery_mode` · Apply the producer’s actual delivery mode · [dispatch.py L375](../../backend/dispatch.py#L375) [session_limits.py L41](../../backend/session_limits.py#L41)
- **Call** · `session_limits.delivery_mode` → `session_limits.supervised` · A paired supervisor keeps automatic delivery in notification mode · [session_limits.py L43](../../backend/session_limits.py#L43) [session_limits.py L35](../../backend/session_limits.py#L35)
- **Call** · `session_limits.delivery_mode` → `session_limits.interactive` · An explicit direct request override reduces Automatic delivery to notifications · [session_limits.py L43](../../backend/session_limits.py#L43) [session_limits.py L23](../../backend/session_limits.py#L23)
- **HTTP** · `review_listener.tick` → `dispatch.poll` · Poll the configured game and key · [review_listener.py L366](../../kit/tools/review_listener.py#L366) [review_listener.py L382](../../kit/tools/review_listener.py#L382) [dispatch.py L360](../../backend/dispatch.py#L360)
- **Call** · `dispatch.poll` → `dispatch.discover` · Find relevant review replies · [dispatch.py L377](../../backend/dispatch.py#L377) [dispatch.py L142](../../backend/dispatch.py#L142)
- **Call** · `dispatch.poll` → `dispatch.executable` · Check execution eligibility · [dispatch.py L395](../../backend/dispatch.py#L395) [dispatch.py L304](../../backend/dispatch.py#L304)
- **Call** · `dispatch.poll` → `dispatch.execution_window` · Check execution capacity · [dispatch.py L401](../../backend/dispatch.py#L401) [dispatch.py L321](../../backend/dispatch.py#L321)
- **Call** · `review_listener.tick` → `review_listener.execute` · Run only on an execution path · [review_listener.py L422](../../kit/tools/review_listener.py#L422) [review_listener.py L180](../../kit/tools/review_listener.py#L180)
- **Call** · `review_listener.execute` → `review_listener.run_agent` · Invoke the selected harness under supervision · [review_listener.py L246](../../kit/tools/review_listener.py#L246) [review_listener.py L269](../../kit/tools/review_listener.py#L269) [review_listener.py L119](../../kit/tools/review_listener.py#L119)
- **HTTP** · `review_listener.tick` → `dispatch.receipt` · Return delivery receipts · [review_listener.py L412](../../kit/tools/review_listener.py#L412) [dispatch.py L425](../../backend/dispatch.py#L425)
- **Call** · `producer_watch.watch` → `producer_watch.changes` · Separate watcher • compare brief and inbox signals · [producer_watch.py L99](../../kit/tools/producer_watch.py#L99) [producer_watch.py L27](../../kit/tools/producer_watch.py#L27)
- **Branch** · `producer_watch.main` → `review_listener.run_agent` · Resume path only • recheck work and guard the lease · [producer_watch.py L174](../../kit/tools/producer_watch.py#L174) [producer_watch.py L223](../../kit/tools/producer_watch.py#L223) [producer_watch.py L229](../../kit/tools/producer_watch.py#L229)
- **Wait** · `producer_watch.watch` → `work_queue.wait_for_producer_change` · Watch the revision and refresh on change or timed conditions · [producer_watch.py L105](../../kit/tools/producer_watch.py#L105) [producer_watch.py L106](../../kit/tools/producer_watch.py#L106) [work_queue.py L689](../../backend/work_queue.py#L689)

</details>

**1. Discover work**<br>
The listener polls for one game and key. Manual mode bypasses ordinary discovery. Other modes associate current feedback with the held claim. Nested direction replies notify the order holder without starting a writer. The server coalesces the event and cancels outdated queued deliveries. An outstanding stop or another active delivery can prevent a second start.<br>
[`dispatch.poll`](../../backend/dispatch.py#L361) [`dispatch.discover`](../../backend/dispatch.py#L142) [`dispatch.discover_questions`](../../backend/dispatch.py#L119) [`review_listener.tick`](../../kit/tools/review_listener.py#L363)

**2. Decide execution**<br>
executable checks automatic mode, current round, key, holder access, latest feedback, active checkout and eligible review status. A delivery token identifies the receipt. Notifications can travel without an edit. An in-review approval is not an automatic editing instruction.<br>
[`dispatch.executable`](../../backend/dispatch.py#L304) [`dispatch.receipt`](../../backend/dispatch.py#L426)

**3. Supervise a child**<br>
The local listener renews a working receipt, prepares a clean worktree and checks ancestry. It gives the local agent the reserved paths and review context. It monitors the child as it runs. The server can stop renewing authority. The local supervisor handles process termination.<br>
[`review_listener.execute`](../../kit/tools/review_listener.py#L180) [`review_listener.run_agent`](../../kit/tools/review_listener.py#L119) [`team_git.prepare`](../../kit/tools/team_git.py#L81)

**4. Inspect the changes**<br>
The listener checks that branch and previous HEAD stayed intact, stages reserved paths, runs diff checks and rejects unreserved files. It commits and attempts submission through the normal review service. The listener cannot waive a managed delivery gate. A failed submission can leave a local commit to inspect.<br>
[`review_listener.execute`](../../kit/tools/review_listener.py#L180) [`team_git.submit`](../../kit/tools/team_git.py#L208) [`workflow.before_publish`](../../backend/workflow.py#L182)

**5. Receipt or recovery**<br>
The server validates the delivery token and state. A submitted receipt needs a new review. Failed deliveries keep a scrubbed summary for inspection. A listener that never confirms its stop can require manual inspection and retry. An idle listener may receive an opted-in kit update instead of a job.<br>
[`dispatch.receipt`](../../backend/dispatch.py#L426) [`dispatch.offer_kit_update`](../../backend/dispatch.py#L209) [`update_kit.update_kit`](../../kit/tools/update_kit.py#L132)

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
  N0["reviews.create_redline"]
  N1["redlines"]
  N2["tickets_inbox.create_ticket"]
  N3["tickets"]
  N4["tickets_inbox.assign_ticket"]
  N5["claims.insert_claim"]
  N6["replies.create_reply"]
  N7["replies"]
  N8["replies._notify_reply"]
  N9["community.create_post"]
  N10["community_posts"]
  N0 -.->|"Write · Store the media annotation"| N1
  N2 -.->|"Write · Record the idea or ticket"| N3
  N4 -->|"Call · Create the assigned reservation"| N5
  N6 -.->|"Write · Write the thread response"| N7
  N6 -->|"Call · Notify eligible recipients"| N8
  N9 -.->|"Write · Write a separate community post"| N10
```

<details><summary>Connection evidence</summary>

- **Write** · `reviews.create_redline` → `redlines` · Store the media annotation · [reviews.py L1044](../../backend/routers/reviews.py#L1044)
- **Write** · `tickets_inbox.create_ticket` → `tickets` · Record the idea or ticket · [tickets_inbox.py L264](../../backend/routers/tickets_inbox.py#L264)
- **Call** · `tickets_inbox.assign_ticket` → `claims.insert_claim` · Create the assigned reservation · [tickets_inbox.py L373](../../backend/routers/tickets_inbox.py#L373) [claims.py L642](../../backend/claims.py#L642)
- **Write** · `replies.create_reply` → `replies` · Write the thread response · [replies.py L282](../../backend/replies.py#L282)
- **Call** · `replies.create_reply` → `replies._notify_reply` · Notify eligible recipients · [replies.py L301](../../backend/replies.py#L301) [replies.py L320](../../backend/replies.py#L320)
- **Write** · `community.create_post` → `community_posts` · Write a separate community post · [community.py L768](../../backend/community.py#L768)

</details>

**1. Capture a redline**<br>
The browser collects marks and optional media positions. The server checks review access and quota, stores redline data and can composite an annotated image. Media access is checked again when files are served. An annotation can be advisory. It does not itself change the approval state.<br>
[`RedlineStudio.RedlineStudio`](../../frontend/src/components/RedlineStudio.tsx#L202) [`reviews.create_redline`](../../backend/routers/reviews.py#L1006) [`media_utils.composite_redline`](../../backend/media_utils.py#L178) [`reviews._check_review_access_for_id`](../../backend/routers/reviews.py#L1317)

**2. File and assign a ticket**<br>
Tickets keep their author, area, optional review link and attachment. A human with assignment rights selects a recipient. Assignment follows the ticket and linked review to their departments and creates a checkout. An agent can file a ticket but cannot assign itself a ticket.<br>
[`tickets_inbox.create_ticket`](../../backend/routers/tickets_inbox.py#L172) [`tickets_inbox.assign_ticket`](../../backend/routers/tickets_inbox.py#L364) [`claims.can_assign_ticket`](../../backend/claims.py#L631)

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
  N0["department_exchange.change"]
  N1["department_exchange._open"]
  N2["department_exchange._update"]
  N3["department_exchange._result"]
  N4["department_requests"]
  N5["workflow.review"]
  N6["department_exchange.holds"]
  N7["workflow.integration_checks"]
  N8["producer_session.check_departments"]
  N9["department_exchange.read"]
  N10["Remove department hold"]
  N0 -->|"Call · New request branch"| N1
  N0 -->|"Call · Existing request action"| N2
  N2 -->|"Call · Attach an eligible result"| N3
  N1 -.->|"Write · Register the request"| N4
  N5 -->|"Call · Check the review gate"| N6
  N7 -->|"Call · Check the integration gate independently"| N6
  N8 -->|"MCP · Re-read tracked requirements, including closed requests"| N9
  N8 -.->|"Branch · Only when all recorded IDs are resolved and no required requests remain open or escalated"| N10
```

<details><summary>Connection evidence</summary>

- **Call** · `department_exchange.change` → `department_exchange._open` · New request branch · [department_exchange.py L340](../../backend/department_exchange.py#L340) [department_exchange.py L236](../../backend/department_exchange.py#L236)
- **Call** · `department_exchange.change` → `department_exchange._update` · Existing request action · [department_exchange.py L341](../../backend/department_exchange.py#L341) [department_exchange.py L290](../../backend/department_exchange.py#L290)
- **Call** · `department_exchange._update` → `department_exchange._result` · Attach an eligible result · [department_exchange.py L315](../../backend/department_exchange.py#L315) [department_exchange.py L263](../../backend/department_exchange.py#L263)
- **Write** · `department_exchange._open` → `department_requests` · Register the request · [department_exchange.py L255](../../backend/department_exchange.py#L255)
- **Call** · `workflow.review` → `department_exchange.holds` · Check the review gate · [workflow.py L110](../../backend/workflow.py#L110) [department_exchange.py L176](../../backend/department_exchange.py#L176)
- **Call** · `workflow.integration_checks` → `department_exchange.holds` · Check the integration gate independently · [workflow.py L248](../../backend/workflow.py#L248) [department_exchange.py L176](../../backend/department_exchange.py#L176)
- **MCP** · `producer_session.check_departments` → `department_exchange.read` · Re-read tracked requirements, including closed requests · [producer_session.py L590](../../kit/tools/producer_session.py#L590) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L326](../../backend/app.py#L326) [department_exchange.py L404](../../backend/department_exchange.py#L404) [department_exchange.py L190](../../backend/department_exchange.py#L190)
- **Branch** · `producer_session.check_departments` → `Remove department hold` · Only when all recorded IDs are resolved and no required requests remain open or escalated · [producer_session.py L588](../../kit/tools/producer_session.py#L588) [producer_session.py L592](../../kit/tools/producer_session.py#L592) [producer_session.py L594](../../kit/tools/producer_session.py#L594)

</details>

**1. Open a request**<br>
From Production, choose a work order and a receiving department. Agents use update_department_request. A consultation asks for advice, collaboration coordinates related work and a review checks a commit. A direct Pow Wow goes to the owner. The sender needs source department access. Only the holder or a project lead can add a delivery hold.<br>
[`department_exchange._open`](../../backend/department_exchange.py#L236) [`DepartmentRequests.DepartmentRequests`](../../frontend/src/components/DepartmentRequests.tsx#L52)

**2. Route and discuss**<br>
The queue, notifications, producer brief and assignment surface open requests. A participant can link another work order and record replies. Every update appends the actor, message and version. Only participants and project leads can read the thread. Linking work grants no file or review access.<br>
[`department_exchange.queue`](../../backend/department_exchange.py#L130) [`department_exchange.read`](../../backend/department_exchange.py#L190) [`department_exchange.change`](../../backend/department_exchange.py#L326) [`work_queue.get_producer_brief`](../../backend/work_queue.py#L337)

**3. Reserve a specialist**<br>
The holder can ask a named specialist to inspect the current assignment. A visiting role starts a tracked read-only run. The editor receives evidence from mandatory reviews with the other department results. The normal session scope, heartbeat and worker limit still apply. Reserve edits separately.<br>
[`department_exchange.invited`](../../backend/department_exchange.py#L144) [`department_exchange.bind_worker`](../../backend/department_exchange.py#L151) [`production._worker_update`](../../backend/production.py#L1822) [`session_limits.check_worker`](../../backend/session_limits.py#L123) [`department_results._save`](../../backend/department_results.py#L204)

**4. Resolve or escalate**<br>
A receiving contributor can answer. A producer relaying its own request supplies a completed specialist result. A Pow Wow waits for the signed-in game owner to decide or return the question. Stale replies conflict. A specialist sign-off is tied to one Git commit. It never approves an official game review.<br>
[`department_exchange._update`](../../backend/department_exchange.py#L290) [`department_exchange._result`](../../backend/department_exchange.py#L263) [`production._require_director`](../../backend/production.py#L477)

**5. Check delivery twice**<br>
Publication and integration check required requests. Reopen a resolved review to sign off a different commit. The owner may cancel a requirement with a recorded explanation. A merge lock freezes new holds. Optional questions leave delivery open.<br>
[`department_exchange.holds`](../../backend/department_exchange.py#L176) [`workflow.review`](../../backend/workflow.py#L61) [`workflow.integration_checks`](../../backend/workflow.py#L215)

> Look up the request ID and version, then verify the recorded commit and specialist result against the current checkout.

**Records**<br>
[`department_requests`](../../backend/department_exchange.py#L23) [`department_messages`](../../backend/department_exchange.py#L39) [`department_worker_links`](../../backend/department_exchange.py#L33) [`production_worker_runs`](../../backend/production.py#L237) [`department_results`](../../backend/production.py#L219) [`production_events`](../../backend/production.py#L110)

**Tests**<br>
[`test_department_exchange`](../../backend/test_department_exchange.py#L1) [`test_session_limits`](../../backend/test_session_limits.py#L1) [`test_department_results`](../../backend/test_department_results.py#L1) [`test_producer_workflow`](../../backend/test_producer_workflow.py#L1)

<a id="readmodel"></a>

## 16 · How the board stays current

Who should act next when Git headers, a checkout and a recent reply disagree?

```mermaid
flowchart TD
  N0["production.build_snapshot"]
  N1["production._build_snapshot"]
  N2["planning.game_summary"]
  N3["PlanningWorkspace"]
  N4["planning.get_plan"]
  N5["events.push_notification_ping"]
  N6["App"]
  N7["NotificationBell"]
  N8["notifications.list_notifications"]
  N9["production_session_requests"]
  N10["ProductionView"]
  N0 -->|"Call · Build the production projection"| N1
  N2 -->|"Call · Read the production snapshot"| N0
  N3 -->|"HTTP · Fetch a plan including production, on dependencies and each 30 seconds"| N4
  N5 -.->|"Event · Deliver only a notification signal to eligible user streams"| N6
  N7 -->|"HTTP · Refresh the signed-in user’s notifications"| N8
  N9 -.->|"Read · Read pending requests owned by the signed-in game owner"| N8
  N7 -.->|"Data · Update the persistent owner banner"| N6
  N6 -.->|"Human · Review opens the session view. The decision still needs a separate click"| N10
  N4 -->|"Call · Build a snapshot in the same read transaction"| N0
```

<details><summary>Connection evidence</summary>

- **Call** · `production.build_snapshot` → `production._build_snapshot` · Build the production projection · [production.py L725](../../backend/production.py#L725) [production.py L728](../../backend/production.py#L728) [production.py L731](../../backend/production.py#L731)
- **Call** · `planning.game_summary` → `production.build_snapshot` · Read the production snapshot · [planning.py L107](../../backend/planning.py#L107) [production.py L721](../../backend/production.py#L721)
- **HTTP** · `PlanningWorkspace` → `planning.get_plan` · Fetch a plan including production, on dependencies and each 30 seconds · [PlanningWorkspace.tsx L45](../../frontend/src/components/PlanningWorkspace.tsx#L45) [PlanningWorkspace.tsx L57](../../frontend/src/components/PlanningWorkspace.tsx#L57) [planning.py L16](../../backend/planning.py#L16) [planning.py L84](../../backend/planning.py#L84) [planning.py L94](../../backend/planning.py#L94)
- **Event** · `events.push_notification_ping` → `App` · Deliver only a notification signal to eligible user streams · [events.py L113](../../backend/events.py#L113) [events.py L115](../../backend/events.py#L115) [events.py L185](../../backend/events.py#L185) [App.tsx L799](../../frontend/src/App.tsx#L799) [App.tsx L818](../../frontend/src/App.tsx#L818)
- **HTTP** · `NotificationBell` → `notifications.list_notifications` · Refresh the signed-in user’s notifications · [App.tsx L1477](../../frontend/src/App.tsx#L1477) [NotificationBell.tsx L36](../../frontend/src/components/NotificationBell.tsx#L36) [api.ts L350](../../frontend/src/api.ts#L350) [notifications.py L183](../../backend/notifications.py#L183)
- **Read** · `production_session_requests` → `notifications.list_notifications` · Read pending requests owned by the signed-in game owner · [notifications.py L202](../../backend/notifications.py#L202)
- **Data** · `NotificationBell` → `App` · Update the persistent owner banner · [NotificationBell.tsx L41](../../frontend/src/components/NotificationBell.tsx#L41) [App.tsx L1478](../../frontend/src/App.tsx#L1478) [App.tsx L1172](../../frontend/src/App.tsx#L1172)
- **Human** · `App` → `ProductionView` · Review opens the session view. The decision still needs a separate click · [App.tsx L1178](../../frontend/src/App.tsx#L1178) [PlanningWorkspace.tsx L131](../../frontend/src/components/PlanningWorkspace.tsx#L131) [ProductionView.tsx L601](../../frontend/src/components/ProductionView.tsx#L601) [ProductionView.tsx L612](../../frontend/src/components/ProductionView.tsx#L612)
- **Call** · `planning.get_plan` → `production.build_snapshot` · Build a snapshot in the same read transaction · [planning.py L90](../../backend/planning.py#L90) [production.py L721](../../backend/production.py#L721)

</details>

**1. Determine authority**<br>
Imported orders can be Git-managed or ReviewStudio-managed. Native orders use server records. The importer compares source age, live edits and review currency. Conflicts preserve discrepancies for resolution. A stale board cannot certify a newer review or a completed integration.<br>
[`production.status_owner`](../../backend/production.py#L401) [`production.import_orders`](../../backend/production.py#L1335) [`production.set_status_owner`](../../backend/production.py#L1506)

**2. Assemble live state**<br>
build_snapshot combines order data, round currency, current answers, dispositions, worker runs, checkouts and verified integrations. It derives the visible stage, next actor and director queue without assigning work. A stale heartbeat signals uncertainty. A worker is not confirmed stopped by silence.<br>
[`production.build_snapshot`](../../backend/production.py#L721) [`production.FeedbackPlan`](../../backend/production.py#L663) [`production._handoff`](../../backend/production.py#L1143)

**3. Present several views**<br>
The production view explains stages. The team dashboard shows individual checkouts and merge eligibility. The roadmap links the same WO to its criteria and target progress. These views answer different questions. Compare IDs rather than matching display labels across views.<br>
[`ProductionView.ProductionView`](../../frontend/src/components/ProductionView.tsx#L173) [`team.dashboard`](../../backend/team.py#L32) [`planning.game_summary`](../../backend/planning.py#L101)

**4. Refresh after changes**<br>
Notifications use recipients and preferences. A live event can wake the browser. A production event cursor supports replay after a disconnect. Catch-up computes recent changes against the viewer’s last visit. A browser wake-up carries no authority. Refresh the underlying records before acting.<br>
[`notifications.notify`](../../backend/notifications.py#L103) [`events.sse_events`](../../backend/events.py#L145) [`production.list_events`](../../backend/production.py#L1241) [`catchup.build_catchup`](../../backend/catchup.py#L55)

> For migrated games the historical archive and departmental backlog preserve context. Dispatch eligibility comes from live orders, confirmed roadmap links and prerequisites.

**Records**<br>
[`production_settings`](../../backend/production.py#L103) [`production_conflicts`](../../backend/production.py#L310) [`production_events`](../../backend/production.py#L110) [`notifications`](../../backend/db.py#L302) [`notification_prefs`](../../backend/db.py#L317) [`project_visits`](../../backend/db.py#L598) [`studio_archive`](../../backend/production.py#L325) [`backlog_revisions`](../../backend/production.py#L332)

**Tests**<br>
[`test_status_owner`](../../backend/test_status_owner.py#L1) [`test_production`](../../backend/test_production.py#L1) [`test_notifications`](../../backend/test_notifications.py#L1) [`test_catchup`](../../backend/test_catchup.py#L1) [`test_rehearse_orders`](../../backend/test_rehearse_orders.py#L1)

<a id="storage"></a>

## 17 · Storage and recovery

Which records live in SQLite, which bytes live on disk, and what does a backup preserve?

```mermaid
flowchart TD
  N0["db.init_db"]
  N1["production.init_schema"]
  N2["producer_pool.install"]
  N3["backup.run_backup"]
  N4["backup._copy_media"]
  N5["backup._prune"]
  N6["storage.enforce_project_quota"]
  N7["db.project_storage_bytes"]
  N8["app._lifespan"]
  N9["producer_pool.maintenance"]
  N10["producer_pool.sweep_all"]
  N11["producer_pool.sweep"]
  N12["producer_pool.inspect_pool"]
  N13["claims"]
  N14["Unused reservation timeout"]
  N0 -->|"Call · Create production objects"| N1
  N0 -->|"Call · Install pool and wake triggers"| N2
  N3 -->|"Call · Copy media"| N4
  N3 -->|"Call · Apply retention"| N5
  N6 -->|"Call · Read project usage"| N7
  N8 -.->|"Task · Start the server-side reservation sweep task"| N9
  N10 -->|"Call · Sweep each enabled project"| N11
  N11 -->|"Call · Evaluate reservation age and protective conditions"| N12
  N11 -.->|"Write · Expire only active managed reservations classified return_due"| N13
  N9 -.->|"Task · Run the sweep off the event loop and sleep 15 seconds between attempts"| N10
  N12 -.->|"Branch · Return due applies only to eligible unstarted work after the idle deadline. Disconnection alone is insufficient"| N14
```

<details><summary>Connection evidence</summary>

- **Call** · `db.init_db` → `production.init_schema` · Create production objects · [db.py L623](../../backend/db.py#L623) [production.py L354](../../backend/production.py#L354)
- **Call** · `db.init_db` → `producer_pool.install` · Install pool and wake triggers · [db.py L635](../../backend/db.py#L635) [producer_pool.py L13](../../backend/producer_pool.py#L13)
- **Call** · `backup.run_backup` → `backup._copy_media` · Copy media · [backup.py L194](../../backend/backup.py#L194) [backup.py L62](../../backend/backup.py#L62)
- **Call** · `backup.run_backup` → `backup._prune` · Apply retention · [backup.py L198](../../backend/backup.py#L198) [backup.py L101](../../backend/backup.py#L101)
- **Call** · `storage.enforce_project_quota` → `db.project_storage_bytes` · Read project usage · [storage.py L32](../../backend/storage.py#L32) [db.py L676](../../backend/db.py#L676)
- **Task** · `app._lifespan` → `producer_pool.maintenance` · Start the server-side reservation sweep task · [app.py L67](../../backend/app.py#L67) [producer_pool.py L221](../../backend/producer_pool.py#L221)
- **Call** · `producer_pool.sweep_all` → `producer_pool.sweep` · Sweep each enabled project · [producer_pool.py L215](../../backend/producer_pool.py#L215) [producer_pool.py L189](../../backend/producer_pool.py#L189)
- **Call** · `producer_pool.sweep` → `producer_pool.inspect_pool` · Evaluate reservation age and protective conditions · [producer_pool.py L198](../../backend/producer_pool.py#L198) [producer_pool.py L110](../../backend/producer_pool.py#L110)
- **Write** · `producer_pool.sweep` → `claims` · Expire only active managed reservations classified return_due · [producer_pool.py L201](../../backend/producer_pool.py#L201)
- **Task** · `producer_pool.maintenance` → `producer_pool.sweep_all` · Run the sweep off the event loop and sleep 15 seconds between attempts · [producer_pool.py L221](../../backend/producer_pool.py#L221) [producer_pool.py L224](../../backend/producer_pool.py#L224)
- **Branch** · `producer_pool.inspect_pool` → `Unused reservation timeout` · Return due applies only to eligible unstarted work after the idle deadline. Disconnection alone is insufficient · [producer_pool.py L161](../../backend/producer_pool.py#L161) [producer_pool.py L166](../../backend/producer_pool.py#L166) [producer_pool.py L169](../../backend/producer_pool.py#L169) [producer_pool.py L170](../../backend/producer_pool.py#L170)

</details>

**1. Initialize storage**<br>
init_db loads the core schema and upgrade steps, initializes production tables and applies roadmap migrations. get_conn enables foreign keys and can begin an immediate transaction for coordinated writes. A failed write rolls back SQLite changes. External files still need explicit cleanup.<br>
[`db.init_db`](../../backend/db.py#L517) [`db.get_conn`](../../backend/db.py#L688) [`production.init_schema`](../../backend/production.py#L354) [`roadmap.init_schema`](../../backend/roadmap.py#L22)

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
[`projects`](../../backend/db.py#L71) [`reviews`](../../backend/db.py#L84) [`media_items`](../../backend/db.py#L166) [`redlines`](../../backend/db.py#L193) [`tickets`](../../backend/db.py#L234) [`game_github`](../../backend/db.py#L586) [`logs`](../../backend/diagnostics.py#L32)

**Tests**<br>
[`test_security_backup`](../../backend/test_security_backup.py#L1) [`test_speed`](../../backend/test_speed.py#L1) [`test_starter_kit`](../../backend/test_starter_kit.py#L1)

<a id="diagnostics"></a>

## 18 · Tracing a failure

How do you connect a UI alert or failed MCP command to a particular operation?

```mermaid
flowchart TD
  N0["diagnostics.TraceRequests"]
  N1["diagnostics.record_request"]
  N2["diagnostics.project_for"]
  N3["diagnostics.write"]
  N4["handoff_log.transitions"]
  N5["work_queue._scan_issues"]
  N6["workflow.order_scan"]
  N7["logs"]
  N0 -.->|"Task · Pass request result to a thread after handling"| N1
  N1 -->|"Call · Attribute the project"| N2
  N1 -->|"Call · Write the diagnostic event"| N3
  N3 -->|"Call · Compare observed handoffs when a scan is present"| N4
  N5 -->|"Call · Add order findings for eligible callers"| N6
  N3 -.->|"Write · Persist the request log entry"| N7
```

<details><summary>Connection evidence</summary>

- **Task** · `diagnostics.TraceRequests` → `diagnostics.record_request` · Pass request result to a thread after handling · [diagnostics.py L230](../../backend/diagnostics.py#L230)
- **Call** · `diagnostics.record_request` → `diagnostics.project_for` · Attribute the project · [diagnostics.py L176](../../backend/diagnostics.py#L176) [diagnostics.py L138](../../backend/diagnostics.py#L138)
- **Call** · `diagnostics.record_request` → `diagnostics.write` · Write the diagnostic event · [diagnostics.py L181](../../backend/diagnostics.py#L181) [diagnostics.py L68](../../backend/diagnostics.py#L68)
- **Call** · `diagnostics.write` → `handoff_log.transitions` · Compare observed handoffs when a scan is present · [diagnostics.py L94](../../backend/diagnostics.py#L94) [handoff_log.py L52](../../backend/handoff_log.py#L52)
- **Call** · `work_queue._scan_issues` → `workflow.order_scan` · Add order findings for eligible callers · [work_queue.py L280](../../backend/work_queue.py#L280) [workflow.py L365](../../backend/workflow.py#L365)
- **Write** · `diagnostics.write` → `logs` · Persist the request log entry · [diagnostics.py L76](../../backend/diagnostics.py#L76) [diagnostics.py L85](../../backend/diagnostics.py#L85) [diagnostics.py L92](../../backend/diagnostics.py#L92)

</details>

**1. Identify the request**<br>
TraceRequests creates an ID and adds X-Request-ID to the response. The trace tracks elapsed time. Where available, the server resolves the project and numeric actor, key and checkout IDs. A transport status of 200 can still carry an MCP tool failure.<br>
[`diagnostics.TraceRequests`](../../backend/diagnostics.py#L192) [`diagnostics.project_for`](../../backend/diagnostics.py#L138) [`mcp_http.mcp_endpoint`](../../backend/mcp_http.py#L217)

**2. Classify the failure**<br>
HTTP errors, tool failures and uncaught exceptions receive codes. Browser reports send a fixed category and location. The server records exception class and stack locations without copying exception values or request bodies. Inspect the stored operation and code. A missing project means the event may be server-wide.<br>
[`diagnostics.record_request`](../../backend/diagnostics.py#L166) [`diagnostics.location`](../../backend/diagnostics.py#L61) [`main.report`](../../frontend/src/main.tsx#L10) [`diagnostics.browser_error`](../../backend/diagnostics.py#L243)

**3. Compare handoff flags**<br>
Producer setup and briefing pass the authenticated account, registered harness and visible flags to diagnostics. The writer compares the last observation per game, work order and flag kind. Worker run IDs separate parallel assignments. A different observer alone leaves the flag unchanged. A partial scan cannot clear hidden work. A late response cannot undo a newer observation.<br>
[`work_queue._scan_issues`](../../backend/work_queue.py#L276) [`producer_startup.reconcile`](../../backend/producer_startup.py#L124) [`handoff_log.facts`](../../backend/handoff_log.py#L36) [`handoff_log.transitions`](../../backend/handoff_log.py#L52)

**4. Keep a bounded log**<br>
Diagnostics use a separate local SQLite store. The writer coalesces open checkout errors per game and checkout. Writes prune history to 14 days and 50,000 rows. A diagnostics write failure is handled independently of the business transaction. Logs are operational evidence. They never close a checkout or approve a delivery.<br>
[`diagnostics.connect`](../../backend/diagnostics.py#L49) [`diagnostics.write`](../../backend/diagnostics.py#L68)

**5. Find the event**<br>
In Admin & Sharing → Logs, filter by game, severity or source. Search for the request ID, error code, WO, username, harness, key or #checkout. Handoff flags show the observer and holder separately. Inspect the operation, build version and location. Compare the corresponding Production record. The log reader requires a signed-in site administrator. A game API key is insufficient.<br>
[`Diagnostics.Diagnostics`](../../frontend/src/components/Diagnostics.tsx#L116) [`Diagnostics.FlagEvent`](../../frontend/src/components/Diagnostics.tsx#L40) [`diagnostics.logs`](../../backend/diagnostics.py#L297) [`auth.require_site_admin`](../../backend/auth.py#L431)

> Example investigation. A card shows CHECKOUT_NO_REVIEW. Search Logs by #checkout, then use its request ID to see the triggering scan. Verify the submitted review link and actual claim state before deciding how to recover.

**Records**<br>
[`logs`](../../backend/diagnostics.py#L32) [`log_context`](../../backend/handoff_log.py#L10) [`handoff_observations`](../../backend/handoff_log.py#L14) [`production_events`](../../backend/production.py#L110) [`production_conflicts`](../../backend/production.py#L310)

**Tests**<br>
[`test_diagnostics`](../../backend/test_diagnostics.py#L1) [`test_producer_startup`](../../backend/test_producer_startup.py#L1) [`test_handoff_log`](../../backend/test_handoff_log.py#L1)

<a id="example"></a>

## 19 · A two-producer replay

How can the director queue and one producer’s inbox both be empty while an approved WO still needs attention?

```mermaid
flowchart TD
  N0["test_producer_startup.run"]
  N1["Missing receipt"]
  N2["Personal view"]
  N3["Approved checkout"]
  N4["Repeated request"]
  N0 -.->|"Test · HTTP request must fail with 409"| N1
  N0 -.->|"Test · A scoped response can have no personal feedback"| N2
  N0 -.->|"Test · One queue can clear as the merge queue gains the checkout"| N3
  N0 -.->|"Test · Response is replayed without authorizing a producer"| N4
```

<details><summary>Connection evidence</summary>

- **Test** · `test_producer_startup.run` → `Missing receipt` · HTTP request must fail with 409 · [test_producer_startup.py L43](../../backend/test_producer_startup.py#L43)
- **Test** · `test_producer_startup.run` → `Personal view` · A scoped response can have no personal feedback · [test_producer_startup.py L67](../../backend/test_producer_startup.py#L67)
- **Test** · `test_producer_startup.run` → `Approved checkout` · One queue can clear as the merge queue gains the checkout · [test_producer_startup.py L70](../../backend/test_producer_startup.py#L70) [test_producer_startup.py L71](../../backend/test_producer_startup.py#L71)
- **Test** · `test_producer_startup.run` → `Repeated request` · Response is replayed without authorizing a producer · [test_producer_startup.py L79](../../backend/test_producer_startup.py#L79)

</details>

**1. Start two producers**<br>
The disposable bend fixture creates separate keys A and B. The test calls setup for each key. A’s original receipt fails when B tries to use it, when the inbox is skipped and after A repeats setup. The direct HTTP request also rejects missing startup data with 409.<br>
[`producer_startup.setup`](../../backend/producer_startup.py#L32) [`producer_startup.verify`](../../backend/producer_startup.py#L251)

**2. B reserves WO-001**<br>
A reads a startup token. B then reserves WO-1 on the study branch. The normalized WO is WO-001. A’s old token is now stale. Even with a refreshed receipt, A cannot schedule B’s reservation. Two separate checks cover freshness and actual ownership.<br>
[`claims.normalize_wo`](../../backend/claims.py#L58) [`claims.insert_claim`](../../backend/claims.py#L642) [`producer_startup.verify`](../../backend/producer_startup.py#L251)

**3. B submits a review**<br>
B submits the fixture’s art review with a full commit. A’s brief now reports that review ID in startup.director_queue. Nothing is yet eligible to merge. This is an unplanned test fixture. Managed deliveries also need the checks in Editorial clearance and publication.<br>
[`reviews.publish_review`](../../backend/routers/reviews.py#L231) [`production.build_snapshot`](../../backend/production.py#L721)

**4. The owner approves**<br>
A’s earlier token becomes stale again. Both personal arrays for A are empty. Its project summary contains the approval and eligible claim, with the private reply and checkout note excluded. The director queue is now empty. A receives check_merge_queue. B receives route_feedback for the same round.<br>
[`producer_startup.reconcile`](../../backend/producer_startup.py#L124) [`producer_brief.personal`](../../backend/producer_brief.py#L124) [`workflow.integration_checks`](../../backend/workflow.py#L215)

**5. Check a separate request**<br>
A requests work on WO-003. An identical retry replays the response. B’s overlapping request is refused. The test counts exactly one pending request and searches the log for SESSION_OVERLAP. The fixture establishes queue eligibility and routing. A separate Git fixture verifies integration.<br>
[`production.request_session`](../../backend/production.py#L2010) [`production.replay`](../../backend/production.py#L537) [`diagnostics.logs`](../../backend/diagnostics.py#L297)

> Read test_producer_startup from its token and ask helpers through the final count. The example uses generated test records. No production key or real game state appears in the guide.

**Records**<br>
[`production_startups`](../../backend/production.py#L136) [`claims`](../../backend/db.py#L401) [`reviews`](../../backend/db.py#L84) [`feedback_entries`](../../backend/db.py#L181) [`production_session_requests`](../../backend/production.py#L143) [`logs`](../../backend/diagnostics.py#L32)

**Tests**<br>
[`test_producer_startup`](../../backend/test_producer_startup.py#L1) [`test_team_delivery`](../../backend/test_team_delivery.py#L1)

<a id="continuity"></a>

## 20 · What happens after each turn

Can the producer start another independent order, should it wait, or must it stop?

```mermaid
flowchart TD
  N0["producer_session.snapshot"]
  N1["production.snapshot_for"]
  N2["producer_session.observe"]
  N3["producer_session.local"]
  N4["producer_session.current"]
  N5["Hold exception"]
  N6["producer_session.stopped"]
  N7["producer_session.reconcile"]
  N8["Retry deadline"]
  N9["producer_session.isolate"]
  N10["session.json"]
  N11["work_queue.record_checkout_location"]
  N12["producer_session.report"]
  N13["production.report_producer_status"]
  N14["producer_session.pause_task"]
  N15["work_queue.report_compute_pause"]
  N16["team_git.report_location"]
  N17["producer_pool.save"]
  N18["checkout_locations"]
  N19["claims"]
  N20["producer_session.restore"]
  N21["team_git.prepare"]
  N22["work_queue.claim_next_work"]
  N23["producer_session.main"]
  N24["Service exit"]
  N25["feedback_entries"]
  N26["producer_signals"]
  N27["work_queue.wait_for_producer_change"]
  N28["producer_pool.revision"]
  N29["producer_session.finish_turn"]
  N30["producer_session.turn_record"]
  N31["producer_session.run"]
  N32["Wait for capacity"]
  N33["Hold without a waiting worker"]
  N34["Keep a clean hold"]
  N35["Recognize saved publication"]
  N36["Local loop exit"]
  N37["production_events"]
  N38["producer_session.check_departments"]
  N39["producer_session.turn"]
  N40["producer_session.dispatch"]
  N41["Worktree setup hold"]
  N42["Discard stale retry"]
  N43["Quota wait"]
  N44["Session replaced"]
  N45["Restart on failure"]
  N46["producer_session.beat"]
  N47["Cancelled or expiring"]
  N48["Repair check"]
  N49["Idle polling"]
  N50["Return or keep checkout"]
  N51["Quota disposition"]
  N52["producer_session.launch"]
  N53["Hard turn timeout"]
  N54["Worker outcome"]
  N55["Timeout outcome"]
  N56["Unsafe timeout"]
  N0 -->|"MCP · Read all orders, including completed ones"| N1
  N2 -->|"Call · Inspect local state and remote tip"| N3
  N2 -->|"Call · Verify holder, generation and deadline"| N4
  N2 -.->|"Stop · No dispatch on missing order, occupied slot or conflicted ownership"| N5
  N6 -.->|"Stop · Unconfirmed process group blocks recovery"| N5
  N7 -.->|"Stop · Stop if a dirty turn also reports an access or repair failure"| N5
  N7 -.->|"Retry · Unchanged unsuccessful launch • bounded retries while time remains"| N8
  N9 -.->|"Write · Save the interrupted turn and exclude it from further selection"| N10
  N9 -->|"MCP · Matching managed active checkout only • stopped is false"| N11
  N12 -->|"MCP · Send locations and phase for this lease"| N13
  N14 -->|"MCP · Report a confirmed limit for this key"| N15
  N14 -->|"Call · On eligible backlog work, ask to return a stopped checkout"| N16
  N11 -->|"Call · Validate claim, version, branch and authority"| N17
  N17 -.->|"Write · Save the location with any return time"| N18
  N17 -.->|"Write · Release only on a verified eligible return"| N19
  N20 -->|"Call · Restore the verified revision after reservation"| N21
  N20 -->|"MCP · Reserve the returned order after checking its remote"| N22
  N23 -.->|"Stop · A Hold exits 78. Transient network failures exit 75"| N24
  N25 -.->|"Trigger · An inserted answer increments the game revision in the same transaction"| N26
  N27 -->|"Call · Poll for change and recheck access before returning"| N28
  N26 -.->|"Read · Read the revision for one game"| N28
  N29 -->|"Call · Save observed inputs and pending attempts"| N30
  N7 -->|"Call · Remember a clean hold without repeating it"| N30
  N31 -.->|"Branch · An occupied slot seen by the loop waits. Occupancy discovered inside observe stops reconciliation"| N32
  N31 -.->|"Branch · If nothing else qualifies, report held orders and keep watching"| N33
  N7 -.->|"Branch · With no local edits, a hold or empty completion records any required department IDs"| N34
  N7 -.->|"Branch · A new receipt and a clean checkout finish the turn before retry logic"| N35
  N31 -.->|"Branch · At 25 seconds remaining the loop stops. Pending tasks or holds skip the explicit end call"| N36
  N37 -.->|"Trigger · Recorded production events also advance the project revision"| N26
  N31 -->|"Call · Recheck held orders before new selection"| N38
  N31 -->|"Call · Reconcile an unfinished saved task before entering the loop"| N7
  N39 -->|"Call · Check state before launch"| N2
  N39 -->|"Call · Dirty tree or changed retry • preserve without launching"| N9
  N40 -.->|"Branch · Caught setup errors hold the order before a worker starts"| N41
  N31 -.->|"Branch · Choose again when the order or feedback IDs changed"| N42
  N31 -.->|"Wait · A reported compute pause takes precedence over dispatch"| N43
  N31 -.->|"Stop · Stop if the brief reports another holder or generation"| N44
  N24 -.->|"Retry · The supplied service restarts on failure after 15 seconds, except exit 78"| N45
  N46 -.->|"Stop · The heartbeat guard also checks the 12-second cutoff during an active turn"| N47
  N31 -.->|"Branch · Explicit repair skips isolated work and can clear eligible ordinary holds"| N48
  N31 -.->|"Wait · Wait up to 18 seconds per loop, bounded by the next retry and the session deadline"| N49
  N16 -->|"Tool · Send the location and stopped flag using the provided tool caller"| N11
  N17 -.->|"Branch · Require a stopped writer, enabled pool, verified clean revision and passing protection checks"| N50
  N14 -.->|"Branch · A verified return completes this order locally. Retry an unchanged turn after reset or hold uncertain work"| N51
  N52 -.->|"Branch · Journal timeout before signalling the group. Confirm shutdown before returning to the turn"| N53
  N52 -.->|"Branch · A normal exit can report completion, an access issue, a requested hold or failure. Apply the checks in code order"| N54
  N7 -.->|"Branch · After ownership checks, isolate unless a new publication is saved on a clean worktree"| N55
  N52 -.->|"Stop · A startup timeout, access error or unconfirmed shutdown still stops dispatch"| N56
```

<details><summary>Connection evidence</summary>

- **MCP** · `producer_session.snapshot` → `production.snapshot_for` · Read all orders, including completed ones · [producer_session.py L217](../../kit/tools/producer_session.py#L217) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L327](../../backend/app.py#L327) [production.py L2411](../../backend/production.py#L2411) [production.py L2408](../../backend/production.py#L2408) [production.py L1198](../../backend/production.py#L1198)
- **Call** · `producer_session.observe` → `producer_session.local` · Inspect local state and remote tip · [producer_session.py L412](../../kit/tools/producer_session.py#L412) [producer_session.py L297](../../kit/tools/producer_session.py#L297)
- **Call** · `producer_session.observe` → `producer_session.current` · Verify holder, generation and deadline · [producer_session.py L415](../../kit/tools/producer_session.py#L415) [producer_session.py L227](../../kit/tools/producer_session.py#L227)
- **Stop** · `producer_session.observe` → `Hold exception` · No dispatch on missing order, occupied slot or conflicted ownership · [producer_session.py L417](../../kit/tools/producer_session.py#L417) [producer_session.py L418](../../kit/tools/producer_session.py#L418)
- **Stop** · `producer_session.stopped` → `Hold exception` · Unconfirmed process group blocks recovery · [producer_session.py L302](../../kit/tools/producer_session.py#L302)
- **Stop** · `producer_session.reconcile` → `Hold exception` · Stop if a dirty turn also reports an access or repair failure · [producer_session.py L537](../../kit/tools/producer_session.py#L537)
- **Retry** · `producer_session.reconcile` → `Retry deadline` · Unchanged unsuccessful launch • bounded retries while time remains · [producer_session.py L579](../../kit/tools/producer_session.py#L579) [producer_session.py L581](../../kit/tools/producer_session.py#L581) [producer_session.py L22](../../kit/tools/producer_session.py#L22)
- **Write** · `producer_session.isolate` → `session.json` · Save the interrupted turn and exclude it from further selection · [producer_session.py L517](../../kit/tools/producer_session.py#L517) [producer_session.py L180](../../kit/tools/producer_session.py#L180) [producer_session.py L107](../../kit/tools/producer_session.py#L107) [producer_session.py L603](../../kit/tools/producer_session.py#L603)
- **MCP** · `producer_session.isolate` → `work_queue.record_checkout_location` · Matching managed active checkout only • stopped is false · [producer_session.py L509](../../kit/tools/producer_session.py#L509) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L325](../../backend/app.py#L325) [work_queue.py L38](../../backend/work_queue.py#L38) [work_queue.py L748](../../backend/work_queue.py#L748) [work_queue.py L749](../../backend/work_queue.py#L749)
- **MCP** · `producer_session.report` → `production.report_producer_status` · Send locations and phase for this lease · [producer_session.py L305](../../kit/tools/producer_session.py#L305) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L327](../../backend/app.py#L327) [production.py L2425](../../backend/production.py#L2425) [production.py L2408](../../backend/production.py#L2408) [production.py L2274](../../backend/production.py#L2274)
- **MCP** · `producer_session.pause_task` → `work_queue.report_compute_pause` · Report a confirmed limit for this key · [producer_session.py L458](../../kit/tools/producer_session.py#L458) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L325](../../backend/app.py#L325) [work_queue.py L38](../../backend/work_queue.py#L38) [work_queue.py L723](../../backend/work_queue.py#L723) [work_queue.py L724](../../backend/work_queue.py#L724)
- **Call** · `producer_session.pause_task` → `team_git.report_location` · On eligible backlog work, ask to return a stopped checkout · [producer_session.py L477](../../kit/tools/producer_session.py#L477) [team_git.py L154](../../kit/tools/team_git.py#L154)
- **Call** · `work_queue.record_checkout_location` → `producer_pool.save` · Validate claim, version, branch and authority · [work_queue.py L753](../../backend/work_queue.py#L753) [producer_pool.py L270](../../backend/producer_pool.py#L270)
- **Write** · `producer_pool.save` → `checkout_locations` · Save the location with any return time · [producer_pool.py L314](../../backend/producer_pool.py#L314)
- **Write** · `producer_pool.save` → `claims` · Release only on a verified eligible return · [producer_pool.py L321](../../backend/producer_pool.py#L321)
- **Call** · `producer_session.restore` → `team_git.prepare` · Restore the verified revision after reservation · [producer_session.py L151](../../kit/tools/producer_session.py#L151) [team_git.py L81](../../kit/tools/team_git.py#L81)
- **MCP** · `producer_session.restore` → `work_queue.claim_next_work` · Reserve the returned order after checking its remote · [producer_session.py L147](../../kit/tools/producer_session.py#L147) [producer_session.py L189](../../kit/tools/producer_session.py#L189) [reviewstudio_mcp.py L89](../../kit/tools/reviewstudio_mcp.py#L89) [mcp_http.py L216](../../backend/mcp_http.py#L216) [app.py L324](../../backend/app.py#L324) [mcp_http.py L32](../../backend/mcp_http.py#L32) [mcp_http.py L284](../../backend/mcp_http.py#L284) [mcp_http.py L293](../../backend/mcp_http.py#L293) [app.py L325](../../backend/app.py#L325) [work_queue.py L38](../../backend/work_queue.py#L38) [work_queue.py L469](../../backend/work_queue.py#L469) [work_queue.py L470](../../backend/work_queue.py#L470)
- **Stop** · `producer_session.main` → `Service exit` · A Hold exits 78. Transient network failures exit 75 · [producer_session.py L838](../../kit/tools/producer_session.py#L838) [producer_session.py L839](../../kit/tools/producer_session.py#L839) [producer_session.py L842](../../kit/tools/producer_session.py#L842) [producer_session.py L826](../../kit/tools/producer_session.py#L826)
- **Trigger** · `feedback_entries` → `producer_signals` · An inserted answer increments the game revision in the same transaction · [producer_pool.py L68](../../backend/producer_pool.py#L68) [producer_pool.py L80](../../backend/producer_pool.py#L80) [producer_pool.py L83](../../backend/producer_pool.py#L83)
- **Call** · `work_queue.wait_for_producer_change` → `producer_pool.revision` · Poll for change and recheck access before returning · [work_queue.py L689](../../backend/work_queue.py#L689) [producer_pool.py L87](../../backend/producer_pool.py#L87)
- **Read** · `producer_signals` → `producer_pool.revision` · Read the revision for one game · [producer_pool.py L88](../../backend/producer_pool.py#L88)
- **Call** · `producer_session.finish_turn` → `producer_session.turn_record` · Save observed inputs and pending attempts · [producer_session.py L450](../../kit/tools/producer_session.py#L450) [producer_session.py L427](../../kit/tools/producer_session.py#L427)
- **Call** · `producer_session.reconcile` → `producer_session.turn_record` · Remember a clean hold without repeating it · [producer_session.py L557](../../kit/tools/producer_session.py#L557) [producer_session.py L427](../../kit/tools/producer_session.py#L427)
- **Branch** · `producer_session.run` → `Wait for capacity` · An occupied slot seen by the loop waits. Occupancy discovered inside observe stops reconciliation · [producer_session.py L745](../../kit/tools/producer_session.py#L745) [producer_session.py L748](../../kit/tools/producer_session.py#L748) [producer_session.py L417](../../kit/tools/producer_session.py#L417)
- **Branch** · `producer_session.run` → `Hold without a waiting worker` · If nothing else qualifies, report held orders and keep watching · [producer_session.py L777](../../kit/tools/producer_session.py#L777) [producer_session.py L781](../../kit/tools/producer_session.py#L781) [producer_session.py L791](../../kit/tools/producer_session.py#L791)
- **Branch** · `producer_session.reconcile` → `Keep a clean hold` · With no local edits, a hold or empty completion records any required department IDs · [producer_session.py L546](../../kit/tools/producer_session.py#L546) [producer_session.py L550](../../kit/tools/producer_session.py#L550) [producer_session.py L556](../../kit/tools/producer_session.py#L556)
- **Branch** · `producer_session.reconcile` → `Recognize saved publication` · A new receipt and a clean checkout finish the turn before retry logic · [producer_session.py L540](../../kit/tools/producer_session.py#L540) [producer_session.py L541](../../kit/tools/producer_session.py#L541)
- **Branch** · `producer_session.run` → `Local loop exit` · At 25 seconds remaining the loop stops. Pending tasks or holds skip the explicit end call · [producer_session.py L731](../../kit/tools/producer_session.py#L731) [producer_session.py L794](../../kit/tools/producer_session.py#L794)
- **Trigger** · `production_events` → `producer_signals` · Recorded production events also advance the project revision · [producer_pool.py L70](../../backend/producer_pool.py#L70) [producer_pool.py L83](../../backend/producer_pool.py#L83)
- **Call** · `producer_session.run` → `producer_session.check_departments` · Recheck held orders before new selection · [producer_session.py L759](../../kit/tools/producer_session.py#L759) [producer_session.py L585](../../kit/tools/producer_session.py#L585)
- **Call** · `producer_session.run` → `producer_session.reconcile` · Reconcile an unfinished saved task before entering the loop · [producer_session.py L729](../../kit/tools/producer_session.py#L729) [producer_session.py L523](../../kit/tools/producer_session.py#L523)
- **Call** · `producer_session.turn` → `producer_session.observe` · Check state before launch · [producer_session.py L672](../../kit/tools/producer_session.py#L672) [producer_session.py L411](../../kit/tools/producer_session.py#L411)
- **Call** · `producer_session.turn` → `producer_session.isolate` · Dirty tree or changed retry • preserve without launching · [producer_session.py L675](../../kit/tools/producer_session.py#L675) [producer_session.py L677](../../kit/tools/producer_session.py#L677) [producer_session.py L684](../../kit/tools/producer_session.py#L684) [producer_session.py L497](../../kit/tools/producer_session.py#L497)
- **Branch** · `producer_session.dispatch` → `Worktree setup hold` · Caught setup errors hold the order before a worker starts · [producer_session.py L659](../../kit/tools/producer_session.py#L659) [producer_session.py L660](../../kit/tools/producer_session.py#L660) [producer_session.py L661](../../kit/tools/producer_session.py#L661)
- **Branch** · `producer_session.run` → `Discard stale retry` · Choose again when the order or feedback IDs changed · [producer_session.py L753](../../kit/tools/producer_session.py#L753) [producer_session.py L754](../../kit/tools/producer_session.py#L754)
- **Wait** · `producer_session.run` → `Quota wait` · A reported compute pause takes precedence over dispatch · [producer_session.py L741](../../kit/tools/producer_session.py#L741) [producer_session.py L791](../../kit/tools/producer_session.py#L791)
- **Stop** · `producer_session.run` → `Session replaced` · Stop if the brief reports another holder or generation · [producer_session.py L735](../../kit/tools/producer_session.py#L735) [producer_session.py L736](../../kit/tools/producer_session.py#L736)
- **Retry** · `Service exit` → `Restart on failure` · The supplied service restarts on failure after 15 seconds, except exit 78 · [producer-session.service L10](../../kit/tools/producer-session.service#L10) [producer-session.service L11](../../kit/tools/producer-session.service#L11) [producer-session.service L12](../../kit/tools/producer-session.service#L12) [producer-session.service L13](../../kit/tools/producer-session.service#L13)
- **Stop** · `producer_session.beat` → `Cancelled or expiring` · The heartbeat guard also checks the 12-second cutoff during an active turn · [producer_session.py L310](../../kit/tools/producer_session.py#L310) [producer_session.py L312](../../kit/tools/producer_session.py#L312) [producer_session.py L364](../../kit/tools/producer_session.py#L364)
- **Branch** · `producer_session.run` → `Repair check` · Explicit repair skips isolated work and can clear eligible ordinary holds · [producer_session.py L712](../../kit/tools/producer_session.py#L712) [producer_session.py L719](../../kit/tools/producer_session.py#L719) [producer_session.py L721](../../kit/tools/producer_session.py#L721) [producer_session.py L723](../../kit/tools/producer_session.py#L723)
- **Wait** · `producer_session.run` → `Idle polling` · Wait up to 18 seconds per loop, bounded by the next retry and the session deadline · [producer_session.py L787](../../kit/tools/producer_session.py#L787) [producer_session.py L788](../../kit/tools/producer_session.py#L788) [producer_session.py L791](../../kit/tools/producer_session.py#L791)
- **Tool** · `team_git.report_location` → `work_queue.record_checkout_location` · Send the location and stopped flag using the provided tool caller · [team_git.py L167](../../kit/tools/team_git.py#L167) [team_git.py L169](../../kit/tools/team_git.py#L169) [work_queue.py L749](../../backend/work_queue.py#L749) [work_queue.py L38](../../backend/work_queue.py#L38) [app.py L325](../../backend/app.py#L325)
- **Branch** · `producer_pool.save` → `Return or keep checkout` · Require a stopped writer, enabled pool, verified clean revision and passing protection checks · [producer_pool.py L293](../../backend/producer_pool.py#L293) [producer_pool.py L296](../../backend/producer_pool.py#L296) [producer_pool.py L298](../../backend/producer_pool.py#L298) [producer_pool.py L300](../../backend/producer_pool.py#L300) [producer_pool.py L309](../../backend/producer_pool.py#L309) [producer_pool.py L313](../../backend/producer_pool.py#L313)
- **Branch** · `producer_session.pause_task` → `Quota disposition` · A verified return completes this order locally. Retry an unchanged turn after reset or hold uncertain work · [producer_session.py L480](../../kit/tools/producer_session.py#L480) [producer_session.py L486](../../kit/tools/producer_session.py#L486) [producer_session.py L488](../../kit/tools/producer_session.py#L488) [producer_session.py L492](../../kit/tools/producer_session.py#L492)
- **Branch** · `producer_session.launch` → `Hard turn timeout` · Journal timeout before signalling the group. Confirm shutdown before returning to the turn · [producer_session.py L23](../../kit/tools/producer_session.py#L23) [producer_session.py L338](../../kit/tools/producer_session.py#L338) [producer_session.py L356](../../kit/tools/producer_session.py#L356) [producer_session.py L360](../../kit/tools/producer_session.py#L360) [producer_session.py L367](../../kit/tools/producer_session.py#L367) [producer_session.py L371](../../kit/tools/producer_session.py#L371) [producer_session.py L376](../../kit/tools/producer_session.py#L376) [producer_session.py L379](../../kit/tools/producer_session.py#L379) [producer_session.py L398](../../kit/tools/producer_session.py#L398) [producer_session.py L703](../../kit/tools/producer_session.py#L703) [producer_session.py L708](../../kit/tools/producer_session.py#L708)
- **Branch** · `producer_session.launch` → `Worker outcome` · A normal exit can report completion, an access issue, a requested hold or failure. Apply the checks in code order · [producer_session.py L390](../../kit/tools/producer_session.py#L390) [producer_session.py L400](../../kit/tools/producer_session.py#L400) [producer_session.py L402](../../kit/tools/producer_session.py#L402) [producer_session.py L404](../../kit/tools/producer_session.py#L404) [producer_session.py L405](../../kit/tools/producer_session.py#L405)
- **Branch** · `producer_session.reconcile` → `Timeout outcome` · After ownership checks, isolate unless a new publication is saved on a clean worktree · [producer_session.py L530](../../kit/tools/producer_session.py#L530) [producer_session.py L532](../../kit/tools/producer_session.py#L532) [producer_session.py L534](../../kit/tools/producer_session.py#L534) [producer_session.py L540](../../kit/tools/producer_session.py#L540) [producer_session.py L726](../../kit/tools/producer_session.py#L726) [test_producer_recovery.py L255](../../backend/test_producer_recovery.py#L255)
- **Stop** · `producer_session.launch` → `Unsafe timeout` · A startup timeout, access error or unconfirmed shutdown still stops dispatch · [producer_session.py L357](../../kit/tools/producer_session.py#L357) [producer_session.py L397](../../kit/tools/producer_session.py#L397) [producer_session.py L379](../../kit/tools/producer_session.py#L379) [producer_session.py L302](../../kit/tools/producer_session.py#L302)

</details>

**1. Check the existing session**<br>
The Codex supervisor verifies the paired runner, game, grant, scope, worker limit and deadline. A reconnect uses the saved journal and a new fence on that same lease. Stop on revocation, expiry, replacement or uncertain shutdown. A reconnect retains the original deadline.<br>
[`producer_session.current`](../../kit/tools/producer_session.py#L227) [`producer_session.connect`](../../kit/tools/producer_session.py#L242) [`producer_session.stopped`](../../kit/tools/producer_session.py#L300) [`production.reconnect_producer_session`](../../backend/production.py#L2226)

**2. Check capacity and compute**<br>
A busy worker keeps its slot. A confirmed compute limit pauses dispatch. Only a stopped writer with a verified clean checkpoint can return eligible work to the pool. Wait for capacity or reset. Preserve local edits and recheck the original deadline before dispatch.<br>
[`producer_session.run`](../../kit/tools/producer_session.py#L710) [`producer_session.beat`](../../kit/tools/producer_session.py#L309) [`producer_session.pause_task`](../../kit/tools/producer_session.py#L453) [`producer_pool.save`](../../backend/producer_pool.py#L270)

**3. Choose eligible work**<br>
Use the personal brief to select one live feedback round, a cleared question, changed work on an owned checkout or new work. A new result, version or department resolution can wake the same checkout. Routing a reply saves the decision and next step, and the supervisor remembers one pending continuation. Exclude unsafe work and isolated orders. A ready count alone cannot authorize a checkout. If no work qualifies, wait for a change or a timeout before refreshing the brief. A hold on one order leaves independent work eligible.<br>
[`producer_session.answers`](../../kit/tools/producer_session.py#L597) [`work_queue.producer_needs`](../../backend/work_queue.py#L284) [`work_queue.wait_for_producer_change`](../../backend/work_queue.py#L678)

**4. Run one turn**<br>
Use a dedicated worktree. Journal the task before launch. Preserve a changed worktree before a launch or retry. The supervisor keeps checking the lease while the child runs. Never repeat an uncertain write. Retry an unchanged failed launch within limits. At timeout, journal the interruption before terminating the child group. A startup timeout stops the supervisor.<br>
[`producer_session.turn`](../../kit/tools/producer_session.py#L670) [`producer_session.dispatch`](../../kit/tools/producer_session.py#L650) [`producer_session.launch`](../../kit/tools/producer_session.py#L315)

**5. Verify the outcome**<br>
Check that the child exited and the worker slot is free. Compare the checkout owner, files, checkpoint and publication with the saved starting point. An unknown writer or conflicting owner stops dispatch. A new publication survives a lost reply. After a turn timeout, isolate even unchanged work unless a clean checkout has a new publication.<br>
[`producer_session.observe`](../../kit/tools/producer_session.py#L411) [`producer_session.reconcile`](../../kit/tools/producer_session.py#L523) [`producer_session.finish_turn`](../../kit/tools/producer_session.py#L444)

**6. Preserve and continue**<br>
Keep local edits, the saved branch and the interrupted task together. Keep isolated orders out of automatic retries, including feedback and newly cleared questions. A clean department hold can wake when its requirements resolve. After success or a local hold, recheck time, lease and queue under the same approval. On ordinary holds, route fresh replies without starting a worker or changing the stage.<br>
[`producer_session.isolate`](../../kit/tools/producer_session.py#L497) [`producer_session.check_departments`](../../kit/tools/producer_session.py#L585) [`producer_session.report`](../../kit/tools/producer_session.py#L304)

> Run python3 docs/architecture/render.py --verify-producer with the backend test environment. The replay holds one dirty checkout, publishes a different order, handles feedback once, picks up new work and respects Stop. It uses scripted turns, real MCP calls and temporary Git worktrees. Live harness behavior still needs observation.

**Records**<br>
[`production_grants`](../../backend/production.py#L167) [`production_leases`](../../backend/production.py#L186) [`producer_recovery`](../../backend/producer_recovery.py#L12) [`production_worker_runs`](../../backend/production.py#L237) [`production_checkpoints`](../../backend/production.py#L265) [`checkout_locations`](../../backend/producer_pool.py#L15)

**Tests**<br>
[`test_producer_recovery`](../../backend/test_producer_recovery.py#L1) [`test_session_recovery`](../../backend/test_session_recovery.py#L1)

## Maintaining this guide

Edit [connections.py](connections.py), [flows.py](flows.py), [visuals.py](visuals.py) and [page.html](page.html), then run `python3 docs/architecture/render.py` from the repository root. The generator checks direct call sites, SQL operations, tool registrations and source anchors. Use `--check` to detect stale outputs. Use `--verify-producer` to also check live route and tool registration in a temporary app and run the disposable producer tests with the backend dependencies. Other cited tests run separately. Static checks alone cannot prove runtime reachability.
