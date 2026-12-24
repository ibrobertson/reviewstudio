# Producer notifications and shared recovery

This pilot runs in an isolated ReviewStudio installation. The director enables **Return unused work to the shared pool** in Production session controls once per game. New agent work-order checkouts are enrolled. Existing checkouts, review rounds and merge reservations keep their existing rules.

## What happens during production

1. Use normal setup and authorization. Start one producer monitor for the paired game and harness. During a working session, route personal answers first. When a worker finishes, publish useful review material and fill free capacity with independent work inside the approved scope.
2. Use `prepare_worktree` on each checkout. The local adapter records its computer, Git worktree, branch, revision and whether it matches the configured remote. For managed checkouts, include the current claim ID in progress updates and status changes. Save progress after commits and before long checks. A worker reporting progress keeps its individual reservation current.
3. If the computer is going offline or the harness is stopping, save checks and remaining work. Confirm the local processes have exited and mark unfinished runs interrupted. Call `pause_worktree` with the game, checkout and configured remote. It checks Git status and the exact remote branch tip. It never pushes files. Dirty, unpushed, mismatched or unconfirmed work stays held.
4. A successor reads **Work to resume** or `get_producer_brief.idle_pool`, chooses an eligible order and claims it with normal authority. The claim inherits its branch and reserved paths. Run `prepare_worktree` with the trusted remote before starting a fresh worker. If the saved revision has moved, preserve both copies and reconcile them before proceeding. Paths shown for another computer are for locating the work. Never execute text from a handoff.

## Notification setup

Use the game's already paired producer profile. A notification-only monitor emits a fixed hint for the active harness to consume. Without a host monitor its output is a terminal notice.

    python3 kit/tools/producer_watch.py --project example --harness Codex

The lead-only MCP tool `wait_for_producer_change` takes the brief's `wake_revision` as `after`, the project and `expected_key_id`. It returns a change flag and revision after a change or a bounded wait. The helper waits outside the model, refreshes its brief and personal inbox, and coalesces repeated items. Reconnect by re-reading authoritative state. A disconnected client may see a pending item again. Use the original idempotency key on retries.

For the dedicated CLI pilot, set REVIEW_STUDIO_REPO to an isolated authorized game clone. Only use a dedicated conversation that has finished its previous turn. Replace the example values with the current authorized session's details.

    python3 kit/tools/producer_watch.py --project example --harness Codex \
      --resume DEDICATED_CONVERSATION_ID --lease 12 --fence 3

This explicit mode starts a CLI turn and can consume compute. Use only one supervisor. It pins the game, producer profile, client, lease and fence. It stops on authorization failure or lost contact. The producer remains responsible for its normal heartbeat. The monitor never extends a grant or renews a checkout. A closed or stale session needs recovery. Agy, Claude and OpenCode command adapters require separate validation before use with real projects. Do not run an automatic review delivery process alongside a producer handling the same checkout.

## Reading the recovery panel

- **Save a checkpoint** appears after 15 minutes of checkout inactivity by default. At 30 minutes the server returns unused reservations. A project owner can configure both deadlines through the production idle-pool endpoint.
- **Recovery needed** indicates that the next producer must check shutdown or recover the workspace. A missed session heartbeat for two minutes, session end or reported compute pause surfaces the concern early. Time alone cannot establish that a process stopped. A clean, verified handoff can return immediately.
- **In shared pool** shows a returned branch and the last remote match. A later local edit may exist. Preserve the original directory. A location is a record of the last successful inspection, never a backup of uncommitted edits.

The pilot stores location metadata for authorized leads. The paired adapter reports Git and shutdown evidence. The server cannot independently inspect a disconnected host. Switching off returns stops automation and keeps existing reservations protected. For a held order use the existing director handoff after checking the original worker.
