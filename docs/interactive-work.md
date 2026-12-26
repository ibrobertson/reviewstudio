# Interactive work pilot

See [Producer autonomy](producer-autonomy.md) for question routing, idle timeouts, compute pauses and upgrade checks.

A person tells a producer to work on a game. The producer chooses a ready order from the roadmap, reserves its branch and paths through MCP and directs its own workers. ReviewStudio records who has the checkout and what needs attention. A listener can signal a change. It does not need to run another model to deliver the signal.

## Choose the right control

| Situation | What to use |
| --- | --- |
| Direct work in an open harness | A game owner can enable **Game Setup → Producers → Interactive work** for a registered game key. The producer follows [the interactive steps](../kit/TEAM.md#interactive-work). |
| Unattended runs and restart | Keep the [supervised startup](../kit/TEAM.md#mandatory-producer-startup), approved scope, worker cap, lease and Stop control. An active managed session for this key takes precedence. |
| A visual choice | Use the cleared media from the assignment. The checkout stays owned. An open study waits for an answer while other orders can proceed. Approval notes remain actionable until routed. |
| Delivering work | The producer submits a checked commit for its own review. A lead verifies integration on main. A study never approves delivery. |

The switch starts off for each registration. It records the owner's direction to a cooperating producer. The server checks the switch again on an interactive reservation. It cannot tell who typed a prompt. The switch neither gives new project permissions nor disables older direct checkout APIs. It does not convert an expired session into independent work.

## Trial on one isolated game

1. Use matching server, frontend and kit versions. Check the game and machine identities. Use two distinct game keys with no active runs. Check the saved listener modes before enabling interactive work. Registration repair or a machine change can clear the setting.
2. Enable the two test producers. Give each a direct work request. Check that one wins a contested checkout, overlapping paths fail and separate work proceeds with zero new session requests, grants or leases. Verify the actual branch and worktree before editing.
3. Ask a visual question and continue an independent order. Approve with notes, reconnect and route the exact answer once. Verify the original checkout, any genuine blocker, and an unchanged merge queue. Test a separate checked delivery through integration. Leave historical reviews and old holds intact.
4. Exercise supervised recovery separately. Check lost contact, quota, a dirty worktree, Stop and a handoff. Confirm that the successor can locate and verify saved work. Compare human prompts, time to first review, duplicate launches and time from answer to resumed work against the same workload on the prior release. Compact response size alone cannot establish a speedup.

A saved automatic listener delivers notifications while interactive work is enabled or an active paired supervisor handles that key. Manual stays manual. Existing running processes need to finish or stop before switching responsibility. A notification already received cannot turn into an executable job.

## Back out

Stop interactive work in the harness and verify that its workers have stopped. Choose Manual first if the saved automatic listener should stay idle. Clear Interactive work for the test producers. Keep current checkouts, checkpoints and review history. Use Stop for a supervised run and confirm shutdown before transferring work. Disabling the setting does not kill a process or release a checkout.

The study change applies to new creative questions on an upgraded server independently of the interactive switch. Keep the purpose-aware reader and the two additive columns when backing out. Do not reinterpret historical reviews or delete data.
