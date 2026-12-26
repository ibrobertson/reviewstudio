# Start work with a direct request

In ReviewStudio 1.50, connect a producer in **Game Setup → Producers**, then tell it what to work on in its chat. For example, “Make the walk to the river easier to follow. Keep going on independent orders while I decide which bank to show.”

The producer checks its game, computer, personal inbox and available work. It reserves one order and its paths before editing. A competing producer refreshes and takes another eligible order. Each question stays on the order it concerns. Feedback about a choice settles that choice. Delivery and integration still require their usual checks.

Connecting, opening the dashboard and receiving a notification start no model. Stop direct work in the producer’s chat. Use [supervised startup](../kit/TEAM.md#supervised-startup) for an unattended run with an approved scope, deadline, worker limit and Stop control.

## Who handles execution

| Situation | Result |
| --- | --- |
| Game-specific producer, no listener or Manual or Notify delivery | A direct request starts work without a session request. Manual still pauses review delivery. |
| Automatic delivery selected | The existing automatic listener keeps execution. Change delivery to Manual or Notify to return to direct work. |
| Owner explicitly allows direct requests | Direct requests take priority. A saved Automatic listener only notifies while the override applies. |
| Owner turns off direct requests | The direct procedure is unavailable. The saved delivery preference still applies. |
| Existing supervised session | The session’s scope and limits take precedence. A paired supervisor keeps Automatic delivery in notification mode. |
| Shared key, missing registration, expired or revoked key | No direct start. Verify the pairing and project access. |

The game owner can change the exceptions under **Game Setup → Producers → Advanced → Direct requests**. Choose **Default** to follow the saved delivery mode again. Check the delivery setting first if Automatic should stay paused. An owner choice never grants project access, cancels a running process, renews a checkout or releases unfinished work.

## Upgrade and verification

The upgrade distinguishes untouched 1.49 defaults from deliberate owner choices. It preserves enabled registrations and the latest recorded owner opt-out. Repairing the same pairing retains its policy. Moving a key to a different machine or harness drops any forced allowance and keeps an explicit opt-out. The migration runs once. Back up the database and media before upgrading and preserve newer work before rollback.

The [producer procedure](../kit/TEAM.md#direct-requests) retains the existing MCP field `interactive` for compatibility. The producer verifies `get_game_setup`, reads `get_producer_brief` and `get_inbox`, then supplies `interactive=true` and the exact WO to `claim_next_work`. The server rechecks the setting at reservation time. Older independent checkout APIs retain their existing permissions. The server cannot establish who typed a prompt.

For an isolated trial, pair two producers without changing Advanced. Verify a contested checkout has one holder, overlapping paths fail and independent orders proceed without session requests. Ask a question, continue other work, route the answer once and confirm that the delivery remains separate. Check a paused producer, an interrupted checkout and a supervised Stop. See [Producer autonomy](producer-autonomy.md) for recovery details.
