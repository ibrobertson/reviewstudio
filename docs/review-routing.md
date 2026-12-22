# Review rounds and producer feedback

ReviewStudio groups decisions by game, normalized work order and discussion. A thread can show related work on several orders. Each order keeps its own current decision in that thread. An unnumbered discussion has its own sequence. A review without a thread stands alone. The newest eligible round wins by creation time, with insertion order breaking ties. Superseded rounds stay in history.

A producer checks `get_producer_brief` and `get_inbox` for assigned feedback and reads `get_assignment` for checked-out work. Production and Producer activity use the same decision. Use the exact review and feedback IDs when recording a disposition.

| Field | Meaning |
| --- | --- |
| `routing` | A checkout takes precedence, including a human-only checkout. Otherwise use the submitting key, or the poster’s game default for a manual submission. An unavailable recipient needs reassignment. |
| `round_live` | Whether this decision is current within its order and discussion. |
| `next_action` | The server’s recommendation, such as `revise`, `wait`, `reconcile`, `resolve_hold` or `merge_queue`. |
| `next_step` | A plain-language explanation of what to do next. |

## When work moves to another order

The game owner can open the original review, expand **Related thread** and select **Use as replacement** on a later current round for a different WO. The original round must be current and its work must be out of checkout and unmerged. Remove the link from the same panel if needed. Both operations record a production event. ReviewStudio preserves the original decision, its feedback and each order’s history. No approval, ownership, completion or credit transfers between work orders.

## What an approval allows

A current approval with an implementation commit and no checkout calls for reconciliation. Verify the exact reviewed revision before deciding what to do. An approval without an implementation commit can settle a question. Only eligible submitted checkouts enter Merge Queue. Main verification, human approval, evidence, scope and dependency checks still apply. Reading guidance never claims work, acknowledges an answer or completes a merge.
