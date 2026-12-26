# Producer autonomy in ReviewStudio 1.50

26 December 2026 · Server, browser and producer kit

A work order describes the outcome. The producer chooses how to get there within the brief and the authority already granted. Each review belongs to one order and settles one question or delivery round. A checkout reserves the order and its files for a single writer. Studio records those relationships, decisions, checkpoints and current status.

For example, WO-041 asks for an easier route to the river. The producer can ask which bank should be visible, continue a separate sound order, then apply the answer on WO-041. Choosing the left bank approves that choice. The implementation still needs its own checks and delivery.

## Everyday workflow

1. Verify the game, key and computer with `get_game_setup`. For a person’s request, start with [Direct requests](interactive-work.md) by default. Unattended production uses [supervised startup](../kit/TEAM.md#supervised-startup) and an owner grant.
2. Read `get_producer_brief(compact=true)`. Handle assigned answers first. Resume an existing safe checkout or choose an eligible order. Reserve the branch and paths, read `get_assignment` and prepare the worktree. If another producer wins the checkout, choose another eligible order.
3. Record checkpoints with `record_worker_progress` and return evidence with `submit_department_result`. A reporting reminder, routine technical choice or completed check needs no director review. Keep the order current as work happens.
4. Ask the director when a choice changes the intended outcome or remains unresolved. Use the exact WO number and title. State what the person will see or hear, the tradeoff and the recommendation. Continue independent work while waiting.
5. Route the answer once. Refresh the assignment, check holds and verify the local worktree. Take the next eligible step. Use a separate checked submission for delivery.

### What changes a checkout

| Producer action | Studio behavior |
| --- | --- |
| Save progress or a department result | Updates evidence and history. Creates no director task. |
| Ask a text or audio question with `--ask` and no commit, or `create_review` with `purpose="direction"` | Keeps the checkout active. Use separate threads for independent questions. Reuse the returned thread key to revise the same choice. |
| Submit a cleared visual study with `ask_creative_question` | Uses the editor and media IDs in `workflow.creative_question`. The producer can ask before the implementation passes delivery checks. |
| Submit a delivery | Moves the checkout into review. Managed integration requires the approved, pinned commit and verified merge. |

Use the review editor for prepared evidence and deliveries. A plain question needs no editorial pass. Existing rounds retain their recorded meaning. For compatibility, an upload without questions and without an explicit purpose follows the existing submission path. A commit-backed review is a delivery even when it includes questions. Studio rejects a direction review with a commit.

### When a reply arrives

Read the latest personal inbox and assignment. Call `advance_work_order` with the current WO, claim ID, expected version, review ID, exact feedback IDs, disposition, next step and an idempotency key. Omit `to_stage` when recording direction. Reuse the key only for the same retry. Studio checks the recipient, ownership, authorization, version and round. Recording an answer preserves existing blockers and grants no edit rights.

The assignment and both briefs carry the routed answer and next step under `direction`. A correction replaces the previous instruction. The paired supervisor saves a pending continuation after a feedback-only turn. It can pick up that step once after restart when the checkout is still safe. An unchanged result or blocker alone causes no new turn.

Compact briefs page new `ready` and `restore` hints with `available.orders` using `limit` and `offset` (eight by default). Personal feedback and continuations remain visible. Use a full brief for supervised startup.

## Checkout clocks and recovery

| Situation | What happens | What the producer does |
| --- | --- | --- |
| Ordinary active reservation | Default lease is 24 hours. A running or checkpointed worker, unfinished executable delivery, integration lock or open question protects it across expiry. Submitted checkouts wait in review. | Keep real progress current. Check the original process before taking over silent work. |
| Idle return enabled in Production | New agent WO checkouts use the shared pool. Defaults are a 15-minute warning and a 30-minute return for unused reservations. The sweep runs periodically and during checkout operations. | Continue through a warning. A note alone does not preserve an unused reservation. |
| Waiting on direction | The open question protects the reservation. A current answer refreshes the idle clock. | Route the answer even if the workspace now needs verification. A separate hold still prevents edits. |
| Reserved branch or paths, no work started | A timer alone cannot establish that local files are safe. | The holder can call `release_claim` with `unstarted=true` only when no worker, worktree or edits exist. Studio checks recorded activity. |
| Started work | Active or uncertain writers, local changes, unpushed commits and mismatched revisions require recovery. Old review history alone does not block return. | Confirm shutdown, save the checkpoint and use `pause_worktree`. A successor uses `prepare_worktree` to verify the saved remote revision. |
| Lost contact or stopped grant | Contact is overdue after two minutes. Stop and expiry prevent further authorized starts. | Check the original runner and workspace. Reconnect within the original grant or arrange fresh authorization or a confirmed handoff. |

The owner can enable **Return unused work to the shared pool** in Production. Enabling it leaves prior checkouts on their existing policy. Disabling it pauses automatic returns for enrolled work. See [shared recovery](../kit/docs/PRODUCER-WATCH.md) for commands and recovery checks.

## Listeners, compute and simultaneous runs

- The producer watch signals new answers, cleared questions, ready work and safe continuations. A notification-only watch prints a hint. It starts no model. The review listener delivers an answer on a nested question as a notification, even when configured for automatic execution.
- Use one execution owner per pairing. Production shows the effective delivery mode. Automatic delivery stays active unless the owner prioritizes direct requests or a paired supervisor owns execution. In those cases the listener only notifies. The saved preference remains available afterward.
- Codex and Agy can report confirmed exhaustion through their local monitors. Claude reports a qualifying rejection during a managed turn. OpenCode and custom clients have no equivalent proactive probe here. A failed probe or silence proves neither exhaustion nor shutdown. Interactive Codex and Agy can use [the separate quota observer](../kit/docs/PRODUCER-QUOTA.md).
- A confirmed pause prevents fresh work and browser assignments to that key until reset. It never extends a grant or proves files are safe to release. A producer on a different key can keep working.
- Simultaneous supervised sessions require separately approved, disjoint named orders and different holder and runner keys. A whole-game session excludes other supervised runs. Each session keeps its own worker limit, deadline and Stop control. Scope and conflicts are rechecked at acquisition. An unrelated checkout alone no longer invalidates startup.
- The snapshot lists live sessions in `authorization.sessions`. The singular `authorization.session` selects the caller's session when present, otherwise the first live session. Check the holder key. For personal work use the brief's `session.state`.

## Upgrade and verification

1. Stop dispatch, confirm workers have stopped and save any outstanding worktrees. Back up the SQLite database and matching media using the server backup procedure. Rehearse the upgrade on a copy. Keep the prior server, frontend and kit together for rollback.
2. Upgrade all three components together. Startup attaches legacy unparented reviews and their referenced checkouts to the same game order in a transaction. Conflicting order numbers stop the migration. Inspect the reported review and reservations before retrying. The normal restriction on moving referenced reviews stays in force after startup.
3. Start twice on the copy. Check that the review parent, checkout holder, history and approved revision survive. Run `PRAGMA foreign_key_check` and expect no rows. Check the effective listener mode, owner settings, scopes and worktrees before restarting the paired tools. Direct requests become the default on game-specific registrations. Existing owner choices, Automatic delivery and the shared-pool setting are preserved.
4. If rollback is necessary, stop the new processes and preserve any newer work and records. Restore the matching pre-upgrade backup and versions. Older servers expect a single active lease per game. Reconcile changes made since backup before restarting production.

Run these checks from the repository root with the backend and kit test dependencies available. The tests use temporary databases, local Git repositories and simulated producers.

```sh
python backend/test_review_parents.py
python backend/test_producer_pool.py
python backend/test_department_exchange.py
python backend/test_producer_startup.py
python backend/test_session_limits.py
python backend/test_producer_recovery.py --quota
(cd kit/tools && python -m unittest test_producer_session test_producer_watch)
```

For a two-key acceptance check, let A ask a question on one order while B works on another. Verify that B cannot take A's order across expiry. Answer A's question, check one notification, route the answer and verify the saved direction, active checkout and unchanged merge queue. Pause A's compute and stop A's grant. B should retain its own scope. Verify a clean return and exact restoration in another clone, then repeat with a dirty worktree and expect a hold.
