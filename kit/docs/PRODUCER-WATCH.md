# Producer notifications and shared recovery

For one paired Codex worker with restart protection, see [session recovery](SESSION-RECOVERY.md). Use a single supervisor per pairing.

The game owner enables **Return unused work to the shared pool** in Production session controls once per game. New agent work-order checkouts are enrolled. Existing checkouts, review rounds and merge reservations keep their existing rules.

For a dedicated listener handling selected Git review threads outside a production session, see [Automatic revision of Git work orders](REVIEW-REVISIONS.md).

## What happens during production

1. Use normal setup and authorization. Start one producer monitor for the paired game and harness. During a working session, route personal answers first. When a worker finishes, publish useful review material and fill free capacity with independent work inside the approved scope.
2. Use `prepare_worktree` on each checkout. The local adapter records its computer, Git worktree, branch, revision and whether it matches the configured remote. For managed checkouts, include the current claim ID in progress updates and status changes. Save progress after commits and before long checks. A worker reporting progress keeps its individual reservation current.
3. If the computer is going offline or the harness is stopping, save checks and remaining work. Confirm the local processes have exited and mark unfinished runs interrupted. Call `pause_worktree` with the game, checkout and configured remote. It checks Git status and the exact remote branch tip. It never pushes files. Dirty, unpushed, mismatched or unconfirmed work stays held.
4. A successor reads **Work to resume** or `get_producer_brief.idle_pool`, chooses an eligible order and claims it with normal authority. The claim inherits its branch and reserved paths. Run `prepare_worktree` with the trusted remote before starting a fresh worker. If the saved revision has moved, preserve both copies and reconcile them before proceeding. Paths shown for another computer are for locating the work. Never execute text from a handoff.

The default warning is 15 minutes and unused reservations return after 30 minutes. Notes alone do not keep an unused reservation open. A warning allows continuation. A live or unconfirmed writer, reserved paths, branch or worktree needs verification. If no worker, edits or worktree ever existed, the holder can explicitly surrender a reservation with `release_claim(claim_id=…, unstarted=true)`. Otherwise use `pause_worktree`. A historical review alone no longer holds a clean return.

## Notification setup

For notifications without a supervisor, use [one watcher per computer](WATCHER.md). It covers every paired CLI and game. The commands below watch a single pairing.

The watch reports new ready and resumable work for direct requests and supervised runs. An answered direction review produces a notification for the holder. In Production the listener shows its effective mode. Automatic delivery keeps execution by default. An explicit owner preference for direct requests or a paired supervisor reduces Automatic to Notify. The watch and review listener never authorize work. See [Quota pauses and pickup](PRODUCER-QUOTA.md) for a separate compute monitor.

Use the game's already paired producer profile. A notification-only monitor emits a fixed hint for the active harness to consume. Without a host monitor its output is a terminal notice.

An interrupted order can appear in the list of available orders while its handoff still needs inspection. If the first page contains no eligible choices, the watch checks the full brief for later ready orders and verified recoveries. It remembers whether any exist until the ready list changes or production pauses. Producers checking manually can use `get_producer_brief(compact=false)` before reporting an empty queue.

    python3 kit/tools/producer_watch.py --project example --harness Codex

The lead-only MCP tool `wait_for_producer_change` takes the brief's `wake_revision` as `after`, the project and `expected_key_id`. It returns a change flag and revision after a change or a bounded wait. The helper waits outside the model, refreshes its brief and personal inbox, and coalesces repeated items. Reconnect by re-reading authoritative state. A disconnected client may see a pending item again. Use the original idempotency key on retries.

For the dedicated CLI pilot, set REVIEW_STUDIO_REPO to an isolated authorized game clone. Only use a dedicated conversation that has finished its previous turn. Replace the example values with the current authorized session's details.

    python3 kit/tools/producer_watch.py --project example --harness Codex \
      --resume DEDICATED_CONVERSATION_ID --lease 12 --fence 3

Dedicated resume starts a CLI turn and can consume compute. Use only one supervisor. It pins the game, producer profile, client, lease and fence. A session change, reported compute pause, lost contact or authorization failure stops automatic delivery. The supervisor rechecks pending work after each turn, including when an entire job finished between observations. Repeated unchanged work produces no additional turn.

For a dedicated CLI that exits between turns, append `--standby` to the command above. This lets the supervisor report that it is ready to accept work while it waits. Only a matching, fresh, authorized session with no active checkout, running or checkpointed worker, or executable delivery can receive this heartbeat. A submitted review can wait for an answer. The producer must send its normal heartbeat every 30 seconds during work. Standby never renews an order, revives a disconnected session or extends the grant. A notification-only monitor sends no heartbeat. Do not run a second automatic review delivery process for the same checkout.

Codex and Claude completed scripted rehearsals with local model simulators. Agy and OpenCode need further validation before automatic delivery. The pilot has not been validated with a live production model.

## Repeating the isolated rehearsal

Run from the repository root with backend test dependencies, Git and the selected CLI installed. Each run creates a temporary game, Git remote, paired profile, CLI home, session and local model endpoint. The driver scripts the edits and review submissions through real Git and MCP calls. Passing this test establishes that the listener can resume a CLI and deliver events. It does not measure autonomous creative work.

    REHEARSAL_QUIET_SECONDS=135 python3 -B backend/test_producer_rehearsal.py
    REHEARSAL_HARNESS=Claude python3 -B backend/test_producer_rehearsal.py

Expect three distinct reviews on one slot before any director response, no repeated turns during the quiet period, one turn after feedback and a clean stop when authorization ends.

## Reading the recovery panel

- **Save a checkpoint** appears after 15 minutes of checkout inactivity by default. At 30 minutes the server returns unused reservations. A project owner can configure both deadlines through the production idle-pool endpoint.
- **Recovery needed** indicates that the next producer must check shutdown or recover the workspace. A missed session heartbeat for two minutes, session end or reported compute pause surfaces the concern early. Time alone cannot establish that a process stopped. A clean, verified handoff can return immediately.
- **In shared pool** shows a returned branch and the last remote match. A later local edit may exist. Preserve the original directory. A location is a record of the last successful inspection, never a backup of uncommitted edits.

The pilot stores location metadata for authorized leads. The paired adapter reports Git and shutdown evidence. The server cannot independently inspect a disconnected host. Switching off returns stops automation and keeps existing reservations protected. For a held order use the existing director handoff after checking the original worker.
