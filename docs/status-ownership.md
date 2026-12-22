# One writer per field: moving live status out of Git

Plan · ReviewStudio · December 20, 2026 · Amends docs/production-sessions.md

## The problem

Two records describe each work order. Git's order headers hold its status, reviewer, revision, review round and blockers. ReviewStudio holds the live checkouts, answers, review rounds and worker progress. Both are written to, at different moments, by different people and agents. Every recent disagreement comes from one being updated before the other:

- The producer collects answers in ReviewStudio, then edits the order headers in a later commit. In between, the board says "waiting on user" and the audit sends answered questions back to the director (WO-383 to 387 on December 20).
- Worker branches carry their own copy of the headers, so a merge can overwrite newer status on main ("merged branch status differs", stale round links).
- Status lines are edited by hand and forgotten (the December 20 audit at `71eb9b61` changed no headers).
- Checkouts start in ReviewStudio minutes before Git hears about them, so Git says "ready" while work is under way.

Git is good for the content of the work and bad for status that changes by the minute. The fix is to give every field one owner.

## Field ownership

This table describes the current split for games with `status_owner=reviewstudio`.
Games with `status_owner=git` still author order status in Git. ReviewStudio
records checkouts, review rounds and replies in either mode. Switching the
status owner does not migrate the brief, roadmap or work order content.
Follow the [studio ownership rule](../kit/STUDIO.md#where-studio-knowledge-lives)
when moving additional records.

| Owned by Git (content) | Owned by ReviewStudio (live state) |
|---|---|
| Title, goal, scope, acceptance criteria | Status (stage), next actor, next step |
| Owner role, milestone, backlog link, priority | Reviewer, revision under review, review round |
| Planned dependencies (Depends), lane, suite | Review started, gate activity |
| Gate definition: which check is required | Blocked by (reason and unblock condition) |
| Paths the order expects to touch | Checkout, worker, branch, reserved paths |
| Reports, design decisions, code, assets | Answers and what was done about each |
| | Verified main, integration evidence |

Git keeps a readable copy of the live fields, written only by an export from ReviewStudio. Nobody edits those lines by hand.

## How status changes

Most transitions come from events ReviewStudio already sees, so nobody has to record them:

| Event | Status becomes |
|---|---|
| Checkout created | claimed |
| Listener or worker reports progress | running |
| Round published for an order | awaiting the director (questions) or awaiting a check (preview) |
| Director answers | awaiting the producer, with the answer attached |
| Checkout released without a submission | ready, with the reason |

The producer records only the judgment calls with `advance_work_order`: what an answer means (revise, verify, accept), blockers, the reviewer and evidence for a check, and readiness for integration. For implementation reviews, ReviewStudio alone records completion after checking the approved commit against GitHub main. An answer still authorizes the work it asks for. Routing it and acknowledging it happen in one commit.

## Git keeps a readable copy

`board.py --sync-status` reads ReviewStudio's export and rewrites only the live header fields in each order file on the integration line, then commits them as "Sync order status from ReviewStudio". It also writes `docs/studio/STATUS-OWNER.md`, which tells every agent not to edit those lines. The producer runs it at every checkpoint and handoff. `board.py` and the offline board keep working from that copy. Settled orders (done in both places) are left as written.

Worker branches never change live fields; workers report through `record_worker_progress`. `board.py --audit`, which the post-merge check runs, names every commit since the last sync that edited a live field, including commits merged from branches. `--sync-status` refuses to overwrite such an edit until it is recorded in ReviewStudio (or `--force` is given), so a hand edit is never lost silently. The next sync restores main's copy.

New orders still start in Git. On import, ReviewStudio takes a new order's starting status from Git once. After that, imports update content fields only and never change status.

## Delivery

### 0. Stop the misdirection now

- Deploy 1.23.2 (dashboard fixes, re-import at handoff).
- Fix `board.py --attention`: an answer that has been collected but not applied is a producer follow-up, not "needs you".
- Producer work item: apply the four answers on WO-383 to 387, settle the three empty checkouts made at 17:30 (WO-197, 355, 381) and WO-386's ready-versus-in-review mismatch.

### 1. Server: ownership switch and automatic transitions

Add a per-game setting, `status_owner`, defaulting to `git`. With `reviewstudio`, imports ignore live fields, and the events in the table above move the stage. Add `GET /production/orders/export`, a versioned export of live fields with each order's version.

**Exit test** — On a disposable game: a checkout, a published round, an answer and a released checkout each move the stage with no producer call. A stale import changes no live field. A board upload cannot approve a round.

### 2. Kit: write status back to Git

Add `board.py --sync-status`. Extend the post-merge check to flag live-field edits on branches. Update the producer skill, TEAM.md and the work-order template to mark live fields as generated. The procedure is the same in every client, through MCP tools or the command line.

**Exit test** — In a test repository, a worker branch that edits Status is flagged and its merge keeps main's value. Running `--sync-status` twice changes nothing the second time.

### 3. Switch Mend River over

1. Back up, then run a final import from main and reconcile every conflict.
2. Set `status_owner` to `reviewstudio`, then run `--sync-status` and commit.
3. Run two producer handoffs under the new procedure.

**Exit test** — Across two handoffs: no hand edits to live fields in Git, the Git copy matches ReviewStudio at each checkpoint, no answered round appears in the director's queue, no merge changes a live field, and the Production page agrees with `board.py --audit` row for row.

**Rollback** — Set `status_owner` back to `git`. Git already holds the last exported status, so the old workflow resumes from it, and imports take over again.

### 4. Then production sessions phase 3

Enforcing sessions needs one record of status to check against. Start phase 3 only after step 3 passes.

## What stays the same

The tables, version checks, answer dispositions and handoff records from phases 1 and 2 are kept. The import remains, but after the switch it carries only content. Comet and other games stay on `git` ownership until they opt in.

## Implementation status (December 20, 2026)

Steps 0 to 2 are built in ReviewStudio 1.24.0 and the kit:

- `production_settings.status_owner` per game, default `git`. The game's owner switches it on the Production page (browser sign-in only). Switching to ReviewStudio needs an import first and seeds each order's stage from its Git status; switching back lets imports own status again.
- Under ReviewStudio ownership the recorded stage is the base. A checkout moves ready to claimed, a live worker to running, a released checkout back to ready, a published round to awaiting the director, and an answer to awaiting the producer. `advance_work_order` accepts a move that is valid from either the recorded or the shown stage.
- Imports refresh content only. A Git Status that changed since the last import and differs from what ReviewStudio last showed is a `live_field_edited` conflict. New orders take Git's status once.
- `GET /production/orders/export` (format `reviewstudio.order-status` v1) gives each order's live fields in Git's words.
- Kit: `board.py --sync-status`, `status_sync.py`, the audit check above, and the producer skill, TEAM.md, agent guide and work-order template.
- `board.py --attention` now lists a round answered in ReviewStudio as a producer follow-up.

Tests: `backend/test_status_owner.py` and `kit/tools/test_status_sync.py`.

Step 3 (switching Mend River) waits on the owner's switch on the Production page.


## GitHub verification

The game owner opens **Game Setup**, creates a per-game deploy key and registers the public key with read-only access on the GitHub repository. Enter `owner/repository` and select **Verify and save**. The server needs SSH access to github.com on port 22. The GitHub host key is pinned in `backend/github_known_hosts`. The Docker image includes Git and the OpenSSH client.

Keep the server key directory (`REVIEW_STUDIO_GIT_KEYS`, the `github-keys` volume in Compose) private and persistent across upgrades. Back it up separately from SQLite. SQLite stores the key identifier, public key, repository name, last confirmed GitHub main commit and check time. Remove the repository deploy key on GitHub when retiring the game.

On `finish_merge`, the server fetches only the commit history of `refs/heads/main` into a disposable bare repository. The approved review commit must be an ancestor of that tip. The server rechecks the reservation, stores both commits on the checkout, records an integration event and closes the checkout in one transaction. A reported HEAD or an imported merged flag has no authority. If GitHub is unavailable or the approved commit is missing, the checkout stays queued and the producer can retry. The check runs on demand, with no polling or agent interpretation. **Check connection** refreshes the repository status without completing any work.

## After the final brief moves

Once the migration has been verified and the producer handoff reports zero
remaining Git briefs, mark the historical checkout by adding the exact line
`<!-- reviewstudio: git-records-archived -->` in `docs/studio/STATUS-OWNER.md`.
This tells offline tools to skip the legacy post-merge audit and refuse
board generation, status sync and dispatch from old files. It grants no
permissions and changes no ReviewStudio records. Keep the existing status
marker alone during partial migrations.
