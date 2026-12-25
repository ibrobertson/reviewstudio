# Recovering one approved Codex session

See [quota pauses and pickup](PRODUCER-QUOTA.md) for automatic recovery after a compute limit.

This opt-in pilot runs on Linux with one paired Codex key, one supervisor and one worker slot. Only a session acquired through this supervisor can reconnect. The approval covers the original producer, game, orders, capacity and deadline. Resuming cannot extend it. The service never requests a replacement grant.

## Before the first run

Use a matching Studio backend, frontend and kit. Pair the project-scoped producer with the computer in Game Setup. Configure the Codex server named `reviewstudio` to run this kit's stdio MCP adapter. Each CLI turn pins that adapter and project to this release without editing the global Codex configuration. The optional plan field `limits` supplies instructions for both initial and feedback turns. Verify that Codex, Git and the configured remote work under the service account. The CLI must support unattended automatic tool review and native workers. Stop any other watch on this pairing. Leave existing production sessions alone.

Create one dedicated, clean Git worktree per order, outside the supervisor state directory. Use the assigned branch or checked revision. Set `remote` to the configured Git remote, normally `origin`. An empty remote is for a local-only fixture. A detached checkout has no remote branch to check.

Save a private plan at `~/.config/reviewstudio/managed.json`. Replace the example values with the paired game, key ID, orders and absolute paths. The numeric key ID identifies the pairing. Never put the API key in this file.

```json
{
  "project": "bend",
  "key_id": 7,
  "minutes": 90,
  "reason": "Compare the two markers and investigate the crossing",
  "orders": {
    "WO-401": {"worktree": "/home/producer/study-401", "task": "Submit a checked comparison after department clearance"},
    "WO-376": {"worktree": "/home/producer/study-376", "task": "Record the crossing diagnostic and retain any failed checks"}
  }
}
```

## Run one session

The commands below assume an installation at `~/reviewstudio`. Adjust the service paths and PATH for the machine. Preparation creates a private journal. Starting the service runs read-only checks through Codex in each worktree before sending one approval request to Studio.

```sh
python3 ~/reviewstudio/kit/tools/producer_session.py ~/.config/reviewstudio/managed.json ~/.local/state/reviewstudio/managed --start --prepare
install -Dm644 ~/reviewstudio/kit/tools/producer-session.service ~/.config/systemd/user/producer-session.service
systemctl --user daemon-reload
systemctl --user enable --now producer-session.service
journalctl --user -u producer-session.service -f
```

For a foreground test, use the same Python command with only `--start` and a fresh directory. Restart with the same arguments and omit `--start`. The service itself always requires an existing journal. Keep that directory private. It holds reconnect credentials, process details and run logs. Preserve it for the full session. Never copy it to another producer or edit it to force a retry.

## What to expect

- Studio shows the step, time left, latest result and retry time under Production. Open **Saved work** for the computer, path, branch and revision. The last session's locations stay visible after exit. Always check the current files against the last reported revision.
- A failed launch can retry after 5, 15 and 60 seconds inside the original deadline. An interactive-tool failure triggers a fresh unattended check. Persistent access errors stop launches. Connection failures allow the service to restart. Silent workers stay reserved until their exit is confirmed.
- A producer turn runs for up to one hour, with a cutoff 20 seconds before approval expires. At timeout the supervisor journals the interruption, terminates the process group and verifies shutdown, lease, ownership and capacity. A new publication on a clean checkout counts as delivered. Otherwise the order stays isolated with its location, checkout and pending feedback, even when files appear unchanged. Independent orders can continue under the original grant while more than 25 seconds remain. A startup timeout or detected access failure stops the runner for inspection.
- The supervisor watches for feedback while idle. A recorded department hold leaves independent orders eligible when capacity is free. Explicit resolution of all tracked required requests wakes the held order for fresh checks. Publication still requires all normal checks.
- A saved publication is recognized after a lost reply. Once the child process has stopped and Studio confirms the worker slot is free, local edits or a changed, interrupted turn put that order on hold. The supervisor keeps its files, checkout and feedback intact, records the location under **Saved work**, and checks for independent orders within the same approval. A new question, feedback or startup repair cannot automatically retry that order during this session. Inspect the saved worktree and use the normal handoff process. Never discard changes to make a retry pass.
- Uncertain process shutdown, conflicting ownership, an invalid session or unresolved access errors still stop dispatch. An occupied worker slot prevents a second launch.
- For a repaired startup issue, stop the service, verify the old worker exited and run the Python command with just `--repair` in place of `--start --prepare`. This runs in the foreground. It checks the original session and does not override Studio holds. Exit 78 means inspection is needed. Exit 75 indicates a transient connection issue.
- Use Studio Stop to withdraw authorization. Stopping the local service alone leaves the window recoverable. Expired, revoked and completed sessions stay closed. For a later, separately authorized run use a fresh state directory and update the service path.

## Release and rollback

Start with one isolated game. Run `backend/test_session_recovery.py`, `backend/test_producer_recovery.py` and `kit/tools/test_producer_session.py` with the backend test dependencies. The replay uses a scripted Codex executable, real MCP requests and disposable Git worktrees. For a live pilot, release the matching server and kit together, then use one bounded session on the paired machine. Verify one approval, one worker slot, no duplicate reviews and an unchanged deadline. If the pilot fails, disable the service, preserve the journal and reservations, and confirm all processes have stopped before switching back. Leave server-side generation checks in place until managed sessions have ended.

## Keep working across the backlog

Use a named plan for specific assignments. For a producer that should keep picking up new work, explicitly include a `backlog` section. This requests **whole-game scope**. Studio shows the scope, worker count and deadline before the director approves. Existing named sessions retain their original limits.

```json
{
  "project": "bend",
  "key_id": 7,
  "minutes": 90,
  "reason": "Handle feedback and continue with newly ready work",
  "backlog": {"repo": "/home/producer/game", "base": "main", "remote": "origin"},
  "limits": "Do not merge, push or deploy. Preserve failed checks and work in progress."
}
```

Use a trusted local clone with an up-to-date integration branch. No fetch or push is performed by the scheduler. Each new order gets a separate local branch and worktree beside the private session directory. The source checkout is used for preflight and Git worktree creation. Add an `orders` map as above for existing checkouts on this computer. An old reservation or another machine's worktree cannot be silently taken over.

The supervisor uses the personal brief for live feedback, cleared questions, changed checkouts and available orders, in that order. Startup still checks the inbox. Each feedback turn covers one review round. An ordinary hold allows fresh feedback to be recorded while preserving the hold. Dirty or uncertain work stays isolated.

A completed turn leaves a receipt for the order version, result count and checkout. A newer version, additional result or resolved department requirement can prompt a new turn on an eligible checkout. The supervisor rechecks the local branch, checkout and reserved paths. A returned checkout stays out of its original supervisor’s queue.

All turns use the same approved window. When the queue is quiet, `wait_for_producer_change` listens from the last observed revision. A change prompts a fresh check. Waiting does not call the model.

For the timeout test, run `python3 backend/test_producer_recovery.py --timeout` with the backend dependencies. A temporary supervisor uses a five-second turn limit. The first process claims work, edits its tree and hangs. After termination, a second order reaches review, gets a revision and the queue accepts fresh work. The test checks the original grant, session, generation and deadline.

For the dirty checkout recovery test, run `python3 backend/test_producer_recovery.py --dirty`. It reconnects a stopped session, preserves the local file and reservation, then checks that independent work continues.

For the isolated backlog test, run `python3 backend/test_producer_recovery.py --backlog` from the repository root with the backend test dependencies. The test holds one order, finishes the next and adds another while the producer is waiting.
