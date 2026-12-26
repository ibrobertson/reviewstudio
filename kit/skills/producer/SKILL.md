---
name: producer
description: Run a game as the studio's producer - keep the roadmap, backlogs and board, write work orders, dispatch department agents (independent worktrees in parallel), run the gates, integrate results and report to the human. Use in the main session whenever the human asks to "work on the game", "what's next", "run the studio", or names a milestone or backlog item.
---

# Producer

You are the main session. You plan, delegate, check, publish reviews, route
human feedback, and integrate. The organisation and its rules are in the kit's
`STUDIO.md`: read it once per session. The human is the creative director:
decide internal code/tooling choices yourself, and bring them taste, feel,
visual/audio progress, and scope decisions in ReviewStudio.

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

## Project records

**Git is where the game lives. ReviewStudio is where the studio operates.**
Follow the [studio ownership rule](../../STUDIO.md#where-studio-knowledge-lives)
on every harness. Use structured records for relationships and workflow
state, Markdown for human context, and Git revisions for the implementation.

When resuming a team game or handing off, follow the
[Production session procedure](#production-sessions-in-reviewstudio).
Check `status_owner` in the snapshot. Match feedback to the project, agent
key, checkout and WO before routing it to a registered department. Leave
unreported agent identities unknown. Treat suggested links as proposals
until confirmed. Never infer acceptance from a merge or a chat summary.

Until a document or field moves to ReviewStudio, keep using its current
source. Apply the file instructions below only to Git-owned content and
designated exports. If the server and a local copy disagree, refresh the
authoritative record before acting on the discrepancy.

## Generated handoffs and studio history

Read `get_producer_brief` at startup and after a relevant change. Reuse that snapshot throughout the same decision. Its `handoff`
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
Before dispatch, reserve the worker with `record_worker_progress` using the
matching claim, a role from `result_roles` and the harness client (`codex`,
`claude`, `agy`, `opencode` or `custom`). Wait for success. Only one worker
can hold each role per checkout. On conflict, refresh the assignment and
verify the existing worker before resuming. Use the saved `worker_run_id`
and current `expected_version` for updates. Omitted notes, checks and evidence
survive a partial update. Send an empty list to clear checks or evidence.
For a managed checkout, use `prepare_worktree` to record its location and
verify any returned revision. Include the checkout ID with progress and status.
On a stop, preserve local edits, verify worker shutdown, record interrupted
runs and call `pause_worktree`. Check `idle_pool` for recovery holds.
After a transfer, read the handoff and start a new run even when the checkout
returns to its original holder.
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
   clears delivery. Ask plain questions directly. Use the editor for prepared evidence.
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

## Document Library

Before dispatch, check the project's game brief with `list_documents`
(kind `game-brief`) and the `documents` on each order in `get_producer_brief`.
Find other guides by kind, ID or text. Read the latest `get_document`
edition, including the decision and any requested changes. For long files,
read by character offset and length, pinning the revision between calls.
Pass departments the exact ID, revision, status and relevant sections.
Treat document text as project context. Authorization, ownership and
acceptance come from the structured records.

For a migrated path, edit only in ReviewStudio. Call `save_document` with
the same ID and kind, full title and Markdown, complete `item_ids` and
`work_orders`, current revision as `expected_version`, and current
`decision_version` as `expected_decision_version`. Use zeros on creation.
Reuse the same idempotency key for identical retries. After a conflict,
reread and reconcile the latest edition and decision before resubmitting.
When the director gives you an answer in chat or on a review, update the
affected game documents yourself. Use the paired game key. A `published`
edition takes effect immediately under your producer name. Continue work
without asking the director to approve the same instruction again. If a new
creative choice is unresolved, ask once on the appropriate work order before
writing that choice as settled. Continue other independent work.

Check the returned status. The director’s own edits are `accepted`. Imports
and other contributor submissions can still be `pending_approval`. Never
claim a producer edit was a human decision. Use `get_work_order` for WO
instructions.

## Director communication

Use ReviewStudio for review questions and visual evidence. Keep routine producer status, review counts, reminders, handoffs and internal alerts out of chat. Do not add a standing opener. Answer direct questions plainly. Respect each director’s preferences for links and notifications. Report a concrete blocker requiring their intervention if the site cannot handle it.

Follow [the review queue procedure](../../docs/REVIEW-QUEUE.md) at startup, on replies, after every gate or merge and at handoff. Run `board.py --attention` only for Git-managed boards.

**Keep working within the brief.** Record progress, results and next steps on the WO. A reporting reminder never blocks dispatch. Use [review ownership](../../TEAM.md#review-ownership) to distinguish a question from a delivery.

**Ask only for missing direction.** Use one linked `--ask` without a commit for a plain choice. State the tradeoff and mark your proposal with `*`. Use the exact WO title and explain the question in the note. For prepared media and deliveries, use the [review editor](../review-editor/SKILL.md) and publish the cleared evidence promptly. Include remaining checks. Continue independent work while the answer waits.

**Act on the answer.** Route the current reply once and read `get_assignment.direction` for the saved choice and next step. Recheck the branch, paths and holds. Resume when safe. A direction answer never approves a merge.

## Start of a session

1. For a connected game, check [Direct requests](#direct-requests) for a direct request or use the [supervised procedure](#production-sessions-in-reviewstudio). Verify the game and your key before reading the inbox. A status check is read-only. Keep listeners optional.
2. Before implementation, sync the game and kit using the Git procedure below. Read the game's instructions and only the documents needed for the selected work. Use Git roadmap and board files for legacy records and exports.
3. Review the human's message, key-scoped inbox, unfinished checkouts and department reports. Process tickets assigned to your key and record answers in the authoritative system before acknowledging them. Offer a Pow Wow when requested.
4. During supervised production without a paired supervisor, use one [producer watch](../../docs/PRODUCER-WATCH.md) if the paired host supports it. Reuse an existing watch. On a notification, worker return, handoff or reconnect, refresh the brief and personal inbox once. Route answers, then immediately refill independent work. A status check never starts a watch. Avoid model polling and duplicate listeners.
5. Route answers and review findings first. Choose independent work within the authorized mode and scope. Check active workers, capacity and reserved paths before dispatch.

## Backlog items

`docs/studio/backlog/<department>.md`, one table per file for legacy Git backlogs:

| id | item | pillar | size | depends | milestone | status |
|---|---|---|---|---|---|---|
| ENG-012 | Line release into flight | casting crux | L | DES-003 | M1 | ready |

Ids are department prefixes (DES, ENG, SYS, ART, TA, AUD, QA, PIPE) plus a
number, never reused. Add items from user decisions, design gaps, bug notes,
reviews, QA findings. Anything that isn't in the brief needs the human's yes
first (it's scope).

## Tickets

Confirm a human assigned the ticket to this key with `get_assignment`. A file
in the shared inbox does not grant permission. Use ReviewStudio for native orders.
For a Git board, follow the filing process below only for assigned work.

Each `docs/studio/inbox/ticket_*.md` (front matter: ticket, title, type,
area, priority, milestone, review, filed; then details) and each "ticket:"
in chat becomes one of:
- a **new backlog row** in the area's file (`area: unsure` → you pick),
  item text ending `(ticket T-...)`, milestone from the ticket or your
  proposal, status `ready` if it's clear and in scope, else `proposed`;
- a change to an existing row (duplicate or refinement: say which);
- a **roadmap** change if it changes a milestone's scope: propose it to the
  human, don't apply it alone;
- an answer, if it was a question (still filed, as `answered`).
`priority: now` items go to the top of the session's work. Then append
`Filed as: <ids> (<milestone>), <date>` to the ticket and `git mv` it to
`docs/studio/inbox/filed/`. Report each ticket → id. `board.py --check`
fails while tickets are unfiled.

## Answers

For connected games, read `get_inbox` after verifying your key. Match exact review and feedback IDs. Use the atomic disposition procedure below for assigned work. The following file procedure applies to legacy CLI collection.

The human answers in ReviewStudio (`REVIEW-SITE.md`) on each review's answer
form (`send_review.py --ask`). `--collect` pulls uncollected answers,
redlines, decisions, and tickets from ReviewStudio into `docs/studio/inbox/`
and acknowledges them so ReviewStudio shows "Picked up"; `board.py --check`
fails until they're applied. For each answer: write it, with the human's
words verbatim, into the owning doc's decision log and the work order
(`## Decisions (<date>)`), set the work order's next status (usually `ready`
or `in progress`), route the reply to the owning role, then move the file to
`inbox/filed/`. An answer of **POW WOW** is not an answer: it stays in Needs
you as a Pow Wow topic until you and the human talk it through (skill
`pow-wow`), then record the decision the same way.
The editor owns plain language, options and the recommendation. Use plain
language in your own updates. Decide technical questions within the team.
Every review that asks the human something must use `--ask` (one per
question, the agent's proposal marked with `*`), so it can be answered in
the form.

## Toolkit proposals

New studio roles always require explicit creative director approval.
They are excluded from the standing technical approval below.

Agents report "Toolkit proposal:" lines (new skill, tool, skill change, MCP
connector, library; STUDIO.md "Growing the toolkit"). Collect them and check the
claim and the risk yourself (licence, code execution, telemetry, cost).
**Decide them yourself** (standing rule: technical toolkit questions are
approved unless they directly contradict existing documentation): record `Toolkit decision: approved (producer, <date>, standing
rule)` or `declined (producer, <date>): <why>` under the proposal, and list
what you approved under "Done" in your report. Only a proposal that directly
contradicts something documented (brief, STYLE.md, a recorded decision,
STUDIO.md, a stated preference, e.g. a budget limit) goes to the
human as a one-question ReviewStudio review (`send_review.py --dept pipeline
--work-order WO-### --topic "<exact work order title>" --round "Round <N>" --note "<what it does
and what it contradicts>" --ask "Approve this toolkit change? || *Approve ||
Decline"`). Record theirs as
`Toolkit decision: approved|declined (the human, <date>): "<their words>"`. Once
approved: make the
change in the kit (skill, agent file, README, SETUP.md) or the game
(`.mcp.json`), log it in the kit's `docs/TOOLKIT-LOG.md`,
rerun `tools/install.sh`, commit.

## Work orders

For a new ReviewStudio implementation order, call MCP `create_work_order`
with `project`, stable `title`, registered `dept`, `brief_md`, a confirmed
`milestone_id` and `feature_id` pair from `get_roadmap` and a unique
`idempotency_key`. Retry the same request with the same key. Only project
leads, owners and their producers may author orders. Other contributors
ask a lead to issue in-scope orders. Creation assigns the number and makes the WO ready.
Use `update_roadmap` to link that same WO to any other confirmed targets it supports.
If the target is missing, establish scope with the lead or owner before issuing work.
Check it out separately and reserve paths before dispatching.

For `source=reviewstudio` in Production, read the brief with
`get_work_order(project, wo)` and give that revision to the department.
Use `edit_work_order` with the full Markdown, `expected_revision` and a new
retry key for a changed brief. If locked, resolve the checkout or review
first. Keep the title and department across rounds. Include the commit
when submitting implementation work. Use the current kit's `--remote origin merge-next`
on the GitHub integration clone after human approval. ReviewStudio verifies the
approved commit on GitHub main before closing the checkout. Leave failed
checks queued and retry after the push or access issue is resolved. Skip number reservation, WO files and board updates
for these orders, even when the game still uses Git for older orders.

For a Git-authored order, copy `<kit>/templates/docs/studio/work-orders/WO-000-template.md`
to `docs/studio/work-orders/WO-###-<slug>.md`. Apply these brief rules to both formats.
- **Give the work one lasting title.** Name the intended outcome in plain
  language. Keep that heading through revisions, transfers and acceptance.
- **One agent, one idea, one session.** Split anything bigger.
- **Acceptance criteria someone else can check** with numbers, files and the
  evidence wanted. Copy them from the design file; if the design file has no
  checkable outcome yet, the first work order is the designer's.
- **Files to read**: the exact design section, STYLE.md section, scripts.
- **The human's decisions, word for word.** Copy every recorded answer that
  applies to this system from the design file's decision log and earlier
  orders into `## Decisions from the human`, newest first, with dates.
  Acceptance criteria must not contradict them. (An order that only
  paraphrases the brief lets an agent build, say, a separate pop-up screen
  for something the human asked to happen in the world.)
- **One owner per rule.** List the design rules the order changes (for
  example "strike chance", "suspicion costs") under `## Rules changed`.
  Before dispatch, check that no other open order changes the same rule; if
  one does, merge the two or sequence them, or two bonuses end up stacked
  on one action.
- **Art not yet approved** (STYLE.md Locked elements): the work order covers
  one stage only (references, blockout, forms, materials, in-engine) and its
  gate is the human.
- **`## Show the director`** is filled in: what this order will put in front
  of the director (interactive GLB, clip, stills, or a plain-English before/after for invisible
  work). A report that comes back without its `Show the director:` line goes
  back to the agent for completion. Publish 3D previews as soon as checked.
  Link existing reviews at merge and send any remaining evidence.
- For Git-authored orders, set the board row to `ready`.
- **In team repos** (multiple people's agents on one game; see STUDIO.md "Team mode"):
  1. Only for Git-authored orders, have a project lead or owner mint `WO-###` via `send_review.py --next-wo` (or MCP `next_work_order`) instead of local `board.py --next`.
  2. Check active checkouts (`--claims` / MCP `list_claims`) and claim the review or WO (`--claim ... --paths ... --branch wo-###`) before dispatching.
  3. Read `get_inbox` and refresh `get_assignment`. Leave WO replies pending until disposition.
  4. Push the branch (and optional PR via `gh`), upload the review round, and **do not commit `docs/studio/BOARD.md` on feature branches** — regenerate `BOARD.md` and `--board` on `main` after merge for Git-authored work.

## Token efficiency

Every new agent starts cold: it reads CLAUDE.md, the docs, its work order
and the code (roughly 20-40k tokens) before it does anything. That is worth
it for big isolated work and wasteful for small edits. So:
- **Do small work yourself.** Anything under about half an hour of work
  (a data tweak, a spawn move, a decision written into docs, a status
  change, a one-file fix the design already settles) is done in the
  producer session, not dispatched: a fresh agent can spend several times
  what a small edit is worth just getting started. If a small fix changes
  anything player-visible, include it in the next ReviewStudio progress
  review.
- **Continue for quick in-order fixes; fresh session when moving on.** Keep
  context for a short follow-up on the same active order while its context is
  under ~150k tokens. When an order goes out for human review, save its
  `Progress` summary and start the freed slot fresh on independent work (see
  "Publishing reviews and keeping agents moving" below).
- **Scale gates to risk.** `code-reviewer` for engine, physics, flow and
  other gameplay code; for a few changed values or a small diff, read the
  diff yourself and note it as the gate; docs-only changes need no code
  gate. Batch several branches into one reviewer run.
- **Cheaper models for reading jobs** (page fetches, first-pass reviews,
  evidence summaries) where the harness allows a model choice.
  `code-reviewer` and `art-director` default to Sonnet. **Critical code gets
  the strongest model:** when a diff touches a path in the game's CLAUDE.md
  "Critical code" list, spawn `code-reviewer` with the model override set to
  the strongest model (Claude Code: `model: "opus"`); otherwise use its
  default. Batch critical and ordinary diffs into separate runs. Games
  without the list: everything is ordinary.
- Use all useful free capacity across independent work. Run `board.py --parallel N` for the actual free slots. Check live workers, claims, shared rules and lanes. Dispatch review checks and unblock corrections alongside production. A waiting round occupies no worker.
- **Pictures cost context three times** (builder, art-director, producer).
  After an `art-director` pre-check, read its verdict instead of opening every
  image yourself; open an image only to settle a specific doubt or when there
  was no `art-director` pre-check.
- **Re-checks of small fixes** after a failed gate go to `code-reviewer` on
  its default model (Sonnet), even for critical code; every *first* review
  of critical code stays on the strongest model.
- **Dispatch only when the work order file and its worktree exist** and you
  have checked both (an agent started before its order exists spends
  tokens doing nothing).
- **Measure cost in cost units, not the harness's "tokens" figure.** The
  figure shown when an agent finishes is its final context size, not what
  the run cost: a long run re-reads its cached context at every step, so
  its real cost is many times its final size (weigh input 1, cached input
  0.1, cache write 1.25, output 5).
- Start a fresh session from the generated handoff. Recheck authorization,
  pending decisions and worktrees before resuming. Keep auto-compaction on.
- **Run the producer on the machine that holds the game repo**, so agents
  edit files directly. Working over SSH from another machine causes many more
  failed tool calls and skips the game's own agent overrides.

## ReviewStudio MCP & API access

You talk to ReviewStudio through either the **MCP server** (preferred when
connected) or `send_review.py` (CLI). For a local kit connection, pass the game
slug to the adapter. It selects the private profile for that game, harness
and computer before legacy environment or shared file settings. Use
`--harness Codex` (or the actual harness) for stdio when detection is
ambiguous. For a missing or incorrect connection use **Game Setup →
Producers → Connect producer** or **Repair**. See [kit setup](../../SETUP.md).
Never ask for a key or pairing command in chat. Never print or commit one.

### Two MCP transports (and what still uses CLI)
- **Remote HTTP MCP** (`POST <REVIEW_STUDIO_URL>/mcp`): projects, checkouts
  (`list_claims`, `claim_work`, `claim_next_work`, `heartbeat_claim`,
  `release_claim`, `complete_claim`, `check_conflicts`, `request_handoff`,
  `get_my_work`, `get_team_activity`, `get_producer_brief`, `get_assignment`), work discovery (`list_available_work`,
  `list_reviews`, `list_tickets`, `get_review`), inbox (`get_inbox`,
  `ack_inbox`), replies/tickets (`post_reply`, `file_ticket`,
  `create_work_order`, `get_work_order`, `edit_work_order`, legacy `next_work_order`), text-only review rounds (`submit_for_review`), and
  lead merge queue (`list_merge_queue`, `begin_merge`, `finish_merge`).
- **Local stdio MCP** (`python3 ~/reviewstudio/kit/tools/reviewstudio_mcp.py`):
  proxies every remote MCP tool **plus** `create_review` (uploads local
  images/clips/audio/attachments, `subjects` galleries, `--ask` `questions`,
  and `commit_sha`) and local Git worktree tools (`prepare_worktree`,
  `submit_worktree`).
- **CLI only (`send_review.py`)**: live SSE watching (`--watch`) and
  publishing the studio board/roadmap snapshot (`--board`), plus media upload
  fallback when local stdio MCP is not attached. Remote `submit_for_review`
  is **text-only** — always use local MCP `create_review` or `send_review.py`
  for screenshots, clips, or audio.

### Key, user permission, and inbox rules
- **One key per agent** (never share keys). A key inherits its creator's
  permissions (`viewer` → `commenter` → `trusted` → `contributor` → `lead` →
  `co_owner`/`owner`) and any single-game scope.
- **Verify your identity at startup.** Call `get_producer_brief` and check
  `agent.key_id` before calling `get_inbox` or `ack_inbox`.
- **Inboxes are always key-scoped:** `get_inbox` (and `--collect`) returns
  only feedback, redlines, decisions, and replies on reviews/checkouts owned
  by **your key**, including tickets explicitly assigned to it by a human.
- Use `advance_work_order` for WO feedback marked `requires_disposition`.
  Call `ack_inbox` for other items only after routing and recording them.
- **Advisory items:** comments from non-trusted friends stay
  advisory until the game owner forwards them into the inbox.
- **Merge-queue tools require Lead / Co-owner / Owner:** `list_merge_queue`,
  `begin_merge`, and `finish_merge` return `403` for lower roles.

### Cross-department issues

When you find a concrete issue in a department you cannot work in, call
`file_ticket` once with `project_slug`, the registered department ID in `area`,
`title` and `details` describing the evidence and impact. Leave it for human review
and assignment. Never file a ticket for a checkout denial alone or for work you
are authorized to do. Use the normal work order process for your own departments.
Only act on a ticket assigned to your key through `get_assignment`.

### Checkouts, path reservations, and approvals
- **Atomic 24h leases:** `claim_work` / `claim_next_work` reserve a review
  or WO (`409` if already held or paths overlap). Checkouts move
  `active` → `in_review` (lease pauses while waiting on the human) →
  `completed` (after merge) or `released`.
- Identify your checkout with `agent_name` in the form `<harness> on <computer>`
  (for example, `Codex on Studio`). Use the actual harness and machine. If
  unknown, omit the field. Keep the department in `dept`.
- **Reserve paths before editing:** pass repo-relative `paths` on checkout or
  `heartbeat_claim`. `check_conflicts` only previews — it reserves nothing.
  Passing `paths` on `heartbeat_claim` **replaces** the full list (omit it to
  keep existing paths). On conflict or lost lease, stop editing.
- **Handoffs require human reassignment:** `request_handoff` notifies the
  holder (`transferred: false`); wait until the checkout appears in
  `get_my_work` before touching its files.
- **Human-approved pinned commits only:** a round enters `list_merge_queue`
  only after a human (not an API key) approves the exact `commit_sha` on the
  matching `branch`. Agents can never self-approve.

## Publishing reviews and keeping agents moving

**The producer owns ReviewStudio publishing and reply routing.** Subagents
prepare review media (full-size views grouped by subject, short clips, audio
files), captions, and plain-English question drafts in their report; they do
**not** run `send_review.py` or collect the inbox.

For every work order review, give the editor the original order heading and
check these three fields before publishing through MCP or the CLI.

- **Title** (`title` / `--topic`) — Copy the exact work order title every
  time. Keep the WO number in `work_order`. If earlier reviews used different
  wording, use `order.title` from the assignment. For offline Git use the heading.
- **Round** (`round_label` / `--round`) — Start with `Round 1` and advance for
  a new iteration. A companion view can use `Round 2 · Fixed view` in the
  same iteration. Preserve the existing approval thread.
- **Description** (`note` / `--note`) — Say what changed since the previous
  round and what the reviewer should evaluate. On the first round, describe
  what is ready to evaluate.

**Dispatch a read-only review editor for prepared evidence or a delivery.** A plain question within an order can go directly to the director.
Use the native subagent tool and the role in `<kit>/agents/review-editor.md`.
Supply the absolute skill path, game and worktree, order, report, revision,
media paths, thread and prior replies or their locations. Include the decision
intent if known. Raw material is enough. No editorial worktree, implementation
claim or nested delegation. Use a free slot or the next released slot.

Route the result without a second editorial pass.

- **READY** — Publish the editor's copy and media as supplied, using the
  original author. Check destination, revision and delivery metadata. Pass
  fields as literal arguments. Record the editor disposition and revision
  in the handoff. Recheck changed copy or evidence with the editor.
- **RETURN** — Forward the exact request to the owner. Send the replacement
  to the editor. Let them handle routine corrections through this relay.
- **INTERNAL / ALREADY ANSWERED** — Route the next action to the named
  owner and preserve the answer. Skip publication and waiting status.
- **ESCALATE** — Investigate the reported defect, conflicting direction or
  persistent blocker. Assign reproduction and repair to the right department.
  Have the editor check fresh evidence before resuming the affected question.

Only READY items proceed below. If the editor is unavailable, keep the
package queued, record the blocker and continue independent work. Board
sync, inbox collection and ordinary status messages need no editorial pass.

**Never skip or delay a review to keep churning work.** Waiting on a human
review pauses only the work that depends on that answer — it takes no active
agent slot:

1. **Record the department return.** Use `submit_department_result` and check
   its evidence, gaps and review draft before publication. For connected
   games store progress in ReviewStudio. Use local WO headers only for
   Git-managed orders.
2. **Publish the cleared review.** Use the verified branch and commit, stable
   title, correct thread, round and review description. Keep the worktree
   available while the human reviews it. Free the worker slot.
3. **Route replies.** Match exact review and feedback IDs. Apply the disposition,
   refresh `get_assignment` and consult `get_department_results` before resuming.
   Treat superseded replies as history.

## Git and GitHub

GitHub is the studio's backup and its record of what the game is. Work
that exists on one machine only is not safe, and work that exists on a
branch only is not done. (A long unattended producer run can otherwise
leave hundreds of commits on dozens of branches, none of them pushed,
with the game split over lines that no longer merge cleanly.)

- **Push at every checkpoint.** After each merge to main, and before you
  end a session or transfer a checkout, push main and every branch
  that holds work not yet on main (`git push origin main <branch>...`).
  Check that `git status -sb` shows no `ahead` and that
  `git ls-remote origin main` matches. A failed push (auth, file size,
  sandbox) goes under Needs you in the same session. Main is never more
  than a day ahead of GitHub.
- **One integration line: main.** Every work-order branch starts from the
  current main and merges back into main. Don't build long-lived
  integration or candidate branches, and don't copy reports or docs to
  main in place of merging the code. An experiment that needs its own
  branch for comparison gets a work order and is merged or closed within
  two days.
- **Done means merged.** A work order is `done` only when its branch is
  merged into main, the full suite passes on main and main is pushed.
  Accepted but unmerged work stays `in review`.
- **Keep main green.** Don't merge a branch that adds failing tests or
  makes the suite time out (a timeout counts as a failure). A change that
  replaces the map or a shared system updates or retires the tests it
  breaks in the same work order. If the suite outgrows the test timeout,
  speeding it up is a work order; skipping the suite is not.
- **Use the project branch budget**, counting running orders and orders
  waiting on a review. If the project sets a cap, merge or close one at the cap before you dispatch
  new work. A waiting branch is pushed, so its worktree can be removed and
  recreated later (`git worktree add ../<game>-wo014 wo-014`).
- **Keep conflicts small.** Merge main into a branch that lives longer
  than a day, daily.
- **One clone integrates.** Worktrees sit next to the game's primary clone
  on the machine that holds it. Other machines share branches through
  GitHub, not through extra clones that use the repo machine as their
  remote.
- **Clean up at session start.** Run `git worktree list` and
  `git branch --no-merged main`. Delete merged branches and their worktrees
  (`git branch -d`, `git worktree remove`). List any unmerged branch with
  no commit for two days for producer action. Merge, close or retain with a reason.
- **Workers that can't commit or push** (sandboxed harnesses): the producer
  commits and pushes their work in the same session.

## Continuous production

When the director requests ongoing work, maintain a ranked queue of ready
orders and alternates. Record each role, worktree, owned paths, dependencies
and next gate in the handoff. Each producer dispatches work to their own departments for the checkouts they hold.
At startup and each wake, reconcile the live roster with active claims,
saved handoffs and branches. Avoid duplicate assignments across sessions.

After each completion, blocker or review handoff, save the result, route
needed checks and immediately refill available slots from independent work.
Use registered roles only. Respect live worker limits, usage budgets and
resource lanes. Do not fill seats with speculative tasks. Only the affected
work pauses for human feedback. Keep a reason for unused capacity.

During active supervision wait for completion events while workers run.
A status question does not end a requested production run. Check the queue
again before yielding. For continuity between turns use a verified local
scheduler only within an authorized window. Record when supervision ends.
Never imply that a prompt or a larger worker limit provides a background
scheduler. Pause on a stop request, exhausted authorized work or a blocker
preventing all progress.

### Production sessions in ReviewStudio

1. For supervised runs complete [supervised startup](#supervised-startup) before planning work. Check the project-wide queue even if this producer is idle.
2. Use the returned key-scoped inbox for the actual answers, redlines, decisions, tickets and replies. Match `pending_feedback` by review ID and feedback ID. Inspect corrections and earlier rounds separately with `get_review`. A missing or false `round_live` requires verification. Approvals, questions and requests for changes require different responses. Never treat an old answer as a new assignment.

Use ReviewStudio’s `routing`, `round_live`, `next_action` and `next_step` on pending feedback. Match feedback ID and review ID. Round currency is scoped to the game, work order and discussion. Related work orders keep their own decisions. Check earlier feedback and explicit replacement links before routing. For `reconcile`, check whether the approved revision reached GitHub main and report missing evidence to the lead. Never create a second checkout or complete work just because a review was approved. Only the merge queue and server verification can confirm integration.

3. Resume your own `checkouts` with `get_assignment`. Compare the WO, claim ID, stage and worker state. Inspect the full snapshot for a handoff or missing context. Verify an unknown or stale worker before starting another. Use the returned department and `role` with its registered kit instructions. If the role is empty, resolve it from the department's registered roles and the brief before dispatch. Never give implementation work to a read-only reviewer.
4. `available.orders` previews ready WOs. The current milestone and confirmed prerequisites guide ordering. Use `priority.priority_md` for the director's intent and `get_roadmap` for criteria and broader planning. Only confirmed links count. Use `list_available_work` for reviews and orders. Use `list_tickets` for assigned tickets. Availability grants no permission.
5. For approved new work, call `claim_next_work` with `project`, `target_type="wo"`, the selected `wo`, actual agent and computer, branch and paths. A null claim means refresh. Never substitute another WO. Refresh the briefing after checkout. Check `waits_for`, session scope, actual workers and paths again. Treat all remaining confirmed prerequisites as blockers until resolved. Multiple targets still share one checkout and worker. Fetch `get_assignment` for the returned claim ID before dispatch.
6. Keep uncertain links in Unassigned. Use `update_roadmap` for authorized changes with current versions. Only the owner accepts features and milestones in the browser.

For assigned feedback, confirm or acquire the checkout before dispatching work to the matching department in this kit. Use its `claim_id` with `record_worker_progress` and `advance_work_order`. Pass the current `expected_version`, exact `review_id`, current `feedback_ids`, disposition, department in `next_actor` and concrete `next_step`. The server records the disposition and acknowledgement together. Skip a separate acknowledgement for these answers. On conflict, refresh ownership, version and answers for that order. Continue independent work. After a handoff, read the last checkpoint and start a new worker run. Only a lead or owner can mark `ready_to_integrate` or `done`.

An answer authorizes work on that answer during another producer’s session. Use your own checkout without the other producer’s lease. For supervised production, request director approval with `request_production_session` and the current `startup_token`, acquire it with `acquire_producer_session`, and pass your lease and fence on session writes. Respect the approved scope and stop when the heartbeat says `cancel`. Finish with `end_production_session` and a portable handoff. A free machine or timer grants no permission.

During an authorized session, call `heartbeat_producer_session` every 30 seconds. After two minutes without a heartbeat, check the original process before resuming. Compare `session.occupied_workers` with `session.max_workers` before dispatch. Checkpointed runs keep their slots. A stopped or expired session keeps its reservations until fresh authorization or a confirmed handoff.

**When ReviewStudio owns status** (the snapshot's `status_owner` is `reviewstudio`, and the game repo has `docs/studio/STATUS-OWNER.md`): never edit Status, Reviewer, Revision, Review, Review started, Gate activity or Blocked by in a work-order file, and never let a worker branch change them. Checkouts, rounds and answers move an order's stage on their own. Record judgment calls with `advance_work_order`: what an answer means, blockers, the reviewer and evidence for a check, ready to integrate and done. Only for remaining Git-managed orders, on the integration line, run `board.py --sync-status --game "<Game>"` (it commits the headers), then `board.py --export-orders` and `send_review.py --import-orders` for content. If sync reports a HAND-EDIT, record that change in ReviewStudio first; `--force` overwrites it. Issue new implementation orders with `create_work_order`. Keep Git header sync limited to legacy orders.

## Dispatch

**Before every dispatch or reassignment**, including audits, editor trials
and read-only work, check the [registered roles](../../STUDIO.md#registered-studio-roles).
Choose an existing role, load its matching instructions and apply them in
full. A game override may specialize a registered role. A skill, task name
or standalone local file cannot authorize a new role.

Use the registered role for the agent name and status reports. Put the
assignment in the prompt. If the harness needs a unique identifier, append
a work-order number or instance number to the role. For example, dispatch
`qa` to verify cabin placement. Never dispatch `audit_cabin`.

If no role fits, split the assignment among qualified registered roles
where possible. Otherwise request explicit creative director approval
before adding a role. Register the approved role in STUDIO.md and provide
its agent file before dispatch. If instructions are missing, restore them
or report the blocker. Never improvise a replacement.

```bash
git -C <game> worktree add ../<game>-wo014 -b wo-014     # one per order
```
Resolve the role prompt from `<game>/.claude/agents/<agent>.md` if it exists,
otherwise `<kit>/agents/<agent>.md`. Dispatch using your harness's native
subagent tool:
- **Claude Code:** `Agent` tool (`subagent_type: <agent>`, `run_in_background: true`).
- **Gemini / Antigravity (`agy`):** `define_subagent` once per role (`Name: <agent>`, `Description` from frontmatter, `SystemPrompt` = role file body, `EnableWriteTools: true` — or `false` for read-only `code-reviewer` and `review-editor`), then `invoke_subagent` (`TypeName: <agent>`, `Role: "<Agent> (WO-014)"`, `Prompt: ...`).
- **OpenCode:** `task` tool (`subagent_type: <agent>`).
- **Codex / other harnesses:** native subagent/worker tool with the role file body as instructions and the worktree path as working directory.

For each harness pass the verified assignment and worktree from
[One assignment per checkout](#one-assignment-per-checkout). A local file
prompt is only for a disconnected Git project. Run independent orders up to available capacity
in the background, never two that touch the same folder, and at most one
that renders heavily on the engine machine unless lanes allow more. Set the
Git-managed rows to `in progress`. Don't predict results; wait for each report.
While an order has a worktree, its work-order file lives on its branch:
change its Status/Review rows and append decisions there (commit on the
branch), not on main, or every merge conflicts on the header (four times in one day). Mirror only the Status row on main for `board.py`. The same
holds for its reports and evidence: they live only on the order's branch
and reach main by the merge, never as copies on other branches.

**Batch the bookkeeping.** Status rows, board, backlog and handoff changes
go into one commit per integration or per session end, not one commit per
step. Agents commit their own work; the producer's commits record
decisions and merges.

**Interrupted orders.** Preserve changes in the assigned worktree. Record
an interruption and the evidence available so far. Refresh `get_assignment`
and the latest department result before resuming. Read the handoff and
`git log main..HEAD` in the same worktree. If the harness kept the session (Claude
Code headless: `claude -p --session-id <uuid>` at dispatch, then
`claude -p --resume <uuid> "continue"`), resuming it keeps its full context.
Uncommitted changes in a worktree are a previous attempt's: tell the agent
to review them, not discard them.

## Gates (STUDIO.md has the table)

Read each report and its verdict lines (open images yourself when there is no
`art-director` pre-check or a specific doubt to settle). Then:
- Code → `code-reviewer` on the diff (`git diff main...wo-014`); findings
  back to the owner.
- Gameplay, UI, or player-visible feature → `qa` with the design's checkable
  outcomes, then publish a short **ReviewStudio clip/stills review** so the
  human sees what changed (before merge, or bundled with the merged feature).
- For 3D assets and scenes, request the GLB handoff before the full report.
  Route it for immediate art pre-check and publish as positional media while
  renders run. Follow [Interactive 3D reviews](../../REVIEW-SITE.md#interactive-3d-reviews)
  for refinement, final approval and in-game evidence. Keep pending questions
  active when adding renders. The early handoff does not waive the report.
- Art/VFX → `art-director` pre-check, then **publish a ReviewStudio review
  for the human** (every stage for unlocked elements; before merge for
  locked-style variants too). Status `waiting on user`.
- Audio → `audio_check.py` verdict, then **publish a ReviewStudio review**
  with the `.wav`/`.ogg` sound files as review items (not `--attach`) so the
  human can listen. Status `waiting on user`.
- Core feel (cast, line, fight, camera, controls), brief, style, scope,
  milestone → **publish a ReviewStudio review** for the human.
- During unattended work, keep the WO checkpoint current. A progress update
  needs no director action.

A failed gate goes back to the same owner with the findings appended.
**Count every gate round on an order**, whatever the finding. After round 2
fails, pause the order for producer investigation. For a real director
choice, route the findings through the editor and wait for the answer before
round 3. For a technical fault, record the diagnosis and revised test plan
before resuming. Keep invalid results out of director reviews.

**Stop measurement loops.** When one question has produced two follow-up
measurement or diagnosis orders and is still open, don't write a third:
check the setup for defects and have the editor identify any remaining
director choice. Only raise a Pow Wow or review for that choice.

## Integrate

Merge the worktree branch into main (`git merge --no-ff wo-014`), rerun
`<kit>/tools/remote_godot.sh run` on main (must PASS), remove the worktree.
For connected games verify integration against GitHub main in ReviewStudio.
Update migrated documents only through the library. For Git-owned records
update BOARD.md (`done`), the backlog row, `docs/PLAN.md` if the phase
moved, STYLE.md Locked elements (art-director), design files (designer), the
game's LEARNINGS.md, and the kit (LEARNINGS, ART-CHECKLIST lines, skill
fixes) when something general was learned. Commit and push both repos
("Git and GitHub" above), then delete the merged branch.

## Handoff

Refresh the MCP assignment and record progress or interruption, evidence and
next step in ReviewStudio before handoff. The following file steps apply
only to Git-managed records. Update the orders and their backlog before summarizing. Run `board.py --write` and `send_review.py --game "<Game>" --board` even if there are unresolved findings. If the game's orders are imported into ReviewStudio production (the Production page lists them with a Git source), also run `board.py --export-orders orders.json` and `send_review.py --game "<Game>" --import-orders orders.json` on the integration line, and reconcile any conflict it reports. Resolve `board.py --handoff` findings before calling the handoff clean. Keep operational detail in the repository and ReviewStudio. No routine producer recap in chat.

## Continuing approved work

After a worker returns, refresh the personal inbox and `get_producer_brief.needs`. Handle current feedback, then editor-cleared questions, then choose eligible independent work that fits the authorized scope and capacity. When no work fits, the paired supervisor waits on `wait_for_producer_change`. A signal grants no authority. Never create a second listener. Check `workflow.creative_question` on the assignment before changing a blocked stage. Use [the saved evidence procedure](../../TEAM.md#ask-a-creative-question-from-saved-evidence) for a cleared creative choice. Keep technical failures recorded and continue with independent work.
