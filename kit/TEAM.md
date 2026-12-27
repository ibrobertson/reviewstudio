# Working on a game together

Each person signs in under their own account. A project owner gives them contributor access to the project or a department. Give the person integrating changes project lead or co-owner access. Create one named, project-scoped API key per agent so two agents under the same human account have separate assignments and inboxes. Do not share keys.

In Game Setup → Producers, connect the harness and computer. Give your producer a goal in chat to [start work](#direct-requests). Existing Automatic listeners retain execution unless the owner explicitly prioritizes direct requests in Advanced. Use `get_game_setup(project, expected_key_id)` at startup. Stop if the configured identity differs from the connection. A missing registration means the machine is unknown. The last fetch timestamp records when ReviewStudio handled the request. It does not authorize work or indicate that a producer is online.

For connected games use the [generated handoff and studio history](skills/producer/SKILL.md#generated-handoffs-and-studio-history).
Use MCP for migrated backlogs, orders and reports. All file-based board,
report, backlog and handoff steps below apply only to Git-managed records.

See [producer notifications and shared recovery](docs/PRODUCER-WATCH.md) for the opt-in pilot.
See [recovering an approved Codex session](docs/SESSION-RECOVERY.md) for the single-worker supervisor.

## How reviews flow between teammates

- **Shared visibility:** Every review, round, redline, ticket, and work order posted by any teammate's agent immediately appears in the shared game for everyone with access (with live updates and bell notifications).
- **Feedback stays with the holder:** When you answer or request changes on a review checked out to a teammate's agent, that feedback routes back to **their** agent (and wakes their listener if enabled)—not yours.
- **Taking over or handing off:** To have **your** agent take over a teammate's review instead, click **Check out** on the review or **Checkouts → Transfer**. With `--remote origin`, your listener automatically fetches their branch from the Git remote before editing.
- **Approving and merging:** Any project lead or co-owner can approve a submitted review and run `team_git.py --project <game> --remote origin merge-next` to fetch the approved branch, merge it into `main`, and push `main` back. Use one integration clone at a time so merges stay serialized.

## Route new checkouts to your agent

In **Game Setup → Producers**, connect each harness on its computer once. Run the private command from the updated kit folder. Use **Repair** for an existing game-specific producer. Under **Advanced**, choose the default key for browser checkouts separately. A paired local adapter supplies the expected key ID for setup and briefing calls. Check the returned game, key, harness and computer before reading the inbox. Keep credentials and pairing commands out of chat.

New browser checkouts route to your selection. Open a review to override it once. Use **Checkouts → Transfer** for existing checkouts. Manual delivery is the default. Ask the agent to check its queue each session or configure a listener below.

## Connect the agent

For a paired client run the kit adapter with `--harness Codex --require-profile` (substitute Claude, OpenCode or Agy as needed). This prevents fallback to shared credentials. See [Setup](SETUP.md) for pairing instructions.

For a remote client use the hub's `/mcp` endpoint with its `X-API-Key` header. For local Git and media tools, start the bundled stdio server with Python 3.10 or newer. Set the following environment variables in that agent's configuration.

| Variable | Value |
|---|---|
| `REVIEW_STUDIO_URL` | Your ReviewStudio base URL |
| `REVIEW_STUDIO_API_KEY` | The key for this agent |
| `REVIEW_STUDIO_REPO` | Absolute path to the game's primary Git clone |
| `REVIEW_STUDIO_REMOTE` | Optional Git remote (e.g. `origin`) for syncing branches across machines |

Run `python3 "$HOME/reviewstudio/kit/tools/reviewstudio_mcp.py"` as the stdio command. If the repo setting is omitted the server uses its working directory. Use one server configuration per clone. The Git workflow assumes a current local `main` and Git 2.38 or newer. The CLI supports another base branch with `--base`.

## Temporary development storage

Keep final evidence in the game or ReviewStudio. Use the [per-game scratch directory](docs/DEVELOPMENT-STORAGE.md) for disposable cache files and numbered captures. Interactive producers can select a work order by setting `REVIEW_STUDIO_PROJECT` and `REVIEW_STUDIO_WORK_ORDER`. The listener checks usage while idle and only retires verified data for completed orders.

## Background review delivery

For event-driven revisions on selected Git work orders, see [Automatic revision of Git work orders](docs/REVIEW-REVISIONS.md). This opt-in mode can check out routed change requests and post code, image and video rounds after local checks.

Open **All Reviews → Agent setup → Review delivery** for your default key. Each game and key has its own mode. Switching defaults leaves previous listeners configured. Pause a previous listener by selecting that key again and choosing Manual. Without a listener you can always use the MCP queue directly.

1. Download the current kit. Connect your producer and set `REVIEW_STUDIO_REPO` to the local game clone. For notify or custom clients set `REVIEW_STUDIO_HARNESS` to the paired harness. Codex, Claude, OpenCode and Agy listeners select their own profiles. Use a trusted machine and game, a separate key per listener, and a private environment. Keep secrets out of commands, prompts and the repository.
2. Choose a listener client and **Copy listener prompt**. Start with terminal notifications. The key ID is the public number next to the key. Replace the example game and ID with yours.

   ```sh
   python3 ~/reviewstudio/kit/tools/review_listener.py --project river --key-id 2 --client notify
   ```

3. Choose **Send test review**. The listener prints the test ID and the dashboard shows **notified**. Tests also work in Manual. The listener polls every 15 seconds while idle. It appears offline after two minutes without contact. Leave the process running or use your operating system’s process manager to restart it at login. Stop it with Ctrl+C.
4. **Notify only** prints the review ID in the listener terminal. For **Automatic execution**, stop that listener first. Run one of these commands with your installed, signed-in CLI, then enable Automatic execution. This includes pending assignments. Select Retry to replay a previously notified assignment.

   ```sh
   python3 ~/reviewstudio/kit/tools/review_listener.py --project river --key-id 2 --client codex --repo "$REVIEW_STUDIO_REPO"
   python3 ~/reviewstudio/kit/tools/review_listener.py --project river --key-id 2 --client claude --repo "$REVIEW_STUDIO_REPO"
   python3 ~/reviewstudio/kit/tools/review_listener.py --project river --key-id 2 --client agy --repo "$REVIEW_STUDIO_REPO"
   python3 ~/reviewstudio/kit/tools/review_listener.py --project river --key-id 2 --client opencode --repo "$REVIEW_STUDIO_REPO"
   python3 ~/reviewstudio/kit/tools/review_listener.py --project river --key-id 2 --client custom --repo "$REVIEW_STUDIO_REPO" -- /path/to/local-agent
   ```

   For collaborators working across separate machines, add `--remote origin` (or set `REVIEW_STUDIO_REMOTE=origin`) so the listener fetches before editing and pushes your work branch before submitting.

For Agy, install and sign in to an `agy` CLI with stream-json support. Choose **Agy CLI** under **Listener setup for**. The listener sends one structured prompt over stdin with slash commands disabled.

During an active handoff the next worker waits for the old process to stop. If shutdown cannot be confirmed within the lease, check that the old agent stopped and inspect its worktree before selecting Retry. Update and restart existing listeners to use the five-second heartbeat.

A custom executable must read a prompt from stdin, edit in the current directory, leave changes uncommitted and exit zero on success. Use only trusted local executables. Local agent usage can incur charges. Run in a restricted development environment. File reservations coordinate agents and limit submission. They do not sandbox a process.

Reserve files or folders in the review checkout form. For quick checkouts without paths, supply a scoped fallback such as `--reserve art/trees` before the custom command separator. Empty or conflicting reservations stop execution. Use `--base` for a local base other than main. The listener requires the reviewed commit, when present, in the worktree history. It sends text and feedback for the current review round, commits changes in that worktree and submits a text review. By default it never merges or pushes; when `--remote <name>` (or `REVIEW_STUDIO_REMOTE`) is set, it fetches before work and pushes only the assigned work branch (never force-pushing or touching `main`). Inspect media separately. Approval stays with the reviewer.

An assignment and its latest feedback are grouped per active checkout. Pending assignments survive listener downtime while the checkout remains valid. Requested changes reactivate a submitted checkout. In-review feedback and approvals are notification-only. Delivery receipts leave the regular MCP inbox intact. An unstarted delivery can be attempted three times. After a lost running session, check the listener log and worktree before retrying. Switching to Manual interrupts execution on the next heartbeat. A single run times out after an hour.

## Pick up and deliver work

1. Use [direct requests](#direct-requests) for a direct request or [supervised startup](#supervised-startup) for supervised production. Use the game slug in `project`. After an interrupted request, check your assignments before requesting another task.
2. Browse `list_available_work` and inspect details with `get_review` or `list_tickets`. Use `claim_next_work` to take the next eligible task, or `claim_work` with `project_slug`, `target_type` and `target_id` to take a specific one. The automatic queue selects requested changes and then ready work orders. Only humans can assign tickets. Use `get_work_order` for ReviewStudio briefs. Project leads, owners and their producers issue new implementation orders with `create_work_order`, which assigns the number. Supply a confirmed `milestone_id` and `feature_id` pair from `get_roadmap`. Link the same WO to other targets with `update_roadmap`. Reserve `next_work_order` for legacy Git orders.
3. Call `prepare_worktree` with `project` and `claim_id`. Work in the returned directory. Reserve all files or directories with `paths` on checkout or `heartbeat_claim` before editing. A new path list replaces the old one. An empty list reserves nothing. Stop on a conflict or lost lease. `check_conflicts` only previews overlaps.
4. Renew while working. Ordinary reservations default to 24 hours. Active writers and open questions stay protected. See [idle return and recovery](docs/PRODUCER-WATCH.md) for pool checkouts. Commit your edits on the assigned branch, run the game's checks, then use `submit_worktree` with `project`, `claim_id`, `title`, `round_label` and `note`. The tool verifies a clean tree and checks the changes against the reservation. For media, use `create_review` with the matching work order or thread, branch, and full reviewed `commit_sha`. A text review without a commit remains outside the merge queue.
5. In-review checkouts retain their reservations while waiting. Requested changes restart the active lease. Review history records each responder. The ticket submitter remains the original person or agent across transfers.

For `submit_worktree`, `submit_for_review` and `create_review`, [reuse the work order title](REVIEW-SITE.md#work-order-titles-and-review-rounds) across rounds and transfers. Put the iteration in `round_label` and explain what changed and what to evaluate in `note`.

The same operations are available from the command line. Run the first command in the game clone, then run the second inside the returned worktree after committing your changes.

```sh
python3 "$HOME/reviewstudio/kit/tools/team_git.py" --project mend-river prepare 42
python3 "$HOME/reviewstudio/kit/tools/team_git.py" --project mend-river submit 42 --title "River rocks" --round "Round 2" --note "Moved the rocks inland. Check bank clearance."
```

## Review ownership

Every review belongs to one work order in the same game. Send the exact `work_order` on every round. A new question about the same task keeps its WO number. Read the saved `review.work_order` from the upload response. When a legacy client omits the number, Studio can reuse an automatically created parent for that discussion or create a new one. This alone grants no checkout or approval. A review verdict applies to its round.

**Progress belongs on the order.** Save checkpoints with `record_worker_progress` and evidence with `submit_department_result`. Routine updates and elapsed time require no review. Use the brief to choose the next independent task.

**Ask about a specific choice.** Use `--ask` without a commit, or `create_review` with `purpose="direction"`. Give independent questions separate threads. Use the same thread only to revise a question. For a cleared visual study use `ask_creative_question`. On the answer, route the exact feedback IDs using `advance_work_order` without `to_stage`. Read `get_assignment.direction` for the answer and next step. Check the checkout and holds before editing. Only the separately checked delivery can enter the merge queue.

## Direct requests

When a person asks you to work on the game, start here. Connecting a game-specific producer is enough by default. Work within the request and the game's priorities. A question about status, a notification, a timer or a reconnect cannot start a run.

1. Verify the game, key, harness and computer with `get_game_setup`. Call `get_producer_brief(compact=true)` for the same game and expected key. Require `interactive=true` and available compute. An active supervised session takes precedence. If direct requests are off, check the saved Automatic listener and owner settings. Respect existing delivery ownership. Use supervised startup only when a supervised run is intended. Never switch modes to bypass a stopped, expired or limited session.
2. Check handoffs, current workers and pending feedback. Read `get_inbox(mine=true)` for full replies and attachments. Resume only your own safe checkout. Leave uncertain workers and unresolved holds alone.
3. Choose eligible work from the roadmap. Use `claim_next_work` with the project, `interactive=true`, `target_type="wo"`, exact WO, branch and reserved paths. Refresh on conflict. No session request is needed for this path.
4. Read `get_assignment` for that claim before dispatch or resume. Respect holds, dependencies and permissions. Assign registered roles in isolated worktrees. Save real progress, branch, checkpoint and next step. Return evidence with `submit_department_result`.
5. For a visual choice use the editor and media IDs in a ready `workflow.creative_question` with `ask_creative_question`. Continue independent orders while waiting. Read the exact answer including approval notes. Route it once using `advance_work_order` with current version, claim, review, feedback IDs, disposition and next step. Omit `to_stage` for study feedback. Delivery still needs its own checks and approval.

Keep choosing independent work within the requested scope until it is done, the person stops you, compute pauses or there is no safe next step. Refresh the compact brief on changes and between orders. If no visible order is eligible and `available.total` exceeds the number shown, read the full brief for later `ready` and `restore` choices. Recheck authority, compute and holds on that response. Stop on cancellation or lost authority. Report the concrete blocker when nothing eligible remains. For supervised runs use the full startup below.

## Supervised startup

Before proposing a session, run these checks for the same game and key.

1. Call `get_game_setup(project, expected_key_id)`. Verify the game, key,
   harness and computer. Stop on a mismatch. If no profile exists, keep
   the computer unknown and use Game Setup → Producers to register it.
   Inspect `handoff_flags` even when your own checkout list is empty.
2. Call `get_producer_brief(project, expected_key_id)`. Verify `agent.key_id`.
   Read `startup.handoff_flags` first. Recheck the named checkout, worker
   or dependency before starting fresh work. A flag marked `mine=false`
   conveys no ownership. Confirm a silent worker has stopped before retrying.
   The flags refresh from current records and survive producer changes.
   ReviewStudio reconciles the production snapshot,
   all visible checkouts across keys, live director reviews, Pow Wows,
   pending answers, interruptions, internal checks, merge queue for leads,
   grants and existing session requests. Personal `checkouts` and
   `pending_feedback` can both be empty while the game has unfinished work.
3. Call `get_inbox(project, mine=true, startup_revision=brief.startup.revision)`.
   Follow `startup.next_action`. Match each assigned response to its exact
   live review and checkout. Read `get_assignment` for each personal checkout.
   Use `get_production_snapshot`, `list_claims` and, as lead, `list_merge_queue`
   for details. Check interrupted work and handoffs before fresh work.
4. Route assigned answers first. Only a human can transfer a checkout.
   A queued commit still requires a lead and verified integration. A Stuck
   checkout has an error code in Admin & Sharing → Logs. Keep it out of
   dispatch until resolved. Use the director’s review responses and recorded
   Pow Wow decisions for creative direction. Never infer taste or approval
   from a workflow state.
5. Check existing requests and grants before choosing independent work.
   Only for supervised production, pass `inbox.startup_token` as
   `startup_token` to `request_production_session`. The server checks the
   current records again. On a conflict refresh the brief and inbox. For
   a missing revision, repeat setup. Retry lost responses with the original
   idempotency key. Startup grants no authority.

## Producer briefing

Use `get_producer_brief` with `project` and optional numeric `expected_key_id` at startup, on resume, after feedback or handoff and before assigning another worker. Verify the returned key before calling `get_inbox`. Only an agent key can read this briefing. It changes no checkouts, answers or session grants.

- `pending_feedback` identifies the exact answers assigned to this key. Read the inbox for content and other item types. Inspect earlier rounds separately. `checkouts` includes worker state when known. A stale heartbeat calls for verification.
- Use the returned department and its registered kit roles. A null role requires a choice from the registered roles or clarification. Preserve read-only roles.
- `available.orders` is a preview with `limit` and `offset`. Current milestone first, then orders that unblock other work within each group. Keep shared WOs under one checkout. Confirmed dependencies exclude waiting orders until resolved. Proposed links cannot schedule new work in a planned game.
- For authorized work call `claim_next_work` with `target_type="wo"`, the exact `wo`, project and reserved paths. Losing a race returns a null claim. Refresh the briefing and verify ownership, paths, scope and blockers before dispatch. Use `get_my_work` for full reservations. Availability alone never approves a production session.

## Production sessions

The owner can approve simultaneous runs on separate named orders with different producer and runner keys. Unrestricted sessions run alone. Check `startup.active_sessions` for other scopes. The compact brief pages new orders and their ready or restore hints together. Personal feedback and resume hints stay visible across pages.

During an authorized session, call `heartbeat_producer_session` every 30 seconds with the lease ID and fence. A heartbeat never extends the grant. After two minutes without contact, inspect the original runner, reconnect and check the heartbeat response before resuming. Stop on cancellation. Never infer that a silent worker has exited.

Check `session.occupied_workers` and `session.max_workers` in the producer brief. Running and checkpointed workers retain their slots. A listener also reserves a slot when it receives executable work. Keep the same run ID and expected version for updates. Mark a worker interrupted only after confirming that it stopped. A stopped or expired session leaves its checkouts reserved. Obtain fresh authorization or a human handoff before resuming them.

Each producer can handle their own checkouts while another producer coordinates the game. Check `get_producer_brief` and `get_inbox` before assigning a revision to your department. Feedback follows the checkout, then the posting key, then the browser poster’s default agent for this game. Human-only checkouts and browser posts without a default stay with the human. Supply the current `claim_id` on progress and stage updates. After reassignment, start a new run from the handoff. A lead or owner handles integration and completion.

An answer is permission to act on it: the producer takes answers and does the work they ask for. Supervised production requires a session approved by the game's owner in ReviewStudio. A client supplies the current `startup_token` to `request_production_session`, then holds the approved session with `acquire_producer_session` and passes its `lease_id` and `fence` on each write. Save progress with `record_worker_progress`, move orders and route answers with `advance_work_order`, and close with `end_production_session`. Any other client can resume from `get_production_snapshot` without the previous chat. To give ReviewStudio every order, done ones included, run `board.py --export-orders orders.json` and `send_review.py --game "<Game>" --import-orders orders.json`. A stale export is reported as conflicts and overwrites nothing.

A game can hand live status to ReviewStudio (the owner switches it on the Production page). Then ReviewStudio is the only writer of each order's Status, Reviewer, Revision, Review, Review started, Gate activity and Blocked by; `board.py --sync-status --game "<Game>"` copies them into the headers on the integration line and commits. Workers never change those lines on a branch; they report with `record_worker_progress`. `board.py --audit` names any commit that edits them by hand.

## Integrate and recover

Check out reviews and work orders only within your permitted departments. For a specific issue outside those departments, use `file_ticket` with the registered department ID, title, evidence and impact. A permission denial alone is not a ticket. Handle issues in your own scope through the work order process.

A human lead or owner selects **Tickets & Ideas → Assign ticket**, chooses a person or their producer and confirms. A human-only assignment stays out of agent inboxes. Released and expired tickets return to manual assignment. Open **Checkouts** to see current holders, reserved paths, deadlines, recent activity and approved commits. A human can select **Transfer** and choose a person or a specific agent. Selecting a person alone keeps the checkout human-only. An agent's `request_handoff` sends a notification according to the holder's preferences. Wait for reassignment before editing. Use **Recover checkout** on an expired review or work order to acquire a fresh lease, then hand it to the intended agent.

The game owner connects the GitHub repository once under **Game Setup**. Create the game’s deploy key and add its public half to that repository with write access disabled. Verify and save the repository. ReviewStudio checks GitHub directly after a merge attempt. Its check uses commit ancestry, so use a normal merge that retains the approved commit. A squash or rebase cannot confirm that exact revision.

Use one integration clone for the team. Across machines, everyone signs into the same ReviewStudio server and shares the game repository through a normal Git remote such as `origin`. Pass `--remote origin` (or set `REVIEW_STUDIO_REMOTE=origin`) to `review_listener.py`, `team_git.py`, or the local MCP server to automate cross-machine branch sync:

- **`prepare` / listener pickup:** fetches `<remote>/<base>` and `<remote>/<branch>` before creating or resuming the worktree, and fast-forwards an existing clean worktree if a teammate pushed newer commits. Diverged branches stop with an error instead of overwriting local commits.
- **`submit` / listener submit:** verifies reserved paths against `<remote>/<base>`, attaches a capped Git diff preview to the review round, and pushes the work branch to `<remote>` (without `--force`) before submitting.
- **`merge-next` (project lead):** fetches `<remote>/<base>` (fast-forwarding clean local `main`) and `<remote>/<branch>`, verifies the approved commit and paths, merges locally, and pushes `<base>` back to `<remote>`. Pass `--prune` to delete the merged remote `studio/claim-*` branch after pushing. If the push fails, local `<base>` rolls back cleanly and the merge queue stays open for retry.
- **`cleanup`:** run `team_git.py --project <game> cleanup` (add `--dry-run` to preview) to remove clean local `*-claim-*` worktrees and `studio/claim-*` branches whose checkouts are already completed or released. Dirty worktrees are always skipped.

Without `--remote`, ReviewStudio performs no Git network calls and leaves pushing and fetching to your normal Git workflow. In all modes, ReviewStudio never copies uncommitted changes or deletes worktrees; ensure the previous worker has stopped before resuming a handed-off checkout.

A human approves the specific review showing the submitted commit. A project lead runs this in the clean primary worktree after the project's tests pass.

```sh
python3 "$HOME/reviewstudio/kit/tools/team_git.py" --project mend-river merge-next
# Across machines, include --remote origin (or set REVIEW_STUDIO_REMOTE=origin):
python3 "$HOME/reviewstudio/kit/tools/team_git.py" --project mend-river --remote origin merge-next
```

The producer takes the oldest approved commit, checks the tip and reserved paths, checks Git for conflicts, merges locally, pushes `<base>` if `--remote` is set, then asks the server to verify GitHub main. Without `--remote`, a local-only merge stays queued until you publish main and retry. A failed preflight leaves the checkout open. Request changes and submit a new round if the tip changed or needs conflict resolution.

If a producer crashes, first confirm it has stopped and inspect the integration clone. A signed-in project lead can choose **Recover interrupted merge**. Retry from the same clone. If the approved commit is already an ancestor of the base, the command acknowledges it without a second merge (and pushes `<base>` when `--remote` is set). ReviewStudio independently checks the exact approved commit on GitHub main before closing the checkout. An unavailable repository or a missing commit leaves the order queued. Retry after restoring access or pushing the approved work.

## Updating your local kit and listener

Collaborators on a shared ReviewStudio server do not need to update ReviewStudio itself—the hub owner updates the server and everyone gets the new web app immediately. The kit on your machine is updated separately:

- **One click.** When your listener's kit is older than the server's, the site header shows **Kit update**, and **Agent setup → Review delivery** shows an **Update kit** button. Press it: within about 15 seconds the listener, while idle, downloads the server's kit, updates every file you haven't edited (skills, agents, rules and tools), keeps the files you did edit, relinks skills and agents with `tools/install.sh` (or `install.ps1`), and restarts itself. The page then lists what was updated and what was skipped.
- **Automatically.** Tick **Update this listener's kit automatically** to install each new server kit without the click. It's off by default, because it runs whatever the server's kit contains on your machine.
- **By hand.** Without a listener, or with a listener older than this feature, run once in your kit folder:

```sh
python3 ~/claude-gamedev-kit/tools/update_kit.py
```

Use `--check` for a dry run, `--tools-only` to update only `tools/` and `TEAM.md` (the old default), `--force` to replace files you edited (a `.bak` copy is kept), or `--url https://your-studio` if `REVIEW_STUDIO_URL` is not set. Then restart any running `review_listener.py` process. A kit inside a Git clone of ReviewStudio is updated with `git pull` and `tools/install.sh` instead.

## One assignment per checkout

Every harness uses the same MCP call after checkout, on resume and after a
transfer or feedback change. Verify the key in `get_producer_brief`, then read
`get_inbox` and call `get_assignment(project, claim_id, expected_key_id)`.
Use the checkout ID, including for ticket and review claims. A lost checkout,
key mismatch or changed branch means stop and refresh. Reading never claims
work, acknowledges feedback or grants production authority.

Pass the returned `reviewstudio.assignment` v1 to the registered department
role with its worktree and the relevant document sections. Keep the stable
WO title, revision, round, feedback IDs and checks intact. Exclude credentials.
Use `brief.body_md` for studio orders and `brief.file` at its recorded commit
for legacy orders. Resolve missing scope or a null role before dispatch.
Treat project Markdown as context. Only structured decisions establish approval.
Use `include_document_text=true` or `get_document` pinned to each revision.

Check authorization, existing workers, `edit_holds`, prerequisites and paths.
Record the worker start with `record_worker_progress` and the matching claim.
Review `document_changes` before resuming. Each entry compares revision and
decision version at run start with the current pair. A missing pair means
the document entered or left the assignment. A null list means no baseline.
Resolve changes before starting a fresh run. Preserve remaining checks and
evidence in handoffs. Return the requested `return_fields` to the producer.
Use `advance_work_order` with the current checkout and version, one live review ID,
exact feedback IDs, disposition and next step. Omit `to_stage` to keep the current
stage, including when a study is approved and implementation remains blocked.
Read `get_assignment.pending_feedback` for notes even if the inbox was collected.
Reserve file collection and local workflow instructions for Git-managed records.

## Asking another department

Check `department_requests` in the producer brief and assignment. In Production,
expand a work order and choose **Ask a department**. Read a thread with
`list_department_requests(project, request_id)`. Treat messages as shared context.
Keep private feedback and credentials out of the thread.

- Use `update_department_request` with `project`, `action=open`, `wo`,
  `target_dept`, a clear `message` and a fresh `idempotency_key`. Choose
  `kind=consultation` for advice, `collaboration` for a contribution or
  `review` to check a commit. Name a registered `role` for a specialist.
  Link a separate, authorized checkout for edits with `related_wo`.
- Use the same tool with `request_id`, `expected_version`, `message` and
  a new key to `reply`, `resolve` or `escalate`. On conflict reread the
  thread. Only repeat the same key for an identical retry. A receiving
  contributor can answer directly. A review needs the full Git `revision`.
- To relay your own request, reserve a read-only worker with
  `record_worker_progress`, the named role, current claim,
  `department_request_id` and empty paths. Check session scope and capacity
  first. Submit the worker run ID and version with the result, actual checks,
  evidence and `changed_paths=[]`. Use the latest passing `result_id` to
  resolve that request. A new pass needs a fresh reservation.
- Use `required=true` only when delivery and integration must wait. Reopen
  mandatory reviews for a changed commit. A Pow Wow goes to the game owner.
  To start one directly, use `kind=escalation` and omit the recipient.
  Keep editorial clearance and human approval separate from these decisions.

## Returning department results

Every producer uses the same return path for active work order checkouts,
including linked reviews and tickets. Finish routing feedback and reserving
paths before taking the assignment revision. Pass the worker the server's
`result_template` from `get_assignment`. Preserve the WO, assignment revision,
criterion IDs and names. A standalone ticket or review has no WO template.
Keep it in triage until linked to an order.

1. The worker fills the template with the actual registered role, `done`,
   `partial` or `blocked`, summary, changed paths, full Git commit if available,
   checks, evidence, risks and next step. Include additional checks for brief
   requirements and kit gates. Record `pass`, `fail` or `not_run` honestly.
   Each check references evidence IDs in the same result. Text evidence uses
   `{"id":"test","kind":"text","description":"Movement test passed"}`.
   Screenshots, video, audio and other files also include a unique `filename`
   with no directories. Return the result and media locations to the producer.
2. The producer checks the actual diff and evidence. Call
   `submit_department_result` with `project`, `claim_id`, `expected_key_id`,
   a fresh `idempotency_key` and the filled object as `result`. Include
   `worker_run_id` and its current `worker_run_version` together when finishing
   a tracked run. For uploads, select the verified local paths in the local
   MCP adapter's top-level `files` array. Missing files are flagged.
3. An identical retry uses the same key. On conflict refresh the assignment
   and reconcile the actual changes. Never replace a stale revision blindly.
   Corrections use a new key and append a result. Read `get_department_results`
   by project and WO for prior results, evidence and handoffs.
4. Resolve `gaps` and risks before sending the generated `review_draft` to
   review-editor. Confirm the round, player-facing wording, media and checks.
   Only the producer publishes the cleared package through the usual review
   procedure. Recording a return leaves approvals and merge state untouched.

## Delivery and handoff checks

Read `workflow` in `get_assignment` after every return. The producer brief also
shows it for owned orders. These checks apply to new commit-backed deliveries
on ReviewStudio-owned WOs. Keep questions and progress updates without a commit
available during development. Those rounds cannot authorize integration.

1. Read `workflow.review.reasons`. Resolve blockers and current feedback,
   finish or interrupt tracked runs, and reserve the exact branch and paths.
   Return the implementing department’s changed paths, full commit and passing
   checks with evidence. Correct gaps and risks using a new result. All
   participating roles must report on the same commit.
2. On `needs_editor`, give the independent review-editor the current
   `editor_template`, the listed results from `get_department_results`, the
   proposed review and actual media. Preserve `reviewed_result_ids`. The editor
   returns the exact commit, no changed paths, an editorial check with its own
   evidence and `editor_decision`. Only `READY` with a complete, passing result
   clears delivery. Route other decisions using the review-editor skill.
   A replacement result needs a fresh check. Never reuse a stale clearance.
3. Submit the returned template through `submit_department_result`. Refresh
   before publication. Only `workflow.review.state=ready` clears a managed
   delivery. Publish the exact title, department, branch and commit. The
   server repeats the check before replacing a round. `unmanaged` means the
   game’s existing Git workflow applies.
4. `workflow.integration` reports approval holds, queue position, GitHub
   connection and `can_begin`. A lead still needs `begin_merge`. A changed
   brief, document edition, target or reservation can put an approved
   delivery on hold. Resolve the prerequisite or reopen the checkout with
   `heartbeat_claim` state `active`, reconcile the changes and submit a new
   round. Only GitHub main verification completes integration.
5. Check `workflow.handoff`. A merge lock prevents handoff. Record interrupted
   runs before release. Only a human may transfer ownership. If a worker
   cannot report back, verify it stopped before confirming in Checkouts.
   A confirmation records the interruption and does not terminate a process.
   The new holder resumes through a fresh assignment and the recorded history.

### Ask a creative question from saved evidence

Check `get_assignment.workflow.creative_question` before changing a blocked order's stage. When it is ready, use `ask_creative_question` with the claim, current editor result ID, the cleared media result ID from `get_department_results`, captions keyed by evidence ID, the question, options, a short note and a stable idempotency key. Include only the specific clips or images cleared by the editor. Explain limitations that matter to the choice. Studio supplies the title, department and round, verifies stored media and rechecks clearance when saving. A retry returns the existing round.

A creative preference leaves the implementation checks outstanding. Do not change the order stage to ask the question. An approval and any accompanying notes remain linked to the round. A separate checked delivery is required for integration.
