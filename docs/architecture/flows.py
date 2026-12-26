"""Source for each path in the ReviewStudio guide. Build with python3 render.py."""
paths = []


def path(key, title, question, steps, records, tests, trace):
    paths.append(dict(key=key, title=title, question=question, steps=steps,
                      records=records.split(), tests=tests.split(), trace=trace))


# Each step names the main operation, its implementation, the branch and the source symbols.
path("request", "A request through the studio",
     "Where does a click or producer command go, and which process actually changes the game?", [
    ("React or a producer", "App reads the route and selected game. The browser API helper sends JSON with cookies. A local producer can use the stdio adapter, which proxies remote tools and adds uploads and Git commands.",
     "Local tools run on the machine with the repository.", "App.App api.req reviewstudio_mcp.main"),
    ("FastAPI entry points", "The Docker build compiles React and copies its distribution into the Python image. The app mounts API routers, the MCP endpoint and the built single-page client. Startup initializes SQLite and may start the backup task.",
     "Missing API routes return 404 instead of the app shell.", "app._lifespan app.spa_fallback mcp_http.mcp_endpoint"),
    ("Resolve the caller", "A request carries an actor. A registered MCP name selects a server handler. The dispatcher sends blocking calls to a thread, then awaits any asynchronous result. HTTP handlers use the same domain modules.",
     "Share links cannot call MCP. Unknown tools produce a JSON-RPC error.", "auth.resolve_actor mcp_http.register_handlers work_queue.tool"),
    ("Read or change records", "Domain handlers enforce scope and validate input. Multi-record writes commonly use an immediate SQLite transaction. The game project slug scopes records. The event stream can tell a browser to reload.",
     "Exceptions roll back the transaction. Media and Git operations need separate cleanup.", "db.get_conn production.record_event events.broadcast_event"),
    ("Return and refresh", "A successful MCP call includes structuredContent. Application errors may be carried inside a successful HTTP response. The page renders API data and listens for server-sent events.",
     "Use the request ID when an operation fails. See Diagnostics.", "mcp_http._rpc_ok events.sse_events diagnostics.TraceRequests"),
], "projects production_events", "multi_creator producer_workflow speed",
     "Follow a single WO (work order) through Planning, Checkout, Delivery and Integration. Git owns the game files. ReviewStudio owns review rounds, checkouts and operational decisions.")

path("identity", "Identity and authority",
     "How can two producers belong to the same user and still have different assignments?", [
    ("Sign in", "Login checks channel policy, failure limits and the supplied password against the account. A successful browser login creates a session. Share visitors and key clients have different actor kinds.",
     "Inactive accounts and invalid sessions cannot inherit browser access.", "auth_admin.auth_login security.check_login_rate_limit auth.create_session"),
    ("Pair a machine", "A signed-in contributor chooses a game, harness and computer. The pairing command has a five-minute lifetime. Redemption checks the active account, identity and expiry, then consumes the pairing.",
     "Repair rotates the credential while preserving the existing game key ID.", "game_setup.pair game_setup.redeem producer_connection.connect"),
    ("Resolve each request", "Authentication considers an agent API key, browser session, then scoped share access. A game-specific key limits accessible projects. A key uses the creator’s eligible grants and carries its own numeric ID.",
     "An expired or revoked key is rejected. A visible machine label alone proves no ownership.", "auth._resolve_actor auth.active_agent_key"),
    ("Check the operation", "Project, department, thread and review grants have different reach. Review permission determines commenting and decision rights. Checkout access covers every department involved in the linked records.",
     "The signed-in game owner must personally approve sessions and decide roadmap items.", "auth.permission_for_review claims.require_checkout_access production._require_director"),
], "users sessions api_keys user_grants share_links producer_pairings producer_profiles default_agents login_failures",
     "game_setup producer_connection sessions checkout_departments api_key_hygiene",
     "When a checkout is missing, compare project, user ID and key ID first. Then inspect the department chain. A browser default affects new routing, while an existing checkout keeps its holder.")

path("startup", "Producer startup",
     "What prevents an empty personal queue from being mistaken for an idle game?", [
    ("Verify setup", "get_game_setup checks the expected key if supplied, reports the registered profile and stores a setup record for the game and key. The local adapter can supply the expected key automatically.",
     "Wrong key stops setup. A setup lasts up to 24 hours and a later setup replaces it.", "work_queue.get_game_setup work_queue._verify_producer producer_startup.remember_setup"),
    ("Surface open handoffs", "get_game_setup returns handoff_flags for the visible work orders. get_producer_brief rebuilds them under startup.handoff_flags. The server checks released submissions, each role’s last run, missing reviewers and completed prerequisites whose links are still open. Reading a flag leaves it visible to the next eligible producer.",
     "A stale signal calls for verification. It cannot establish that a worker stopped.", "producer_startup.handoff_flags workflow.released_approvals work_queue._scan_issues"),
    ("Build the project picture", "get_producer_brief reads one snapshot. Startup reconciliation includes visible active and in-review checkouts, pending feedback metadata, interruptions, internal checks, director rounds, Pow Wows and pending requests. startup.overlaps identifies pairs of existing requests with visible orders in common. Replies from completed orders and earlier rounds go to startup.feedback_history and do not drive startup.next_action.",
     "Only a lead sees the startup merge queue. Personal feedback text stays scoped.", "work_queue.get_producer_brief production.build_snapshot producer_startup.reconcile"),
    ("Separate personal duties", "personal selects this user and key’s claims and answers. A separate dispatch plan ranks candidate orders. Startup binds the project picture to the setup, key and game. The revision travels to the inbox.",
     "An available order is a candidate. It confers no reservation or grant.", "producer_brief.personal producer_brief.DispatchPlan producer_brief.handoff"),
    ("Choose the operating mode", "A direct request uses the registered game key by default. An Automatic listener retains execution unless the owner explicitly prioritizes direct requests. The compact brief pages ready orders while retaining personal answers and safe continuations. The checkout write rechecks policy on a direct request. Older clients retain the full brief and existing independent operations.",
     "A wake never starts a direct run. Supervised work uses the full startup receipt, lease and capacity checks.", "game_setup.set_interactive session_limits.interactive work_queue.compact_brief work_queue.claim_next_work"),
    ("Check the inbox", "For a supervised request, pass startup.revision as startup_revision to get_inbox for that game with mine enabled. The server includes the routed inbox state in startup_token. Detailed feedback and attachments stay in the inbox.",
     "SETUP_REQUIRED means the setup is missing, expired or no longer matches the profile.", "tickets_inbox.get_inbox tickets_inbox.build_inbox producer_startup.inbox_token"),
    ("Recheck before insertion", "A new request carries startup_token. The writer recomputes the brief inputs and inbox under the write lock. It rejects conflicting pending scopes (SESSION_OVERLAP), another holder (SESSION_RESERVED) and a stuck checkout (SESSION_STUCK). Exact retries can reuse an existing request.",
     "STARTUP_REQUIRED or STARTUP_STALE returns 409. Recheck setup, brief and inbox.", "producer_startup.verify production.request_session production.request_production_session"),
], "production_startups producer_profiles claims production_session_requests production_idempotency",
     "producer_startup producer_ownership game_setup handoff_flags",
     "Example with two keys. Key B holds a trout study, and Key A sees no personal checkout. A can still see the visible study under startup.checkouts with mine false. The gate verifies that the data was fetched and remains current. It cannot prove that a model understood the answer or resolved a creative question.")

path("permission", "Session approval and handoff",
     "Which records let a producer coordinate work, and how does a later client take over?", [
    ("Ask for a window", "A request describes client, scope, worker limit and duration. Retrying the same operation can return its recorded receipt. A request is pending until the owner acts.",
     "A request cannot start workers.", "production.request_session production.replay production.remember"),
    ("Owner decides", "decide_request checks the signed-in game owner and pending state. Approval validates that the selected key belongs to an eligible lead. The writer checks every named order against that user and key before creating the grant. Decline closes the request.",
     "A conflicting holder or Stuck order leaves the request pending. The owner can decline it.", "production.decide_request production._key_owner_actor producer_startup.verify_scope"),
    ("Acquire once", "acquire checks the holder user, key, client, unused grant and expiry. Simultaneous grants require disjoint named scopes and separate producer and runner keys. Under the write lock it checks all named orders again before consuming the grant and assigning a new fence number.",
     "A conflict leaves the grant unused. Retry after the handoff if the grant is still valid.", "production.acquire producer_startup.recheck_scope production.acquire_producer_session"),
    ("Coordinate and stop", "Lease-bound order writes check the live lease, identity, fence and approved scope. Heartbeats report cancellation. The owner can revoke. End collects open worker information in a handoff.",
     "A heartbeat does not extend authorization. The supervisor must stop its local processes.", "production._order_writer production.heartbeat_producer_session production.revoke_grant production.end"),
], "production_session_requests production_grants production_leases production_worker_runs production_checkpoints",
     "production producer_workflow producer_ownership producer_startup",
     "A session coordinates broader production. Assigned checkout work has its own authorization path. The lease is not a universal middleware check on every tool. It also does not grant merge approval.")

path("planning", "Planning and acceptance",
     "What makes a proposed idea eligible, and who says a feature is complete?", [
    ("Define a target", "The roadmap connects stable items to milestones. Each revision carries the outcome, criteria, state and position. Project contributors may propose new items or links. Leads control plan changes beyond these proposals.",
     "Expected versions protect a newer edit from a stale client.", "planning.read_plan roadmap.apply_change roadmap._require_access roadmap._expect"),
    ("Create a work order", "create_work_order requires a registered department and confirmed milestone-feature pair. One transaction mints the number, writes the ready order, links the target and saves the first Markdown brief.",
     "A new order remains unclaimed. Editing preserves its identity and requires the current brief revision.", "native_orders.create_work_order native_orders._save native_orders.edit_work_order"),
    ("Resolve dependencies", "Confirmed edges feed roadmap_active_blockers. SQL triggers reject cycles. DispatchPlan reads confirmed targets and blockers, ranks the current milestone first and favors work that unblocks other orders within that group.",
     "The dependency record must be resolved or removed. A note about completion does not change the edge.", "producer_brief.DispatchPlan claims.require_clear_dependencies roadmap._link"),
    ("Version the design", "The document catalog resolves current editions and links. A director save accepts its edition. A paired producer publishes immediately with a saved byline. Other contributors and imports submit pending editions. Assignment packages reference the edition and its decision version.",
     "A changed edition or decision can require a fresh check before delivery.", "document_library.catalog document_library.save_document assignments._edition_changes"),
    ("Accept an edition", "The director records evidence for a specific current revision. The decision writer checks version and criterion references. The studio_check_decision trigger independently enforces project ownership, revision and decision sequence.",
     "Supporting features have a separate count. A merged WO does not automatically accept the target.", "roadmap._decision planning.decide document_library.decide"),
], "roadmap_items roadmap_targets roadmap_revisions roadmap_feature_orders roadmap_dependencies roadmap_active_blockers studio_document_revisions studio_decisions native_work_orders production_orders",
     "planning native_orders roadmap document_library",
     "A WO can contribute to several features. Check each confirmed link and its milestone. Progress counts and owner acceptance answer different questions.")

path("checkout", "Checkout and transfer",
     "How does the database prevent two workers from owning the same change?", [
    ("Find candidates", "The queue filters requested changes by current round and routing. For a ready WO it checks confirmed targets, blockers, lease scope where applicable, visibility, existing claims and worker state.",
     "The list is a preview. Another producer may act before checkout.", "work_queue.candidates work_queue.list_available_work"),
    ("Reserve atomically", "claim_next_work selects again in a transaction. insert_claim follows related tickets and reviews to the WO, checks all departments, normalizes paths and compares reservations. Branch and target uniqueness protect concurrent writers.",
     "A lost selection can return a null claim. A conflicting explicit reservation can return 409.", "work_queue.claim_next_work claims.insert_claim claims.find_path_warnings claims.reserve_branch"),
    ("Track the holder", "Ordinary expiry respects active writers, open questions and merge locks. In the shared pool a warning allows continued work. Only unused reservations time out automatically. Submitted work enters in_review.",
     "An in-review checkout can still have a recorded answer. See Checkout status.", "claims.heartbeat_claim claims.expire_stale_claims claims.on_review_uploaded"),
    ("Transfer or recover", "A human transfer checks recipient permissions, unfinished worker IDs and versions, and any integration lock. The assignment version changes. An expired checkout can be recovered separately when no newer checkout has replaced it.",
     "Confirming a stop records an interruption. It does not terminate a worker.", "claims.reassign_claim workflow.confirm_handoff team.recover"),
], "claims production_worker_runs production_checkpoints merge_locks",
     "checkout_departments producer_ownership multi_machine producer_workflow",
     "After a transfer the new producer requests the same checkout ID with its own key and reads the checkpoint. A new worker run keeps the former holder’s evidence intact.")

path("status", "Checkout status and Stuck",
     "Why can a producer hold work even when the director has nothing to review?", [
    ("Find the review", "Checkouts resolves the submitted review, or the review target when applicable. Current rounds are grouped by game, normalized WO and discussion. The merge queue has priority for eligible entries.",
     "An old or explicitly replaced round cannot become current through a filter.", "team.dashboard review_flow.scope review_flow.current_rounds"),
    ("Classify the reservation", "An active checkout without a review link is Checked Out. An in-review checkout must have its own submission, even if it targets a review. A missing or mismatched link makes it Stuck.",
     "CHECKOUT_NO_REVIEW and CHECKOUT_REVIEW_MISSING distinguish these failures.", "workflow.checkout_states workflow.checkout_status CheckoutCard.CheckoutCard"),
    ("Classify the live round", "Only needs_review means Awaiting Review. A known answer, requested change, approval or Pow Wow has its own label. A stale round or unknown status falls back to Stuck.",
     "CHECKOUT_REVIEW_STALE and CHECKOUT_STATUS_UNKNOWN identify uncertain states.", "workflow.checkout_states workflow.checkout_status TeamView.TeamView"),
    ("Keep a diagnostic trail", "The project scan carries checkout IDs and error codes into diagnostics. Repeated observations of the same open issue are coalesced. Seeing a corrected record can close the prior incident.",
     "A closed diagnostic leaves the review and its decision history intact.", "diagnostics.record_request diagnostics.write Diagnostics.Diagnostics"),
], "claims reviews review_replacements logs", "diagnostics team_delivery review_flow",
     "Trace a discrepancy by checkout ID, linked review ID and current round. Compare the claim state, the displayed checkout status and Production’s next actor. Each represents a different fact.")

path("statehistory", "Shared work order cards and state history",
     "How can you verify the same work order across views and trace what changed?", [
    ("Install the journal", "Startup installs the rules, stream triggers and an initial inventory in one SQLite transaction. Each stream identifies the game, record, state and any version or work order. The inventory uses the observation time.",
     "Restarting does not duplicate the inventory or invent earlier transitions.", "db.init_db state_tracking.install state_tracking.streams"),
    ("Verify the write", "A heartbeat cannot submit a review. SQLite checks the actual submission link, protected reviews, merge proof, versions and roadmap parent relationships. The service also checks current rounds, permissions and remote Git evidence.",
     "A rejected write rolls back. The request log can still record the failure code.", "claims.heartbeat_claim state_checkout_issues state_integration_issues db.get_conn"),
    ("Record the change", "A trigger on each tracked table writes the old and new values alongside the change. A temporary trigger links the request, user and key when available. Direct SQLite writers can record changes without a web request.",
     "A rolled-back change leaves no history entry. Sequence numbers order committed entries.", "state_tracking.install_stream state_tracking.attach_origin diagnostics.TraceRequests"),
    ("Compute one card", "The snapshot joins current rounds, checkout state, queue eligibility, worker activity and blockers. Each order has one card with its ID, title, department, holder, agent and progress. A checkout problem takes precedence. An unresolved live approval that arrived after its checkout closed can also leave a managed order Stuck without a current holder.",
     "An open dependency prevents an idle order from appearing Ready. A review verdict belongs to its round.", "production.build_snapshot production._build_snapshot workflow.display_status workflow.order_card"),
    ("Render each view", "The shared heading reads the card. Dependencies draws connections and Roadmap adds milestone and feature placement. All Reviews groups by game and work order. Each matching round has its own preview, question and verdict beneath the order. Standalone reviews use the same preview. Checkouts retains reservation controls.",
     "The card badge is shared. The surrounding view can add actions and evidence.", "WorkOrderCard.WorkOrderCard workStatus.workStatus ProductionView.ProductionView RoadmapView.RoadmapView reviewGroups.groupReviews ReviewOrderCard.ReviewOrderCard ReviewOrderCard.ReviewPreview"),
    ("Trace an inconsistency", "The site administrator selects a game and searches by entity, WO or request ID. Game checks run on the current records. A trace link opens the matching diagnostic request while retained.",
     "An issue flags a record for investigation. Reading history never advances it.", "StateHistory.StateHistory diagnostics.state_history state_tracking.history state_tracking.audit"),
], "state_history state_origin state_checkout_issues state_integration_issues production_orders roadmap_revisions claims reviews",
     "state_tracking diagnostics team_delivery planning",
     "In the disposable test, an attempted heartbeat into review returns STATE_SUBMISSION_REQUIRED. No state changes. A real review submission then changes the same checkout from active to in_review and the card to Awaiting Review.")

path("assignment", "Worker assignment and evidence",
     "What does a department receive, and how is its return checked?", [
    ("Build the assignment", "build requires a matching project, checkout ID, user and key. It validates expiry and the linked department chain. The package includes brief, registered role, targets, feedback, document editions, edit holds and latest checkpoint.",
     "An unknown role, unresolved blocker or missing path reservation appears as an edit hold.", "assignments.build assignments._brief assignments._documents"),
    ("Bind the work", "The return template fingerprints scope, holder, checkout version, branch, paths, brief, document editions, related rounds and pending answers. It assigns each criterion a milestone, feature and one-based index.",
     "A heartbeat alone does not change the assignment revision. A transfer or scope change can.", "assignments._return_template producer_brief.edition_map"),
    ("Record the worker", "Progress validates the actor, claim, role and reservation. A first update creates the worker run. Later updates compare run ID and version. Every update appends a checkpoint with the next step, evidence and remaining checks.",
     "An unfinished run in the same role blocks a duplicate. A stale run version returns 409.", "production.progress production._worker_update production._run_matches_claim"),
    ("Validate the return", "The producer submits a result against the current assignment. Validation checks allowed role, changed paths, full revision format, unique evidence IDs, criterion names, references and file types. The server computes attachment hashes for retries.",
     "Out-of-scope paths or invented criteria are rejected. Missing proof and failed checks are recorded as gaps.", "department_results._submit department_results._validate department_results._check_media"),
    ("Append the evidence", "The stored report preserves its context. The response contains gaps, a review draft and updated workflow state. Corrections use a new result. Reviewers can retrieve history and authorized files.",
     "A valid report does not publish a review. The producer still inspects the actual diff and media.", "department_results._save department_results.get_department_results department_results.download"),
], "claims production_worker_runs production_checkpoints department_results", "department_results producer_workflow producer_ownership",
     "A passing check points to evidence IDs within its own report. The server checks the structure and presence of that evidence. Department staff and the producer judge what it demonstrates.")

path("delivery", "Editorial clearance and publication",
     "Which checks protect a commit-backed review before it replaces an earlier round?", [
    ("Gather current results", "For a managed delivery, review selects the latest result per role for this checkout, producer and current assignment or matching native evidence context. Stage-only changes preserve evidence. New writes still require the current assignment revision. It needs an implementing report with changed paths and a commit.",
     "Dependencies, unfinished workers, open feedback, missing reservations and unresolved risks can block delivery.", "workflow.managed workflow.review"),
    ("Check the editor", "The editor template names the exact non-editor result IDs. A READY return must reference the set under review. The latest editor record must follow the other results. All participating reports must be complete, pass and agree on the commit.",
     "A newer department result invalidates prior clearance. The producer arranges independent review.", "assignments.build department_results._validate workflow.status"),
    ("Upload and check access", "submit_for_review and uploaded reviews share publication logic. Preflight checks the game and quota. The server streams bounded files and inspects media. Under the write lock, it checks department access again.",
     "Upload failure cleans the new review folder. A mismatched department cannot be used to dodge scope.", "work_queue.submit_for_review reviews.publish_review reviews.check_submission storage.write_upload_limited"),
    ("Bind the review to its work order", "Every round needs an order in the same game. Under the upload lock, Studio checks the order or creates a parent for older producers. An unnumbered follow-up can reuse an unambiguous parent by discussion. Startup migrates legacy parentless reviews and their referenced reservations together. The parent and review commit together.",
     "The database rejects missing parents and detaching edits. A new parent alone does not schedule work, approve delivery or grant a checkout.", "review_parents.discussion_parent review_parents.ensure_order review_parents.create review_parents.install review_parents.require"),
    ("Ask a visual question", "A plain question without a commit is direction. A cleared visual study needs a current media result named by its editor. A partial visual-only result can defer unrun implementation checks. The publisher verifies the files, saves the selected IDs and uses a separate thread. The checkout retains its owner, state and delivery reference.",
     "The brief marks an open study as waiting and skips its resume hint. Independent orders remain available. Text alone cannot offer a visual question. A study approval cannot integrate a commit.", "work_queue.producer_needs workflow.review workflow.creative_question department_results.cleared_study department_results.ask_creative_question claims.on_review_uploaded"),
    ("Pin the exact delivery", "before_publish rebuilds the managed assignment and checks ready state, title, department, branch and commit. The transaction saves the review and media, binds the checkout, and pins the assignment, results, paths and target scope.",
     "A question or preview with no commit skips this commit gate and cannot qualify for integration.", "workflow.before_publish claims.on_review_uploaded workflow.pin"),
    ("Notify the audience", "Publication creates eligible notifications and emits review and claim events after committing. The browser can reload the visible round and its media.",
     "A delivered notification proves neither review nor approval.", "reviews._notify_new_review notifications.notify events.broadcast_event"),
], "department_results delivery_reviews reviews media_items native_review_briefs notifications",
     "department_results department_exchange team_delivery native_orders",
     "If the package reports needs_editor, inspect reviewed_result_ids and the current commit. A review-editor role is checked in code. Independent staffing and the quality of the presentation still require producer oversight.")

path("answer", "Review decisions and Pow Wows",
     "How does a director’s answer reach the right producer and survive a correction?", [
    ("Read the live discussion", "ReviewDetail presents media, questions and prior rounds. The server groups round currency by game, normalized WO and discussion. A repeated title on another order cannot give it this answer.",
     "Explicit replacements retire a source round. A new order keeps its own decisions.", "ReviewDetail.ReviewDetail reviews.get_review review_flow.current_rounds production.replace_round"),
    ("Record the response", "submit_feedback checks review permissions and merge locks. A Pow Wow on any official answer sets both the feedback decision and review status to pow_wow. The database rejects conflicting writes. A different submitted choice is retained for history only. A correction supersedes earlier uncollected official feedback.",
     "Advisory comments leave review status unchanged. Forwarding can send their content to an agent.", "reviews.submit_feedback state_pow_wow_issues reviews.forward_feedback_to_agent"),
    ("Route by identity", "An active checkout takes precedence, even when held by a human alone. Otherwise routing uses the posting key or the browser poster’s game default. FeedbackPlan checks account eligibility and attaches the next action.",
     "Unassigned feedback remains visible for routing. It does not belong to whoever reads it first.", "claims.review_assignment production.FeedbackPlan review_flow.next_action"),
    ("Choose the next action", "The brief and inbox route a current assigned Pow Wow to discussion. The assignment lists an edit hold. After discussion, the director can clear the selections and submit a new response. A change request reactivates the matching checkout. An approval still requires the integration checks.",
     "A Pow Wow never automatically converts to a revision or approval.", "production.build_snapshot tickets_inbox.build_inbox review_flow.next_action assignments.build"),
    ("Apply and acknowledge", "advance validates order version, review linkage, current answer IDs, disposition and routing authority. It writes the disposition, acknowledgement and next action together. Omit to_stage for a live answer on the same WO to preserve the existing stage, blocker and evidence.",
     "If even one answer was corrected or belongs elsewhere, the batch rolls back.", "production.advance tickets_inbox.can_ack_review production.advance_work_order"),
], "reviews feedback_entries review_replacements decisions production_dispositions production_orders",
     "discussion review_flow producer_ownership keyless_routing default_agents",
     "For a missing reply, follow review ID → feedback ID → claimed key → disposition. A collected answer without the relevant disposition may still require producer action. A Pow Wow is a request to discuss the creative choice.")

path("integration", "Approval through verified main",
     "What proves the exact reviewed commit reached the game repository?", [
    ("Calculate eligibility", "integration_checks examines in-review submissions in answer order. It requires a current human approval with a user ID and no answering agent key, a commit, the matching branch and WO, and any required brief, scope, reservation and dependency checks.",
     "A review can display Approved while its checkout remains outside the merge queue.", "workflow.integration_checks workflow.queue team.list_merge_queue"),
    ("Lock the first entry", "begin_merge checks project lead permission, an idle merge lock and a configured repository. It pins the first eligible claim, review, commit, actor and unique attempt identifier.",
     "Another merge waits. A signed-in lead can recover an abandoned lock.", "team.begin_merge team._attempt team.unlock"),
    ("Integrate locally", "The kit checks the base worktree, reconciles a configured remote and verifies the approved branch tip and paths before a new merge. It checks for tree conflicts, merges and pushes when a remote is configured.",
     "A moved branch tip needs a new round. A commit already in local main takes the retry path.", "team_git.merge_next team_git.check_paths"),
    ("Verify independently", "finish_merge reads the reserved commit and configured repository. Outside the write lock, verify fetches GitHub main into a fresh bare repository and asks Git whether the approved commit is its ancestor.",
     "Missing ancestry returns 409. A connection failure returns 503. Neither completes the checkout.", "team.finish_merge github_main.configured github_main.verify"),
    ("Recheck and close", "The final transaction rechecks attempt, actor, queue entry, commit and repository settings. It records the approved commit separately from verified_main, completes the claim and marks the managed order done.",
     "The roadmap still needs its own owner decision. Git ancestry alone cannot prove the tests passed.", "team._record_merge production.record_event roadmap._decision"),
], "merge_locks claims game_github delivery_reviews production_orders production_events", "team_delivery multi_machine producer_workflow",
     "If an approval appears stuck, inspect integration_holds, then the lock and queue position. A merge commit can differ from the approved SHA because the server checks ancestry, not equality with the tip.")

path("listener", "Automatic delivery and local work",
     "When can a listener actually launch a process on a machine?", [
    ("Discover work", "The listener polls for one game and key. Manual mode bypasses ordinary discovery. Other modes associate current feedback with the held claim. Nested direction replies notify the order holder without starting a writer. The server coalesces the event and cancels outdated queued deliveries.",
     "An outstanding stop or another active delivery can prevent a second start.", "dispatch.poll dispatch.discover dispatch.discover_questions review_listener.tick"),
    ("Decide execution", "executable checks automatic mode, current round, key, holder access, latest feedback, active checkout and eligible review status. A delivery token identifies the receipt. Notifications can travel without an edit.",
     "An in-review approval is not an automatic editing instruction.", "dispatch.executable dispatch.receipt"),
    ("Supervise a child", "The local listener renews a working receipt, prepares a clean worktree and checks ancestry. It gives the local agent the reserved paths and review context. It monitors the child as it runs.",
     "The server can stop renewing authority. The local supervisor handles process termination.", "review_listener.execute review_listener.run_agent team_git.prepare"),
    ("Inspect the changes", "The listener checks that branch and previous HEAD stayed intact, stages reserved paths, runs diff checks and rejects unreserved files. It commits and attempts submission through the normal review service.",
     "The listener cannot waive a managed delivery gate. A failed submission can leave a local commit to inspect.", "review_listener.execute team_git.submit workflow.before_publish"),
    ("Receipt or recovery", "The server validates the delivery token and state. A submitted receipt needs a new review. Failed deliveries keep a scrubbed summary for inspection. A listener that never confirms its stop can require manual inspection and retry.",
     "An idle listener may receive an opted-in kit update instead of a job.", "dispatch.receipt dispatch.offer_kit_update update_kit.update_kit"),
], "listeners deliveries claims reviews", "dispatch kit_update producer_connection",
     "The optional listener and a producer session have different authorization paths. A delivery receipt tracks what happened on a machine. It does not consume a producer’s pending answer.")

path("collaboration", "Tickets, redlines and community",
     "How do people leave evidence or propose work without accidentally authorizing it?", [
    ("Capture a redline", "The browser collects marks and optional media positions. The server checks review access and quota, stores redline data and can composite an annotated image. Media access is checked again when files are served.",
     "An annotation can be advisory. It does not itself change the approval state.", "RedlineStudio.RedlineStudio reviews.create_redline media_utils.composite_redline reviews._check_review_access_for_id"),
    ("File and assign a ticket", "Tickets keep their author, area, optional review link and attachment. A human with assignment rights selects a recipient. Assignment follows the ticket and linked review to their departments and creates a checkout.",
     "An agent can file a ticket but cannot assign itself a ticket.", "tickets_inbox.create_ticket tickets_inbox.assign_ticket claims.can_assign_ticket"),
    ("Continue the discussion", "Replies attach to a feedback entry, redline or ticket. The server checks target visibility, resolves eligible mentions and notifies recipients. Forwarded replies appear in a producer’s routed inbox.",
     "A reply or mention does not transfer the checkout.", "replies.create_reply mentions.match replies.forward_reply replies.inbox_replies"),
    ("Publish to the community", "The separate community feed supports posts, comments, files and demo archives. Archive extraction checks member limits, total bytes, destination containment and an unambiguous HTML entry point.",
     "Community posting and a game’s review approval are separate operations.", "community.create_post community._unpack_demo community.serve_demo"),
], "tickets redlines replies community_posts community_files community_comments",
     "replies community checkout_departments multi_creator",
     "To find an idea, start with the ticket ID. To find evidence, start with the exact review and media IDs. Comments can be visible to a friend without granting production access.")

path("departments", "Cross-department requests",
     "How can departments ask for help without transferring a checkout?", [
    ("Open a request", "From Production, choose a work order and a receiving department. Agents use update_department_request. A consultation asks for advice, collaboration coordinates related work and a review checks a commit. A direct Pow Wow goes to the owner.",
     "The sender needs source department access. Only the holder or a project lead can add a delivery hold.", "department_exchange._open DepartmentRequests.DepartmentRequests"),
    ("Route and discuss", "The queue, notifications, producer brief and assignment surface open requests. A participant can link another work order and record replies. Every update appends the actor, message and version.",
     "Only participants and project leads can read the thread. Linking work grants no file or review access.", "department_exchange.queue department_exchange.read department_exchange.change work_queue.get_producer_brief"),
    ("Reserve a specialist", "The holder can ask a named specialist to inspect the current assignment. A visiting role starts a tracked read-only run. The editor receives evidence from mandatory reviews with the other department results.",
     "The normal session scope, heartbeat and worker limit still apply. Reserve edits separately.", "department_exchange.invited department_exchange.bind_worker production._worker_update session_limits.check_worker department_results._save"),
    ("Resolve or escalate", "A receiving contributor can answer. A producer relaying its own request supplies a completed specialist result. A Pow Wow waits for the signed-in game owner to decide or return the question.",
     "Stale replies conflict. A specialist sign-off is tied to one Git commit. It never approves an official game review.", "department_exchange._update department_exchange._result production._require_director"),
    ("Check delivery twice", "Publication and integration check required requests. Reopen a resolved review to sign off a different commit. The owner may cancel a requirement with a recorded explanation.",
     "A merge lock freezes new holds. Optional questions leave delivery open.", "department_exchange.holds workflow.review workflow.integration_checks"),
], "department_requests department_messages department_worker_links production_worker_runs department_results production_events",
     "department_exchange session_limits department_results producer_workflow",
     "Look up the request ID and version, then verify the recorded commit and specialist result against the current checkout.")

path("readmodel", "How the board stays current",
     "Who should act next when Git headers, a checkout and a recent reply disagree?", [
    ("Determine authority", "Imported orders can be Git-managed or ReviewStudio-managed. Native orders use server records. The importer compares source age, live edits and review currency. Conflicts preserve discrepancies for resolution.",
     "A stale board cannot certify a newer review or a completed integration.", "production.status_owner production.import_orders production.set_status_owner"),
    ("Assemble live state", "build_snapshot combines order data, round currency, current answers, dispositions, worker runs, checkouts and verified integrations. It derives the visible stage, next actor and director queue without assigning work.",
     "A stale heartbeat signals uncertainty. A worker is not confirmed stopped by silence.", "production.build_snapshot production.FeedbackPlan production._handoff"),
    ("Present several views", "The production view explains stages. The team dashboard shows individual checkouts and merge eligibility. The roadmap links the same WO to its criteria and target progress. These views answer different questions.",
     "Compare IDs rather than matching display labels across views.", "ProductionView.ProductionView team.dashboard planning.game_summary"),
    ("Refresh after changes", "Notifications use recipients and preferences. A live event can wake the browser. A production event cursor supports replay after a disconnect. Catch-up computes recent changes against the viewer’s last visit.",
     "A browser wake-up carries no authority. Refresh the underlying records before acting.", "notifications.notify events.sse_events production.list_events catchup.build_catchup"),
], "production_settings production_conflicts production_events notifications notification_prefs project_visits studio_archive backlog_revisions",
     "status_owner production notifications catchup rehearse_orders",
     "For migrated games the historical archive and departmental backlog preserve context. Dispatch eligibility comes from live orders, confirmed roadmap links and prerequisites.")

path("storage", "Storage and recovery",
     "Which records live in SQLite, which bytes live on disk, and what does a backup preserve?", [
    ("Initialize storage", "init_db loads the core schema and upgrade steps, initializes production tables and applies roadmap migrations. get_conn enables foreign keys and can begin an immediate transaction for coordinated writes.",
     "A failed write rolls back SQLite changes. External files still need explicit cleanup.", "db.init_db db.get_conn production.init_schema roadmap.init_schema"),
    ("Bound uploaded content", "Media and attachments are written under configured data folders. The upload helper counts bytes. Quota checks include project storage. Readers use scoped access and path containment.",
     "Files exceeding the permitted size or remaining quota are rejected.", "storage.enforce_project_quota storage.write_upload_limited security.safe_resolve_under"),
    ("Snapshot the application", "run_backup uses SQLite’s online backup API and copies the media directories. Unchanged files may be hard-linked from an earlier snapshot. A partial folder is renamed after copying and retention is applied.",
     "A backup root inside application data or a concurrent backup is rejected.", "backup.run_backup backup._copy_media backup._prune"),
    ("Check recovery coverage", "The backup overview reports snapshots and the last outcome. Scheduled backups run only when configured. Diagnostics use a separate database. The game repository and deploy keys have independent storage.",
     "A standard application backup alone does not restore the Git repository, separate deploy keys or diagnostic history.", "backup.backup_overview backup.nightly_loop github_main._key diagnostics.connect"),
], "projects reviews media_items redlines tickets game_github logs",
     "security_backup speed starter_kit",
     "When restoring, verify the database and its media together. Follow the deployment’s separate recovery procedures for repository access and keys. No production data is required to run the referenced tests.")

path("diagnostics", "Tracing a failure",
     "How do you connect a UI alert or failed MCP command to a particular operation?", [
    ("Identify the request", "TraceRequests creates an ID and adds X-Request-ID to the response. The trace tracks elapsed time. Where available, the server resolves the project and numeric actor, key and checkout IDs.",
     "A transport status of 200 can still carry an MCP tool failure.", "diagnostics.TraceRequests diagnostics.project_for mcp_http.mcp_endpoint"),
    ("Classify the failure", "HTTP errors, tool failures and uncaught exceptions receive codes. Browser reports send a fixed category and location. The server records exception class and stack locations without copying exception values or request bodies.",
     "Inspect the stored operation and code. A missing project means the event may be server-wide.", "diagnostics.record_request diagnostics.location main.report diagnostics.browser_error"),
    ("Compare handoff flags", "Producer setup and briefing pass the authenticated account, registered harness and visible flags to diagnostics. The writer compares the last observation per game, work order and flag kind. Worker run IDs separate parallel assignments. A different observer alone leaves the flag unchanged.",
     "A partial scan cannot clear hidden work. A late response cannot undo a newer observation.", "work_queue._scan_issues producer_startup.reconcile handoff_log.facts handoff_log.transitions"),
    ("Keep a bounded log", "Diagnostics use a separate local SQLite store. The writer coalesces open checkout errors per game and checkout. Writes prune history to 14 days and 50,000 rows. A diagnostics write failure is handled independently of the business transaction.",
     "Logs are operational evidence. They never close a checkout or approve a delivery.", "diagnostics.connect diagnostics.write"),
    ("Find the event", "In Admin & Sharing → Logs, filter by game, severity or source. Search for the request ID, error code, WO, username, harness, key or #checkout. Handoff flags show the observer and holder separately. Inspect the operation, build version and location. Compare the corresponding Production record.",
     "The log reader requires a signed-in site administrator. A game API key is insufficient.", "Diagnostics.Diagnostics Diagnostics.FlagEvent diagnostics.logs auth.require_site_admin"),
], "logs log_context handoff_observations production_events production_conflicts", "diagnostics producer_startup handoff_log",
     "Example investigation. A card shows CHECKOUT_NO_REVIEW. Search Logs by #checkout, then use its request ID to see the triggering scan. Verify the submitted review link and actual claim state before deciding how to recover.")

path("example", "A two-producer replay",
     "How can the director queue and one producer’s inbox both be empty while an approved WO still needs attention?", [
    ("Start two producers", "The disposable bend fixture creates separate keys A and B. The test calls setup for each key. A’s original receipt fails when B tries to use it, when the inbox is skipped and after A repeats setup.",
     "The direct HTTP request also rejects missing startup data with 409.", "producer_startup.setup producer_startup.verify"),
    ("B reserves WO-001", "A reads a startup token. B then reserves WO-1 on the study branch. The normalized WO is WO-001. A’s old token is now stale. Even with a refreshed receipt, A cannot schedule B’s reservation.",
     "Two separate checks cover freshness and actual ownership.", "claims.normalize_wo claims.insert_claim producer_startup.verify"),
    ("B submits a review", "B submits the fixture’s art review with a full commit. A’s brief now reports that review ID in startup.director_queue. Nothing is yet eligible to merge.",
     "This is an unplanned test fixture. Managed deliveries also need the checks in Editorial clearance and publication.", "reviews.publish_review production.build_snapshot"),
    ("The owner approves", "A’s earlier token becomes stale again. Both personal arrays for A are empty. Its project summary contains the approval and eligible claim, with the private reply and checkout note excluded. The director queue is now empty.",
     "A receives check_merge_queue. B receives route_feedback for the same round.", "producer_startup.reconcile producer_brief.personal workflow.integration_checks"),
    ("Check a separate request", "A requests work on WO-003. An identical retry replays the response. B’s overlapping request is refused. The test counts exactly one pending request and searches the log for SESSION_OVERLAP.",
     "The fixture establishes queue eligibility and routing. A separate Git fixture verifies integration.", "production.request_session production.replay diagnostics.logs"),
], "production_startups claims reviews feedback_entries production_session_requests logs", "producer_startup team_delivery",
     "Read test_producer_startup from its token and ask helpers through the final count. The example uses generated test records. No production key or real game state appears in the guide.")


# One approval covers repeated decisions. Check the next action as well as the saved result.
path("continuity", "What happens after each turn",
     "Can the producer start another independent order, should it wait, or must it stop?", [
    ("Check the existing session", "The Codex supervisor verifies the paired runner, game, grant, scope, worker limit and deadline. A reconnect uses the saved journal and a new fence on that same lease.",
     "Stop on revocation, expiry, replacement or uncertain shutdown. A reconnect retains the original deadline.", "producer_session.current producer_session.connect producer_session.stopped production.reconnect_producer_session"),
    ("Check capacity and compute", "A busy worker keeps its slot. A confirmed compute limit pauses dispatch. Only a stopped writer with a verified clean checkpoint can return eligible work to the pool.",
     "Wait for capacity or reset. Preserve local edits and recheck the original deadline before dispatch.", "producer_session.run producer_session.beat producer_session.pause_task producer_pool.save"),
    ("Choose eligible work", "Use the personal brief to select one live feedback round, a cleared question, changed work on an owned checkout or new work. A new result, version or department resolution can wake the same checkout. Routing a reply saves the decision and next step, and the supervisor remembers one pending continuation. Exclude unsafe work and isolated orders. A ready count alone cannot authorize a checkout.",
     "If no work qualifies, wait for a change or a timeout before refreshing the brief. A hold on one order leaves independent work eligible.", "producer_session.answers work_queue.producer_needs work_queue.wait_for_producer_change"),
    ("Run one turn", "Use a dedicated worktree. Journal the task before launch. Preserve a changed worktree before a launch or retry. The supervisor keeps checking the lease while the child runs.",
     "Never repeat an uncertain write. Retry an unchanged failed launch within limits. At timeout, journal the interruption before terminating the child group. A startup timeout stops the supervisor.", "producer_session.turn producer_session.dispatch producer_session.launch"),
    ("Verify the outcome", "Check that the child exited and the worker slot is free. Compare the checkout owner, files, checkpoint and publication with the saved starting point.",
     "An unknown writer or conflicting owner stops dispatch. A new publication survives a lost reply. After a turn timeout, isolate even unchanged work unless a clean checkout has a new publication.", "producer_session.observe producer_session.reconcile producer_session.finish_turn"),
    ("Preserve and continue", "Keep local edits, the saved branch and the interrupted task together. Keep isolated orders out of automatic retries, including feedback and newly cleared questions. A clean department hold can wake when its requirements resolve.",
     "After success or a local hold, recheck time, lease and queue under the same approval. On ordinary holds, route fresh replies without starting a worker or changing the stage.", "producer_session.isolate producer_session.check_departments producer_session.report"),
], "production_grants production_leases producer_recovery production_worker_runs production_checkpoints checkout_locations",
     "producer_recovery session_recovery",
     "Run python3 docs/architecture/render.py --verify-producer with the backend test environment. The replay holds one dirty checkout, publishes a different order, handles feedback once, picks up new work and respects Stop. It uses scripted turns, real MCP calls and temporary Git worktrees. Live harness behavior still needs observation.")
