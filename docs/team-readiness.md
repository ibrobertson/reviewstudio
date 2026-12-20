# ReviewStudio team readiness, 16 December 2026

**Verdict** — concurrent development and review passed on a disposable game. Hold live automatic handoffs until the tested handoff fix is deployed. Live 1.17.1 still has an overlap window.

## Environment and evidence

The starting point was deploy/1.17.1 at f723beab. The runner starts a loopback-only Uvicorn process with a temporary SQLite store, isolated accounts, a producer and a temporary Git repository. No production data or game repositories were used. The game reads three JSON configuration files. The test changes one file per developer and runs the game to check the combined result.

| Check | Result |
|---|---|
| 75 same-review races and 75 overlapping-path races | 450 attempts in groups of three. 150 succeeded and 300 received HTTP 409. |
| Twelve concurrent listeners polling the same key | Exactly one received a delivery. |
| Feedback changed during work | Old heartbeat rejected. Updated delivery reached the assigned key. |
| Handoff during an active process | Reproduced concurrent access on the baseline. The patched server withheld the replacement until shutdown acknowledgement. |
| Lost shutdown acknowledgement | Simulated lease expiry. Delivery failed and required explicit retry. |
| Child exited with partial edits | Draft retained in the worktree. Main unchanged. No automatic replay. |
| HTTP service stopped mid-edit | Worker exited. Draft survived. Restart retained the pending queue and prevented duplicate pickup. |
| Human review and integration | Simulated browser-account requests asked for revisions, then approved the exact submitted commits. Three merges succeeded. |
| Conflicting integration | Merge stopped with main clean. The queue remained intact. Reverting the test conflict allowed all three merges. |
| Regression suite | All 15 backend scripts and both kit delivery scripts passed. |

## Real CLI run on the patched branch

All three listener runs overlapped in both rounds. Each client committed through the listener in its own linked worktree. Each submission changed only the assigned path. After requested revisions, the agents reused those worktrees and the final game printed the three expected values.

| Contributor | CLI | File | Initial and revised value | First and second listener duration |
|---|---|---|---|---|
| Alex | Codex 0.178.0 | movement.json | walk_speed 4 → 5 | 15.41 s, 13.61 s |
| Sam | Claude Code 2.1.348 | scenery.json | pine_count 5 → 6 | 6.25 s, 6.13 s |
| Jordan | Agy 1.5.31 | inventory.json | slots 6 → 7 | 19.06 s, 16.35 s |

Codex needed a writable CLI state directory. Agy required an explicit print argument, so the test used a custom adapter for synthetic prompts. Command arguments can be visible locally. Do not use that fixture adapter for sensitive review text. No separate Neon binary was tested.

## Handoff fix and release boundary

During reassignment, an active delivery now moves to stopping. The previous key cannot renew the old job. A terminal receipt releases the waiting delivery. Without a terminal receipt, a two-minute lease expiry requires manual inspection and retry. The patched listener checks every five seconds while working. Shutdown is asynchronous. An existing listener uses its old heartbeat interval until updated.

The fix is local. Before enabling live automatic handoffs, deploy the backend and refresh the listener kit. Until then, stop the old worker and inspect the worktree before transferring an active review. For interrupted jobs, preserve any partial edits and resolve the dirty worktree before retrying.

This exercise used a single host, a shared Git clone and a small fixture. Long-running sessions, large Godot scene imports, and manual intervention in dirty worktrees remain outside the tested scope.

## Multi-machine remote Git sync verification (19 December 2026)

Added opt-in `--remote <name>` / `REVIEW_STUDIO_REMOTE` support to `kit/tools/team_git.py`, `kit/tools/review_listener.py`, and `kit/tools/reviewstudio_mcp.py`, plus an in-app collaborator & multi-machine setup guide in **Agent setup** and **Team activity**.

`backend/test_multi_machine.py` exercises three separate local clones (US contributor, UK contributor, and lead integration clone) sharing a bare Git remote (`origin.git`) against a live loopback ReviewStudio server:

- Concurrent US + UK listeners (`review_listener.py --remote origin`) fetched, committed, pushed work branches to `origin`, and submitted reviews without touching `main`.
- Cross-machine handoff (`UK -> US -> UK`) fetched the remote branch on a clone that had never seen it, then fast-forwarded an older existing worktree cleanly on return.
- Lead `team_git.py --remote origin merge-next` fetched remote branches, merged approved commits, and pushed `main` back to `origin`.
- Stale local `main` on a contributor clone branched and path-checked cleanly against `origin/main`.
- Guards verified: post-approval remote push rejected; diverged remote branch preserved local commit without force overwrite; rejected push during `merge-next` rolled back local `main`, unlocked the queue, and succeeded on retry.

## Reproduce

Run from the repository root with the backend dependencies, httpx and Git installed. The default run uses simulated workers. The second command uses signed-in local clients and may incur usage charges. Temporary game data is cleaned up after the run.

```sh
python scripts/stress_team.py --races 150
python scripts/stress_team.py --real --races 2
python backend/test_multi_machine.py
```
