# Quota pauses and pickup

Use matching ReviewStudio 1.48 or later server and kit. A producer retains its existing authorization, scope, deadline and worker count. This feature never requests a new grant, buys credits, changes model or extends an approval.

| Harness | Source | Condition for a timed pause |
| --- | --- | --- |
| Agy | Local `agy usage --json` | A zero remaining fraction or a matching individual quota rejection with a future reset. Set `REVIEW_STUDIO_AGY_GROUP` to the active group name, e.g. `Gemini Models`. Without a group all reported groups must be blocked. Older builds without usage JSON retain the specific individual quota log fallback when no group is configured. |
| Codex | Local app-server `account/rateLimits/read` | An exhausted window with a future reset and explicit refusal or reached-limit type. An explicit allowance takes precedence. |
| Claude | Managed CLI turn with verbose stream JSON | A top-level SDK rate limit rejection with a future reset. Warnings, chat text and generic HTTP errors are ignored. Standalone interactive Claude sessions need a managed wake or delivery for this signal. |
| OpenCode | Normal worker status | No quota checks. |

Only a reset timestamp and harness name are sent as quota data. Failed probes are inconclusive. The server retains a confirmed pause through its reset. Polling is cached for five minutes and refreshed after CLI failure. During a pause the listener can still deliver notifications. It leaves automatic work queued. A rejected review delivery retries only after the process group exits and the original branch, commit and clean status are verified. Changed files require inspection.

## Setup

Use the usual `review_listener.py`, dedicated `producer_watch.py --resume` or Codex `producer_session.py` command for the paired game. Do not start a second supervisor. [One watcher per computer](WATCHER.md) includes this check. For a single interactive Agy or Codex without a supervisor an independent observer can report quota to the paired game. For example, run the following from the kit on the producer computer.

```sh
REVIEW_STUDIO_AGY_GROUP="Gemini Models" python3 tools/producer_watch.py --project mend-river --harness Agy --quota-only
```

The observer starts no model turns, claims no work and sends no heartbeat. It has no evidence of worker shutdown. Stop it when changing model group or adding a supervisor. The reset also expires on the server without a listener.

## Work recovery

Automatic pickup uses the game's existing shared pool policy for newly enrolled work. Keep one dedicated producer per pairing. For a dedicated wake set `REVIEW_STUDIO_REMOTE` to a configured Git remote. The managed Codex queue uses its plan's remote. The producer must already have saved its branch to this remote. The quota handler never pushes changes.

A stopped supervisor can return clean, synchronized work with no live worker, delivery, review, merge or checkpoint conflict. Named scopes and unverified work stay reserved. A new producer sees a restore need, claims the exact order and verifies the remote branch against the saved revision before editing. The Codex backlog supervisor automates this for its approved game. The receiving producer requires its own authority. Dirty files, missing remotes and unconfirmed writers remain protected. Check the saved worktree and last checkpoint in Production before intervening.

## Verification

Run `python3 backend/test_producer_recovery.py --quota` with the backend test dependencies for a disposable end-to-end replay. Additional fixtures are in `backend/test_dispatch.py`, `backend/test_session_recovery.py`, `backend/test_producer_pool.py` and `kit/tools/test_producer_quota.py`.

## Recover an existing checkout after a quota interruption

For work that predates the shared pool, enable the pool as the game owner. Inspect the worker on its original machine. Confirm it stopped, preserve the changes on its work branch and verify the matching branch on the receiving remote. Keep unfinished work marked as such. A timeout or a quota warning alone cannot establish shutdown.

Use `tools/recover_paused.py --help` on the original paired computer. Supply the exact checkout, worker, version, worktree, full commit and remote name. Run without `--stopped` to inspect. Only add `--stopped` after verifying all writers are gone. The server checks the worker and checkout in one transaction. A stale version, active concurrent writer, mismatched revision, delivery, review or integration hold prevents the return. Session-bound work still requires session recovery.

A game-wide supervisor can read a separate, trusted LAN remote for recovery through `REVIEW_STUDIO_RECOVERY_REMOTE`. This names a Git remote configured on the producer computer. The saved branch must match the exact returned revision. If the branch is absent, the normal remote is checked. No push, grant or approval is performed by the recovery command.
