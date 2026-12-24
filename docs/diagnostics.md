# Tracing a ReviewStudio failure

A signed-in site administrator can open **Admin & Sharing → Logs**. Choose a game to narrow the log, or leave **All games and server** selected for sign-in failures and requests without a known game. The log starts with the newest entries. **Older** and **Newer** page through a fixed point in the history. **Latest** fetches a fresh page.

## Group browser reports

Open **Admin & Sharing → Logs → Browser errors** as the site administrator. Each group shares a game, version, report code, error type and source position. **View latest report** follows the newest request ID into the diagnostic log. **Mark resolved** clears the open occurrences through that report. An error that arrives while you are investigating stays open. The original rows remain available until normal log rotation.

## Follow one request

1. Copy the request ID from a failed operation, the MCP error response or the HTTP `X-Request-ID` header. For an entry already visible in Logs, click the ID to copy it.
2. Search for the ID with all levels and sources selected. A request and a checkout problem it uncovered share the same ID. When there is no ID, search by code, tool, route template, file name, work order, `#42` for a checkout or `key:7` for a numeric producer key. The search uses literal substrings.
3. Check the game, time, version, operation, status, username and key. When an agent reports a flag, the observer is the account that owns its key. The holder shown on the event is the account that held the checkout at the time. Use Checkouts to see the current holder. Server exception locations list the exception class and the last eight frames with file, line and function. Browser errors show the error type and bundle position when available.
4. For a work order, compare the checkout with the live round, Production’s next actor and the merge queue. Inspect the actual reply only in the authorized review or inbox. Follow the [code path and checks](architecture/README.md#status) before changing anything.
5. After a correction, refresh Checkouts. A subsequent scan closes a previously detected issue when it observes the corrected claim. A recurrence receives a new entry. Logging itself never advances work or acknowledges an answer.

## Sources and codes

| Source | What to check |
| --- | --- |
| HTTP | API requests and HTTP errors. `HTTP_403` indicates denied access, `HTTP_409` indicates a conflict and `SERVER_EXCEPTION` means unexpected server failure. Successful health checks, static files and log searches are omitted. |
| MCP | Registered tool name and effective outcome. An HTTP 200 can carry `MCP_409` or a JSON-RPC error. `RPC_32602` means invalid arguments. `RPC_32603` indicates an internal tool error. |
| Browser | `UI_RENDER`, `UI_EXCEPTION` and `UI_REJECTION` identify rendering errors, uncaught errors and rejected promises. Reports require a signed-in browser and a reachable server. Each page load sends at most five reports. |
| Order | `STATE_ORDER_UNKNOWN` means a work order could not be classified. Check its imported status and stored stage. Refresh Production after correcting the source. |
| Handoff flags | `flag_raised`, `flag_changed` and `flag_resolved` track what producers observed during setup and briefing. |
| Checkout | A visible checkout could not be classified. The Checks table below describes each code. |
| Background | `BACKUP_FAILED` points to a scheduled backup failure. Check Server Storage. Listener failures and kit update reports arrive on HTTP routes with `DELIVERY_FAILED` or `KIT_UPDATE_FAILED`. |

### Checks for a Stuck checkout

| Code | Check |
| --- | --- |
| `CHECKOUT_NO_REVIEW` | The reservation says it was submitted but has no linked review. Confirm what was actually submitted. |
| `CHECKOUT_ORDER_MISMATCH` | Verify that the submitted round belongs to the same game and work order. |
| `CHECKOUT_REVIEW_MISSING` | The linked ID has no review in this game. Check the original submission. |
| `CHECKOUT_REVIEW_STALE` | Compare the linked review with the current round of that work order and discussion. Check explicit replacements. |
| `CHECKOUT_STATUS_UNKNOWN` | Inspect the stored review status and the deployed version. Add a tested mapping for a newly supported status. |

An active reservation without a submission is **Checked Out**. Only a current `needs_review` round is **Awaiting Review**. A Pow Wow, answer, requested change or approval is shown separately. An eligible, human-approved commit appears in **Merge Queue**. None of these states grants transfer or merge authority.

### Trace one flag across producers

In **Admin & Sharing → Logs**, choose the game and select **Handoff flags** under **Source**. Search by work order, flag code, observer username (`@robin`), harness, `user:42`, `key:7` or request ID. The API equivalent is `GET /api/admin/logs?project=stream&source=handoff`. Copy the request ID and select **All sources** to find the setup or brief that detected a change.

Each row records the observing account and numeric user and key IDs. A registered producer also has a harness name. ReviewStudio records these at observation time, so later profile edits leave the event intact. An unregistered harness stays blank. The checkout holder and key are shown separately when a flag has a checkout. **Observed by** identifies who saw the change. State history can help identify the earlier action that caused it.

| Event | Meaning |
| --- | --- |
| Flag raised | The first successful setup or brief to observe the flag. A recurrence after resolution also raises it. |
| Flag changed | The same issue has a new code, holder, checkout, checkpoint, set of feedback IDs or prerequisites. Compare **Before** and **After**. |
| Flag resolved | The next scan covering that work order no longer finds the issue. The row retains the previous code and evidence. |

A different observer or a repeated scan does not create another flag event. Separate worker runs can raise independent flags on the same work order. A department-limited scan can raise a visible issue. It cannot clear a flag or remove evidence from an incomplete view. Older responses cannot roll a newer observation back. **Checkout** and **Order** still record the underlying integrity problems separately.

These timestamps describe detection. A flag that appears and clears between scans can go unobserved. Pre-upgrade events retain only the information originally captured. The [handoff log tests](../backend/test_handoff_log.py) cover concurrent scans, partial access and recovery.

### Handoff flags for incoming producers

Every `get_game_setup` response includes `handoff_flags`. The next `get_producer_brief` refreshes them in `startup.handoff_flags` before the producer requests work. These are live checks of persistent records, scoped to the game and producer permissions. A producer sees them even with an empty inbox. Reading the list never dismisses a flag or assigns the work. The list is part of the startup revision, so a changed handoff invalidates an earlier request token.

| Code | How to respond |
| --- | --- |
| `STATE_APPROVED_CHECKOUT_CLOSED` | The current approval of a commit arrived after the submitting checkout closed. A managed order still has that pending reply and no active holder or verified merge. Inspect the approved revision and integration evidence. Taking a new checkout clears the missing-holder condition. It cannot carry the earlier approval into the merge queue. |
| `WORKER_INTERRUPTED` or `ORDER_INTERRUPTED` | Inspect the last saved progress and remaining checks. Get the assignment if you hold the checkout. Ask the human for a transfer when needed. |
| `WORKER_UNCONFIRMED` | A running or checkpointed role has no recent progress signal. Verify whether work is still running before retrying. A fresh progress report clears this warning. |
| `CHECK_INTERRUPTED` or `CHECK_UNASSIGNED` | A check still needs a worker after an abandoned run or lacks a reviewer. Verify the required evidence and assignment. |
| `DEPENDENCY_RECHECK` | The prerequisite is done but the confirmed link remains open. Verify the dependency and resolve it explicitly when satisfied. |

Checkout errors also appear as Stuck flags. Other handoff flags preserve the work order’s normal status. The [two-producer test](../backend/test_handoff_flags.py) checks recovery, privacy, restart and repeat reads.

### Producer session errors

ReviewStudio checks every named work order when a producer requests a session, when the owner approves it and when the producer starts it. Each check uses the intended holder’s user ID and key ID. A conflict blocks the whole operation. A failed approval leaves the request pending. A failed start leaves the grant unused, with its original expiry. The diagnostic entry identifies the conflicting order and checkout when available. An empty scope reserves no orders. Ordinary checkout rules continue to apply.

| Code | Recovery |
| --- | --- |
| `SETUP_REQUIRED` or `STARTUP_REQUIRED` | Follow [mandatory producer startup](../kit/TEAM.md#mandatory-producer-startup) for the same game and key. |
| `STARTUP_STALE` | Refresh the brief and inbox. Check for a changed assignment, response, request, merge or grant. |
| `SESSION_OVERLAP` | Inspect the existing pending request and select only uncovered work. |
| `SESSION_RESERVED` | Check who holds the work. Only a human can transfer it. |
| `SESSION_STUCK` | Check the order and any checkout for a Stuck error before retrying. |

### Conflicting review decisions

An official response with any Pow Wow selection records `pow_wow` for the review and feedback. The assigned producer sees `discuss` in the brief and inbox. A different button choice is retained in `submitted_decision` for audit. Clearing the selections and submitting fresh feedback ends the discussion. An advisory comment cannot change the official outcome. See the [discussion test](../backend/test_discussion.py).

SQLite rejects a contradictory official feedback write with `STATE_POW_WOW_REQUIRED`. Check the request ID and the submitted answer flags before retrying. At upgrade, ReviewStudio reconciles the latest official feedback for open Pow Wows and records each correction in State history.

## Trace a change in State history

Open **Admin & Sharing → Logs → State history**. Select the game, then search for a work order, milestone, feature or request ID. **Game checks** shows current problems for the whole game, independently of the history filters. Click an issue to include installation records and search for the affected item. **Trace request** opens the matching diagnostic log while it is retained.

The [shared card diagram](architecture/README.md#statehistory) follows a write through SQLite and back to the views. A work order in **Merge Queue** can have an **Approved** review and a reservation stored as `in_review`. Those records describe the verdict and the held checkout. Production, Dependencies, Roadmap, Checkouts and Reviews use the same current work order card. The journal tracks the underlying records. A derived badge can change when a related record changes or a signal expires.

| If you see | What to inspect |
| --- | --- |
| `STATE_SUBMISSION_REQUIRED` | A heartbeat cannot place a checkout in review. Verify the submitted review ID and matching work order. Use the normal submission flow. |
| `STATE_REVIEW_REFERENCED` | A live checkout or verified merge still references the review. Inspect that relationship before moving or deleting it. |
| `STATE_APPROVAL_REQUIRED` or `STATE_MERGE_UNVERIFIED` | Check the review, evidence, eligible commit, merge lock and verified main revision. Approval alone cannot prove integration. |
| `STATE_ORDER_VERSION`, `STATE_LINK_VERSION` or `STATE_TARGET_VERSION` | Reload the record and compare the new version with the edit. |
| `STATE_PARENT_UNCONFIRMED` or `STATE_MILESTONE_IN_USE` | Check the current milestone, priority and confirmed features before changing the plan. |

The [stream registry](../backend/state_tracking.py) covers 25 workflow tables, including orders, checkouts, roadmap editions and links, decisions, reviews, workers, grants and deliveries. Entries record identifiers, states and versions where available. A version or assignment change can repeat the same state. Free-form backlog text, notes, review content and credentials stay out of the journal. Installation entries capture the initial observation. No earlier timeline is reconstructed.

The state journal lives in the game database, shares its transaction and backup, and lasts until the game is deleted. Rollback removes the attempted change and its entry. Direct database edits can lack a request or user ID. The administrator endpoint `GET /api/admin/state-history` requires a browser session and a `project`. Optional filters are `stream`, `q`, `baseline`, `before` and `limit` (up to 150). Use `next` as the next page’s `before` value. See [database rules](../backend/state_rules.sql) and [regression tests](../backend/test_state_tracking.py).

## Data handling and limits

The [diagnostics module](../backend/diagnostics.py) keeps a separate SQLite database named `diagnostics.sqlite` in the configured data directory. Writes run independently of game transactions. A failed write reports `DIAGNOSTICS_WRITE_FAILED` to the server log. On each write, rows older than 14 days and rows outside the latest 50,000 entries are pruned. The scheduled application backup covers the game database and media. The separate diagnostics database is excluded.

The log stores operation names, versions, authenticated usernames, numeric identifiers, timestamps, elapsed time, outcomes and code locations. Handoff events also store registered harnesses and structured evidence references. The comparison cache keeps the last observed flags by game and work order, with stale records pruned on producer scans. Computer names, API key labels and handoff text are excluded. It omits credentials, request and response bodies, query strings, review prose, exception messages and local variables. Browser and API access to `GET /api/admin/logs` requires the site administrator’s browser session. The endpoint accepts `project`, `source`, `level`, `q`, `before` and `limit` (up to 200). Its pagination cursor is `next`. Agent keys and share links cannot read the log.

Diagnostics record observations from the installed version onward. A stopped server, failed network request, crash before reporting or storage outage can leave a gap. Use the production records for ownership and approvals. See [diagnostic tests](../backend/test_diagnostics.py) and [startup tests](../backend/test_producer_startup.py) for reproducible cases.
