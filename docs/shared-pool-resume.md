# Resuming interrupted work from the shared pool

Concept for director review · 24 December 2026 · Based on ReviewStudio 1.45.0

When a producer leaves, the next authorized producer should be able to find the
work, see exactly what survived and choose **Resume**. A checkout prevents
concurrent edits. Its expiry cannot prove a local process stopped.

## What the director sees

Show the current producer, last contact, available authority, work that can
resume, work awaiting recovery and approved integrations in one view. Use
the same information in the producer brief, shared pool and assignment.
Never infer an empty project from an empty personal inbox.

Offer **Resume with [producer]** for an explicit switch. Preview affected orders
and permissions together. If the director has already enabled automatic return
for this project and authorized the incoming producer for the work, no manual
transfer is necessary. Otherwise ask once for the specific change of authority.
Preserve valid grants, unrelated sessions and work outside the chosen scope.
Show a durable receipt with resumed orders, held orders and the next action for
each. Keep internal IDs in expandable diagnostics.

## Proposed checkout policy

Today [checkout leases](../backend/claims.py) default to 24 hours. A separate
[session contact check](../backend/session_limits.py) flags silence after two
minutes. Keep that early warning separate from the proposed idle policy.

| Event | Pool behavior |
| --- | --- |
| Verified checkout activity | Renew only that order. Accept a current worker heartbeat during a long check, a saved checkpoint or explicit renewal by its holder. A background inbox poll or game-wide heartbeat cannot renew idle orders. |
| 15 minutes idle | Warn the holder and show the pending return time. Request a fresh checkpoint. |
| 30 minutes idle | Fence the old assignment, make the resume note visible and evaluate recovery. Offer **Resume** immediately for safe work. |
| Voluntary release | Save a final checkpoint and run the same return procedure immediately. Keep a visible hold if shutdown or recovery is uncertain. |
| Worker still active or unreachable | Show **Waiting for worker**. Protect the checkout, branch, paths and worker capacity until shutdown is verified. Recheck automatically when the host reports back. |
| Missing revision or unsynced local changes | Show **Recovery needed** with the last verified state and what is missing. Preserve the original workspace. Permit inspection of a separate verified copy, with conflicting edits and publication held. |
| Awaiting human review, queued merge or active merge lock | Keep the round, approval, queue position and lock under the existing review and integration rules. Never recycle these as new implementation work. |

The warning and expiry are configurable project defaults. Use server time.
Neither a renewal nor automatic return may extend a grant or override a stop.
The server must evaluate the deadline on writes as well as during a periodic
sweep. A returning producer cannot revive an expired assignment by heartbeat.

## Save progress while the host is reachable

Record checkpoints on reservation, meaningful progress, commits, check results,
before long operations, periodically while editing and on voluntary release.
Keep the last complete checkpoint if a new one fails. Separate the last report
from the last revision independently verified as available to a successor.

- Record the host, worktree reference, branch, base, local HEAD, upstream,
  unpushed commits and last verified revision with its verification time.
- Inventory staged, unstaged, deleted and untracked files within scope.
  When authorized, save a private recovery bundle containing unpublished
  commits and recoverable changes. Verify restoration in isolation. Otherwise
  record a restricted recovery location and identify local-only files.
  Exclude credentials, ignored files and unrelated work.
- Preserve completed, failed and remaining checks with evidence and the
  revision tested. Link pending feedback, department discussions, approvals,
  blockers and the next concrete action to their original records.
- Mark each item as verified, local only, missing or unknown. An offline
  host cannot supply changes made after its last report. Never label an
  unverified workspace clean or discard a missing commit reference.

**Example pool note for the reported valley handoff**

> **WO-376 · Recovery needed**
> Last verified branch revision `02d44700`. Checkpoint `22b9749d` could not be
> located. Verify the original worktree and compare the two histories before
> continuing the valley investigation. Keep the existing reproduction.

Show only information the viewer may access. Keep paths, file contents and
private feedback out of general notifications.

## Safe resumption

1. Use one eligibility decision for direct checkout, queue selection, the
   browser, MCP and listener dispatch. Replace time-only expiry paths that
   would otherwise free a protected branch or path. A missing checkpoint
   triggers recovery unless a clean starting state can be independently verified.
2. At return, invalidate the old checkout generation. Require the current
   assignment version and applicable session fence on every mutation, including
   renewal, progress, results, publication, release and merge. Reject delayed
   writes even from a previous holder who later regains the same order.
   Server fencing cannot stop local Git processes. Require a matching stop
   acknowledgement or explicit human verification for uncertain writers.
3. Validate the incoming scope, remaining grant time, capacity, worker versions,
   paths and review state before changing ownership. A stale game-wide session
   must not strand an eligible order. Under the director's policy, retire or
   rebind only the covered authority and retain every unresolved reservation.
   Keep independent lead permission for integration separate.
4. Recheck the verified recovery record under the write lock. Atomically grant
   one fresh assignment, record the decision and persist a retry receipt.
   Concurrent claimants see the winner. A failed preflight leaves existing
   approvals usable. Resume a failed restoration from the same receipt without
   granting a second claim or starting a duplicate worker.
5. Start a fresh run only after restoring and verifying the workspace. Reuse
   approvals only for the exact approved round and commit. Changed work follows
   the normal review gates. Late offline changes go through reconciliation
   without overwriting the successor's files.

## Acceptance scenarios for a future implementation

Replay the reported incident in disposable fixtures with four interrupted
orders, a valid narrower grant and a separately approved merge. Verify safe
work resumes without a second approval, uncertain work remains protected and
a failed integration holds only that integration. Exercise warning and renewal
boundaries, a long live worker, immediate release, an offline dirty worktree,
a missing checkpoint, insufficient scope, conflicting claimants, a stale
producer returning after reassignment and a retry after partial failure.
Confirm the director can identify the active producer and every remaining hold
from the same screen.
