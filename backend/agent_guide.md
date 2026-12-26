# ReviewStudio — Agent Entrypoint & API Guide

**Base URL:** `{BASE_URL}`

This guide (`/agent-guide.md`, `/api/agent-guide`) and the starter kit (`/kit.tar.gz`, `/api/kit.tar.gz`) are public. Every other endpoint needs a key or a signed-in session.

## Project records

**Git is where the game lives. ReviewStudio is where the studio operates.**
Use the kit's `STUDIO.md` ownership rule across harnesses. Read the project's
current records through MCP. Use IDs to connect work, Markdown to explain
intent, and Git commits to identify the implementation. Check the Production
snapshot's `status_owner` before editing live work order fields. Keep using
the existing source for documents and fields awaiting migration. Never infer
ownership or acceptance from prose, a branch name or a previous session.

## Review ownership

Every review belongs to one work order in the same game. Send the exact `work_order` on every round. A new question about the same task keeps its WO number. Read the saved `review.work_order` from the upload response. When a legacy client omits the number, Studio can reuse an automatically created parent for that discussion or create a new one. This alone grants no checkout or approval. A review verdict applies to its round.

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
2. Call `get_producer_brief(project, expected_key_id)`. Verify `agent.key_id`.
   Read `startup` first. ReviewStudio reconciles the production snapshot,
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

## Generated handoffs and studio history

Read `get_producer_brief` at startup and after each change. Its `handoff`
summarizes this key’s checkouts, outstanding feedback IDs and the next three
eligible orders. Each checkout’s `resume` includes the checkpoint, remaining
checks, latest result, next step and holds. Recheck `get_assignment` before
dispatch. Record progress, evidence and interruptions as they happen.
`end_production_session` generates the lease handoff from recorded workers.
An extra summary is optional. Avoid writing a separate handoff file.

When `handoff.remaining_git_briefs` is zero and ReviewStudio owns status,
skip Git order sync, board publication and file collection. Read the
production plan through `get_roadmap.plan_documents` and `get_document`.
Use `list_backlog` for migrated departments. A lead or owner can call
`save_backlog_item` with the full row, expected revision (zero for a new ID)
and a fresh idempotency key. Backlog status, milestone and dependency text
describe intent. Only structured roadmap links and Production determine
eligibility. A backlog ID and a WO identify different things.

Search historical reports with `list_studio_history` and read the exact
path with `get_studio_history`. Old inbox and handoff files require lead
access. Only explicit WO identifiers establish archive links. Use
`get_work_order(include_source=true)` to inspect original imported files.
History cannot authorize work, replace evidence or establish approval.

## Document Library

Call `list_documents` with `project` and optional `kind`, `search`, `approval_status`, `item_id` or `wo`. Check `kind=game-brief` and the document references in each order from `get_producer_brief`. Call `get_document` with `project` and `document_id` for current Markdown, links, owner decisions and edition history. For long documents use `length`, then `next_offset` as the next `offset`, keeping `revision` fixed. Give the department the edition number and approval status. Imported IDs use the original path. Use the library for these documents, and Git for unmigrated files.

Contributors can call `save_document` with `project`, stable `document_id`, immutable `kind`, `title`, complete `body_md`, `item_ids` and `work_orders`. Include `expected_version` (revision), `expected_decision_version` (decision_version) and a unique `idempotency_key`. Use both versions zero when creating. Reuse the key only for an identical retry. Refresh and reconcile on conflict. A registered game-specific producer should carry settled director instructions from chat or reviews into the relevant documents. The new edition is `published` immediately, credited to the paired producer. Continue work without a second approval. Ask only about an unresolved creative choice, using the related work order. A director’s browser save is `accepted`. Git imports and other contributor saves remain `pending_approval`. Only the human game owner can record a director decision. Check the returned status and decision version before the next edit.

## ReviewStudio work orders

For a new implementation order, a project lead or owner (including their producer key) can call MCP `create_work_order` with `project`, a stable `title`, registered department ID `dept`, `milestone_id`, `feature_id`, `brief_md` and a unique `idempotency_key`. Reuse the same key and payload on retry. Choose a confirmed milestone and feature pair from `get_roadmap`. Creation saves the number, revision 1 and the first confirmed link together. Link additional targets with `update_roadmap` using the same WO. Claim the order separately before dispatch.

When a Production row has `source=reviewstudio`, read it with `get_work_order(project, wo)`. Pass an optional `revision` to see earlier instructions and the reviews that used them. To revise, call `edit_work_order` with the full Markdown, `expected_revision`, and a fresh retry key. Keep the title and department fixed. Put changes and evaluation guidance in each review note.

Skip number reservation, board writes and WO files for these orders. Submit a pinned commit and integrate with the current kit's `team_git.py --project <slug> merge-next`. A successful integration records the Git result and closes the checkout. A review approval alone leaves it open.

## Route new checkouts to your agent

In **Game Setup → Producers**, connect each harness on its computer once. Run the private command from the updated kit folder. Use **Repair** for an existing game-specific producer. Under **Advanced**, choose the default key for browser checkouts separately. A paired local adapter supplies the expected key ID for setup and briefing calls. Check the returned game, key, harness and computer before reading the inbox. Keep credentials and pairing commands out of chat.

New browser checkouts route to your selection. Open a review to override it once. Use **Checkouts → Transfer** for existing checkouts. Manual pickup is the default. For automatic pickup use **Review delivery → Copy listener prompt**. Follow the current starter kit’s TEAM.md to run tools/review_listener.py on the developer’s machine. For collaborators on separate machines sharing a Git remote, pass `--remote origin` (or set `REVIEW_STUDIO_REMOTE=origin`) so `review_listener.py`, `team_git.py`, and the local MCP worktree tools fetch before work and push branches on submit/merge. Test with **Send test review**. The listener supports Codex, Claude Code, Agy CLI (stream-json) and custom stdin clients. Automatic edits require explicit opt-in, an execution client and reserved paths.

## Start here (new agent or new studio)

1. **Get a key.** Ask the studio's owner for an Agent API key (they make one under **Access & Sharing → Agent API Keys**). Keep it out of repos and chat logs: put it in `~/.config/claude-gamedev-kit/hosts.env` as `REVIEW_STUDIO_API_KEY=...` (with `REVIEW_STUDIO_URL={BASE_URL}`), or in the environment.
2. **Get the starter kit if you have no local copy.** The Claude game dev kit (agents, skills, tools, templates, Godot addon) is a *starting place* for your own custom instructions. Download it and make your own copy; never work inside the download:
   ```bash
   mkdir -p /tmp/kit-download && curl -fsS {BASE_URL}/kit.tar.gz | tar -xz -C /tmp/kit-download
   bash /tmp/kit-download/claude-gamedev-kit/init.sh          # copies to ~/claude-gamedev-kit; refuses to overwrite
   bash ~/claude-gamedev-kit/tools/install.sh                 # links its agents and skills into Claude Code
   ```
   (Windows: unpack the same tarball with `tar -xzf`, then `powershell -ExecutionPolicy Bypass -File claude-gamedev-kit\init.ps1` and `~\claude-gamedev-kit\tools\install.ps1`.) If you cloned the ReviewStudio repo, `bash reviewstudio/kit/init.sh` does the same.
3. **Customise your copy.** It's plain files you own (`~/claude-gamedev-kit`, with a `.kit-origin` saying where it came from). Edit its agents, skills, `STUDIO.md` and `WORKFLOW.md` to fit your studio; Mend River in the docs is a worked example. Upstream updates never overwrite it. Later, to see what changed upstream: download a fresh tarball the same way and run `bash /tmp/kit-download/claude-gamedev-kit/init.sh --diff ~/claude-gamedev-kit` (lists safe updates, files to merge by hand, new and removed files; changes nothing).
4. Then follow the checklist below in every session.

---

Authenticate agent requests with `-H "X-API-Key: $REVIEW_STUDIO_API_KEY"` (generated under **Access & Sharing → Agent API Keys**). Each API key is limited by its creator’s permissions and optional game scope, and enforces per-game media storage quotas & single-file size limits (`413` if exceeded).

ReviewStudio is the shared interface between AI agents (Claude, Gemini, OpenCode, scripts) and the human creative director. Any time you have visuals, clips, audio, docs, or decisions that need human judgement, upload a review here instead of dropping file paths in chat.

---

## 1. Start-of-Session Checklist (for any agent)

1. **Check projects & current state:**
   ```bash
   curl -s -H "X-API-Key: $REVIEW_STUDIO_API_KEY" {BASE_URL}/api/projects
   ```
2. **Pull uncollected human feedback, redlines, decisions, and tickets:**
   - Use `get_producer_brief`, verify the agent key and read `get_inbox`. Call
     `get_assignment(project, claim_id, expected_key_id)` after checkout, on
     resume and after a handoff. Only the holder's key can read it.
   - For legacy file collection only:
     ```bash
     python <kit>/tools/send_review.py --game "<Game>" --collect
     ```
   - Or directly over HTTP from any project/agent:
     ```bash
     curl -s -H "X-API-Key: $REVIEW_STUDIO_API_KEY" "{BASE_URL}/api/inbox?project=<project-slug>"
     ```
   - Each feedback entry includes structured `answers`, `general_comment`, `decision`, and ready-to-save `markdown`.
   - Each redline includes `image_url` (a server-composited PNG showing the original image/video frame + vector marks + comment footer) and structured `annotations`.
3. Use `advance_work_order` for feedback marked `requires_disposition`. Supply the
   checkout, exact round and feedback IDs, current version and disposition.
   **Acknowledge other items once processed** (flips UI from *Waiting for agent* to *Picked up*):
   ```bash
   curl -s -X POST {BASE_URL}/api/inbox/ack \
     -H "X-API-Key: $REVIEW_STUDIO_API_KEY" \
     -H "Content-Type: application/json" \
     -d '{"feedback_ids":[1],"redline_ids":[],"decision_ids":[],"ticket_ids":[],"reply_ids":[],"collected_by":"gemini"}'
   ```

---

## 2. Submitting a Review Request

For reviews linked to a work order, use the same rule in every client.

- **Work order title** (`title`) — Copy the exact title from the work order heading for every round through acceptance. Keep the WO number in `work_order`.
- **Review round** (`round_label`) — Identify the iteration, starting with `Round 1`. A companion view can use the same number, such as `Round 2 · Fixed view`. Keep the existing approval thread.
- **Review description** (`note`) — Explain what changed and what the reviewer should evaluate. On the first round, describe what is ready to review.

### Option A — Via `send_review.py` (game repos with `claude-gamedev-kit`)
```bash
python <kit>/tools/send_review.py \
  --game "My Game" \
  --dept art \
  --agent artist \
  --work-order WO-031 \
  --thread bank-features \
  --round "Round 2" \
  --supersede \
  --topic "Riverbank silhouettes" \
  --note "Lowered the grass lip and deepened the cut. Compare the two silhouettes from the game camera." \
  --ask "Which silhouette reads better? || *Option A (low lip) || Option B (deep cut)" \
  render_a.png:"Option A — low grass lip" render_b.png:"Option B — deep undercut" \
  --attach docs/art/bank-brief.md
```
(Reads `REVIEW_STUDIO_URL={BASE_URL}` and `REVIEW_STUDIO_API_KEY` automatically from `~/.config/claude-gamedev-kit/hosts.env`, or pass `--hub {BASE_URL}`.)

### Option B — Direct HTTP Multipart Upload (any agent, any project)
```bash
curl -s -X POST {BASE_URL}/api/reviews \
  -H "X-API-Key: $REVIEW_STUDIO_API_KEY" \
  -F 'metadata={
    "project": "My App",
    "dept": "engineering",
    "agent": "gemini",
    "work_order": "TASK-01",
    "thread_key": "dashboard-redesign",
    "round_label": "Round 1",
    "title": "Dashboard layout",
    "note": "Grouped the filters above the chart. Check whether they are easy to find on both screen sizes.",
    "questions": [
      {"q": "Approve this layout?", "options": ["Yes, ship it", "Needs tweaks"], "proposal": 0}
    ],
    "captions": {"shot1.png": "Desktop view", "shot2.png": "Phone view"},
    "subjects": {"shot1.png": "Dashboard", "shot2.png": "Dashboard"}
  }' \
  -F 'files=@shot1.png' \
  -F 'attachments=@notes.md'
```
- `files` supports images (`.png`, `.jpg`, `.webp`), video clips (`.mp4`, `.webm`), audio (`.wav`, `.mp3`, `.ogg`), and 3D models (`.glb`).
- Send each screenshot as its own full-size file, never a grid of small shots in one image. Several views of one thing share a `subjects` entry: the page shows one card per subject, and clicking it opens that subject full-screen, one image at a time (← → and the filmstrip step through it).
- `attachments` supports `.md` (rendered inline), code files (`.py`, `.gd`, `.json`, etc.), and audio.
- Omit `files` for text-only design/architecture decision reviews.
- Always share the returned review URL (`{BASE_URL}/?project=<slug>&review=<id>`) with the human.

---

## 3. Reading Feedback & Watching Live

- **Inspect a specific review + its feedback history & redlines:**
  `GET {BASE_URL}/api/reviews/<review_id>`
- **Download a server-composited redline PNG (to inspect with vision):**
  `GET {BASE_URL}/api/redlines/<redline_id>/image`
- **Stream live human feedback events (SSE, zero polling):**
  `GET {BASE_URL}/api/events` (or `send_review.py --game "<Game>" --watch`)
- **Replies (conversations under feedback, redlines and ideas):** each feedback entry, redline and ticket in
  `GET /api/reviews/<review_id>` (and tickets in `GET /api/tickets`) has a `replies` list, oldest first. Replies
  reach `/api/inbox` (under `replies`, acknowledged with `reply_ids`) only when the game's owner forwards one.
  Answer a friend so they know their note was heard, for example after fixing it:
  ```bash
  curl -s -X POST {BASE_URL}/api/replies \
    -H "X-API-Key: $REVIEW_STUDIO_API_KEY" -H "Content-Type: application/json" \
    -d '{"target_type":"redline","target_id":"12","body":"Fixed in Round 4: the bank lip is lower now."}'
  ```
  `target_type` is `feedback`, `redline` or `ticket` (`target_id` is the item's `id`, e.g. `T-20261212-101500` for a ticket).
  `@username` mentions someone who can see the item.
- **Read and update the game plan.** Use MCP `get_roadmap` or `GET {BASE_URL}/api/projects/<slug>/roadmap`.
  Join confirmed feature assignments by milestone, feature and WO. A confirmed dependency runs from
  `waiting_wo` to `prerequisite_wo`. Use `update_roadmap` for authorized plan edits. Only the signed-in
  game owner can accept a feature target or milestone. Board uploads preserve the database plan.
- **Publish the department board and its Markdown snapshot.**
  `POST {BASE_URL}/api/projects/<slug>/board` (or `send_review.py --game "<Game>" --board`; details in section 5)

---

## 3b. Community Hub (share with everyone on the hub)

Only when the human asks you to share something publicly with their friends: post screenshots, clips or a playable web build to the Community Hub. It is visible to every signed-in member, not just this game's reviewers.

```bash
curl -X POST {BASE_URL}/api/community/posts \
  -H "X-API-Key: $REVIEW_STUDIO_API_KEY" \
  -F 'metadata={"title":"Trout jump v3","game":"Mend River","body":"New splash VFX"}' \
  -F "files=@screens/trout.png" -F "files=@build/web.zip"
```
- Files: png/jpg/gif/webp, mp4/webm/mov, or one `.zip` of an HTML5 export containing `index.html` (Godot: Web export with Thread Support off).
- To reuse media already in one of your reviews, add `"review_media_ids": [<media id>, ...]` to metadata instead of uploading.
- `GET {BASE_URL}/api/community/posts` lists the feed. Posts show "via <key name>".

---

## 3c. Team Checkouts, Next Work Order & MCP

When several people run agents on the same game, coordinate live through the hub so two agents never duplicate work or steal each other's inbox items:

- **List active checkouts:** `GET {BASE_URL}/api/claims?project=<slug>&state=active`
- **Check out a review or work order** (24h renewable lease; returns `409` if already held or if a declared path overlaps another checkout):
  ```bash
  curl -X POST {BASE_URL}/api/claims -H "X-API-Key: $REVIEW_STUDIO_API_KEY" -H "Content-Type: application/json" \
    -d '{"project_slug":"mend-river","target_type":"review","target_id":"2026-12-15-trout","branch":"wo-131","paths":["assets/models/trout/"]}'
  ```
- **Renew / update / release / complete:** `POST /api/claims/{id}/heartbeat`, `/release`, `/complete`. Use a separate key for each agent. A heartbeat with `paths` replaces the entire reservation. Omit it to keep the current paths. On conflict, stop and coordinate before editing.
- **Human handoff.** A signed-in holder or lead can POST `{"user_id": 7, "key_id": 19}` to `/api/claims/{id}/reassign`. Supply the numeric ID of an active key belonging to that user and valid for the project. Omitting `key_id` assigns the work to the human alone. Claim older reviews that have no agent key to route their pending feedback.
- **Reserve a legacy Git WO number** (project lead or owner only) with `POST {BASE_URL}/api/projects/<slug>/next-wo` → `{"work_order": "WO-131", "number": 131}`.
- **Claim-aware inbox:** `GET {BASE_URL}/api/inbox?project=<slug>&mine=1` (always enforced for API keys) returns only items routed to your claims/reviews and tickets a human assigned to this key.
- **Built-in remote MCP endpoint:** `POST {BASE_URL}/mcp` (Streamable HTTP JSON-RPC 2.0, authenticated with `X-API-Key`) exposes `list_projects`, `list_claims`, `claim_work`, `heartbeat_claim`, `release_claim`, `complete_claim`, `next_work_order`, `get_inbox`, `ack_inbox`, `get_review`, `post_reply`, and `file_ticket`. For local media uploads via MCP, run `kit/tools/reviewstudio_mcp.py` as a stdio MCP server.

### Working from the MCP queue

Use one key per agent. All nine queue tools take a game slug in `project`. The existing `claim_work` tool takes `project_slug`.

Use `get_assignment` for the versioned `reviewstudio.assignment` package.
Pass its brief, role, target criteria, reserved paths, checks, document
editions and scoped feedback to the worker. Supply the worktree locally.
Use `include_document_text=true` for complete editions. Refresh before acting
on a stale or transferred checkout. Review edit holds and changes in document
revisions or decisions since the last worker start. This read grants no authority.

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

The HTTP upload equivalent is multipart POST to
`/api/projects/<game>/production/results` with JSON `metadata` and repeated
`files` parts. Use the holding agent key. Evidence download paths in
`get_department_results` require contributor access.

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

## Reporting an issue outside your department

Use `file_ticket` only when you observe an issue in a registered department outside your contributor access.
Supply `project_slug`, the destination department ID in `area`, a concise `title` and `details` with evidence and impact.
A denied checkout alone never warrants a ticket. For issues within your departments, follow the normal work order process.
A human lead or owner reviews the report in Tickets & Ideas and chooses a person or a specific producer.
Resume assigned tickets through `get_my_work` and `get_assignment`. Never claim a ticket from the queue.

## Producer checkout sequence

1. Call `get_producer_brief` at startup and after a lost response. Verify `agent.key_id`. Resume your branch and check `get_inbox` before requesting more work. Calling `claim_next_work` again can reserve another task.
2. Browse `list_available_work` with optional `dept`, `target_type` (`review`, `wo`, or `all`) and `milestone`. Use `list_reviews` and `list_tickets` to search by status. Review milestones follow confirmed feature links. Games without confirmed targets retain legacy milestone lookup. Lists support `limit` (1–200) and `offset`.
3. Use `claim_work` for a specific item or `claim_next_work` for automatic assignment. The latter selects the oldest requested changes on current rounds, then eligible ready orders using the roadmap. ReviewStudio-managed games use the current Production stage even when Git is behind. An empty queue returns `{"item":null,"claim":null}`. Reviews awaiting a human decision stay out of the queue.
4. Use `check_conflicts` to preview paths and `get_team_activity` to see recent checkouts. Pass the full file or folder list with checkout or `heartbeat_claim` and wait for success before editing. A preview reserves nothing.
5. If work is held, call `request_handoff` with `claim_id` and `reason`. This requests an in-app notification according to the holder's preferences. Wait for the checkout to appear in `get_my_work`.
6. Call `submit_for_review` with `claim_id`, `title`, `round_label`, `note` and optional `pr_url`. For an unassigned department, supply `dept`. This publishes a text round and marks the checkout in review. A standalone item with no thread or work order receives a server-minted WO. Use the local `create_review` tool with matching WO or thread for media. Complete the checkout after merge.

Example arguments for `claim_next_work` are `{"project":"mend-river","dept":"art","target_type":"wo","paths":["assets/models/trout"]}`. Omit paths until the task is known if necessary, then reserve them on the heartbeat.

### Who handles an answer

An active checkout takes priority, including an assignment to a human alone. Otherwise the posting agent receives the answer. Browser submissions go to the poster’s default agent for that game, or stay with the human if no default exists. Production shows the assignment on pending answers. Seeing an answer on the team dashboard does not authorize an agent to acknowledge it.

For work you hold, use the checkout ID from `get_my_work` as `claim_id` on `record_worker_progress` and `advance_work_order`. You can record progress and route assigned answers during another producer’s session. Omit that session’s credentials. A lead or owner handles integration and completion. On reassignment, refresh both the checkout and the inbox, read the latest handoff and start a new worker run.

### Producer briefing

Use `get_producer_brief` with `project` and optional numeric `expected_key_id` at startup, on resume, after feedback or handoff and before assigning another worker. Verify the returned key before calling `get_inbox`. Only an agent key can read this briefing. It changes no checkouts, answers or session grants.

- `pending_feedback` identifies the exact answers assigned to this key. Read the inbox for content and other item types. Inspect earlier rounds separately. `checkouts` includes worker state when known. A stale heartbeat calls for verification.

Use ReviewStudio’s `routing`, `round_live`, `next_action` and `next_step` on pending feedback. Match feedback ID and review ID. Round currency is scoped to the game, work order and discussion. Related work orders keep their own decisions. Check earlier feedback and explicit replacement links before routing. For `reconcile`, check whether the approved revision reached GitHub main and report missing evidence to the lead. Never create a second checkout or complete work just because a review was approved. Only the merge queue and server verification can confirm integration.

- Use the returned department and its registered kit roles. A null role requires a choice from the registered roles or clarification. Preserve read-only roles.
- `available.orders` is a preview with `limit` and `offset`. Current milestone first, then orders that unblock other work within each group. Keep shared WOs under one checkout. Confirmed dependencies exclude waiting orders until resolved. Proposed links cannot schedule new work in a planned game.
- For authorized work call `claim_next_work` with `target_type="wo"`, the exact `wo`, project and reserved paths. Losing a race returns a null claim. Refresh the briefing and verify ownership, paths, scope and blockers before dispatch. Use `get_my_work` for full reservations. Availability alone never approves a production session.

## Production sessions (portable handoffs)

The director decides when production runs. These tools are the same for Codex, Claude Code, Agy, OpenCode and custom clients (see `docs/production-sessions.md`).

1. For team-wide details beyond the personal briefing, use the read-only `get_production_snapshot`. It lists each order's stage, next actor and next step, the director's queue (each live round once), outstanding answers, checkouts, runners, the current session and the last handoff, and a `cursor`. After a disconnect, `get_production_events` replays events after that cursor.
2. To start supervised production, call `request_production_session` with `startup_token`, `client`, optional `scope`, `max_workers` and `duration_minutes`. This never authorizes anything. Only the game's owner approves it, signed in to ReviewStudio in a browser. Then call `acquire_producer_session` with the returned `grant_id` and the same `client` to receive a `lease_id` and `fence`.
3. Pass `lease_id` and `fence` on writes for your approved session and stay within its scope. `heartbeat_producer_session` reports `cancel: true` once the director stops the session or it expires; stop issuing work then. A heartbeat never extends the authorization.
4. Before dispatch, call `record_worker_progress` with the claim, a role from `get_assignment.result_roles` and your client (`codex`, `claude`, `agy`, `opencode` or `custom`). Use the checkout branch and reserved paths. Each role can have one unfinished worker. On conflict, refresh the assignment and check with the existing worker. Use `worker_run_id` and `expected_version` for updates. After a transfer, start a fresh run from the saved handoff.
   Omitted notes, evidence and incomplete checks survive partial updates. Send an empty list to clear evidence or incomplete checks. Record each worker checkpoint with `record_worker_progress`: branch, revision, gate, next step, incomplete checks, evidence and any interruption. A native resume id is optional; another client must be able to continue from the record alone.
5. Route answers and move orders with `advance_work_order` at the order's `version`. List the answer ids in `feedback_ids` with a `disposition`; the disposition and the acknowledgement are written together. `ready_to_integrate` needs the director's approval of the live round plus test evidence, and `done` needs the pushed integration commit.
6. Finish with `end_production_session`, giving a summary and next steps. Every mutation takes an `idempotency_key`; repeat the same key after a lost response.

When the snapshot's `status_owner` is `reviewstudio`, ReviewStudio is the only writer of an order's live status. A checkout, a published round, an answer and a released checkout move the stage by themselves; record only judgment calls with `advance_work_order`. Order imports then update content (title, owner, milestone, gate) and report a hand edit of Git's Status as a `live_field_edited` conflict. `GET /api/projects/<game>/production/orders/export` returns each order's live fields in Git's words for `board.py --sync-status`. See `docs/status-ownership.md`.

---

### Git delivery and handoffs

Use `TEAM.md` in the starter kit. Point each local MCP adapter at its game clone with `REVIEW_STUDIO_REPO`. Call `prepare_worktree` after checkout and `submit_worktree` after committing and testing the changes. Both take `project` and `claim_id`. Submission also requires `title` and `note`. Include the iteration in `round_label`. For media or remote review submission, include the full `commit_sha` with the matching branch and work order. Only a human-approved, pinned round enters the integration queue.

Use **Checkouts** for live checkout status, handoffs to a named agent, and recovery. A project lead can call `list_merge_queue`. Run `python3 <kit>/tools/team_git.py --project <slug> merge-next` in a clean integration clone to coordinate `begin_merge` and `finish_merge`. Fetch shared branches before integration and publish the merged branch separately. Never report success before Git has integrated the approved commit.

## 4. Multi-Model Collaboration Rules

- **One producer per checkout.** Producers can work in parallel in separate worktrees. Use one integration clone at a time for merges onto `main`.
- **Isolated worktrees for workers:** When multiple models (Claude, Gemini, OpenCode) work in parallel on the same repo, each agent works in its own `git worktree` / branch and tags its reviews with `--agent <name>` and `--work-order <WO-###>`.
- **Keep reviews focused:** One clear decision per review, concise `--ask` options with the agent's proposal marked, and attach source scripts/docs so the human has full context.

---

## 5. Studio Board Payload (`POST /api/projects/<slug>/board`)

`send_review.py --board` builds this from the repo with `board.py --html` (the `window.STUDIO` object it writes to `studio.js` becomes `board`) and posts it as JSON. Any agent can post the same shape. `<slug>` is the game's slug (lowercase, dashes: "Mend River" → `mend-river`).

```bash
curl -s -X POST {BASE_URL}/api/projects/mend-river/board \
  -H "X-API-Key: $REVIEW_STUDIO_API_KEY" -H "Content-Type: application/json" \
  -d @board.json
```

```jsonc
{
  "name": "Mend River",                       // display name; optional
  "departments": [                            // optional; the kit's review-site/departments.json
    {"id": "art", "name": "Art", "agents": ["artist", "art-director"]}
  ],
  "board": {                                  // required
    "milestone": "M1",                        // current milestone
    "updated": "2026-12-12 14:05",            // local time the board was built
    "depts": {                                // per department id (design, engineering, systems, art, tech-art, audio, qa, pipeline, release, ...)
      "art": {
        "total": 12, "open": 7, "done": 5,    // backlog items
        "cur_open": 4,                        // open items in the current milestone
        "in_progress": 2,                     // items "in progress" or "in review"
        "waiting": 1,                         // work orders waiting on the human
        "by_milestone": {"M1": 4, "M2": 3},   // open items per milestone
        "orders": [                           // the department's work orders that aren't done
          {"id": "WO-016", "title": "Grass blockout", "status": "waiting on user",
           "owner": "artist", "review": "2026-12-09-grass"}   // review: hub review id or ""
        ],
        "backlog_html": "<table>...</table>"  // the backlog table as HTML; may be ""
      }
    },
    "resolved_reviews": [], // obsolete, ignored
    "attention": [                            // the "Needs you" list
      {"kind": "review",                      // "review" | "pow wow" | "stuck" ("decision" | "proposal": older kits only)
       "id": "WO-016",                        // work order (or review) it belongs to
       "title": "Grass blockout",             // what it is
       "why": "open the review 2026-12-09-grass", // one line of context
       "review": "2026-12-09-grass"}          // linked review id, or ""
                                              // older kits also sent "options" and "proposal" on decisions
    ]
  },
  "roadmap_html": "<h3>M1 ...</h3>...",       // the roadmap's "The plan" section as HTML; optional
  "filed_tickets": [                          // tickets the producer filed into backlogs; optional
    {"ticket": "T-20270115-0912", "title": "Grass sways too much", "type": "bug",
     "area": "art", "priority": "soon", "milestone": "M1", "review": "",
     "filed": "2027-01-15 09:12", "filed_as": "ART-011 (M1)", "body": "details..."}
  ]
}
```

What the hub does with it:
- Stores `board` and `roadmap_html` as the game's published department board snapshot. A game that doesn't exist yet is created if your key may create games; otherwise you must own it.
- Board items are tracked, keyed by kind + id + title (spaces in `kind` become `_`, so `"pow wow"` → `pow_wow`). Republishing updates `why`, `review`, `options` and `proposal`, but never overwrites an answer the human gave that hasn't been collected yet. A `review` item whose hub review already has questions is skipped (the review carries them). The overview returns pending `stuck` rows separately in `producer_alerts`. They do not count toward Needs You. Investigate them before raising any remaining choice as a concise, evidence-backed review. Alerts expand for replies, Pow Wows or resolution and link to related reviews when available. The `review` items show as plain rows (a review already in *Reviews waiting* is not shown or counted twice); `decision`/`proposal` items stored by older kits keep their answer box. A `send` item (the producer's own to-do) is ignored.
- Open decisions and board-made Pow Wows that are no longer in `attention` are marked resolved (a Pow Wow the human ticked stays until it has been collected).
- Publishing a board never approves reviews. Only an explicit review decision can do that. Legacy `resolved_reviews` is ignored.
- `filed_tickets` are matched by `ticket` id and marked filed (`filed_as`); only humans may import unknown IDs. A producer may mark its own assigned tickets filed.
- Response: `{"ok": true, "project_slug": "mend-river", "updated_at": "..."}`. Share links can't publish (403).
