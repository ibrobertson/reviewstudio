# Keeping review rounds moving

ReviewStudio is the director’s inbox. Keep status reports, stale alerts, capacity, reassignment and integration checks with the producer. Put only actual decisions and checked evidence on the director’s screen. Respect a preference to use ReviewStudio without chat reminders.

## During a session

1. Use the [interactive](../TEAM.md#interactive-work) or [supervised](../TEAM.md#mandatory-producer-startup) procedure for this run. Match the exact review ID. Check filed answers and superseding decisions. Keep independent questions separate. Never infer approval from a changed work-order status.
2. For Git-managed orders run `python3 <kit>/tools/board.py --audit`. The same read-only audit runs after hub collection, team integration and before board rendering. In a local game clone install `board.py --install-merge-check` once for ordinary Git merges. It preserves custom hooks. Add `board.py --audit` to a custom hook manually. The hook never commits, pushes or changes a merge result.
3. Route new evidence immediately to the registered gate owner. Ask plain questions directly. Send prepared media and deliveries through review-editor. Mark Editor READY for an unpublished package, publish it without waiting on unrelated tests, then record the new round ID and clear Editor. Record scope and status in the authoritative work order, then update the linked backlog in the same checkpoint.
4. Reconcile worker names with the live roster and active leases. A recorded worker is a claim to check, not a live process. Refill free slots after each result or blocker. Refresh `get_producer_brief` and the checkout’s `get_assignment` before dispatch. For Git-managed orders run `board.py --parallel N` with actual free capacity. The list is advisory. It cannot check other machines, branch budgets, editor availability, human approvals or runtime load. Check live path claims, shared generators, rules and resource lanes before dispatch. Add missing paths to the highest priority eligible work. Never assume an empty path list means exclusive access.
5. For legacy publications run `board.py --write` on main and publish the board even with warnings. Before ending, run `board.py --handoff` and require a passing verdict. If a finding cannot be resolved, explicitly record the reason, owner and next check in the order. Keep failed handoffs visible. No background scheduler is installed.

## Order fields

- **Ready** means someone can start. Set Paths to comma-separated repo-relative files or directories. Use Depends for additional IDs and Priority for queue order, smallest number first. Set Lane for a scarce resource shared by candidates. Use an isolated worktree and reserve paths.
- **In progress** requires Worker, the actual live worker name. If stopped, clear Worker and return the order to ready or give the blocking dependency.
- **In review** requires Reviewer, Revision (Git commit), Gate (specific next action), Review started (ISO timestamp with offset) and an inline or linked report. After a real recheck, record its result and update Gate activity. Spelling edits cannot restart the 48-hour clock. Return failed work to its owner. Keep accepted unmerged work with a named integration reviewer.
- **Waiting on user** requires a published Review ID. Keep unanswered human decisions visible. Route answers to their owner and file them. After 48 hours check for overlooked feedback. Avoid duplicate asks and respect the director’s notification preferences.
- **Blocked** names Blocked by and the Gate that would clear it. Revisit on dependency closure.
- **Done** requires merged work, passing tests and a push. For new orders record Revision, Suite (PASS only after checking the real suite verdict) and Verified main (tested commit). Fetch origin first. Handoff checks Git ancestry against main and origin/main. It cannot run the game suite or authenticate a reported test result. Older orders without those template fields retain their historical evidence.

The producer records the outcome of a superseded study and the owner of unfinished work separately. A later answer only supersedes the exact decision it covers. Never remove historical answers or label them approved to clear a queue.
