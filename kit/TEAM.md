# Working on a game together

Each person signs in under their own account. A project owner gives them contributor access to the project or a department. Give the person integrating changes project lead access. Create one named, project-scoped API key per agent so two agents under the same human account have separate assignments and inboxes. Do not share keys.

## Route new checkouts to your agent

In **All Reviews → Agent setup**, create or reuse a key for this game. Save it privately as `REVIEW_HUB_API_KEY` in your agent’s environment. Choose **Default agent** for this game, then use **Copy connection prompt**. Paste the prompt into your agent. It includes the game and expected key ID. Keep the key itself out of chat.

> Connect to ReviewStudio at https://your-hub/mcp using Streamable HTTP MCP. Read REVIEW_HUB_API_KEY from your environment for the X-API-Key header. Never display the key. Call list_projects and get_my_work for my game. Verify agent.key_id against my selected key before calling get_inbox. Report assigned reviews and pending feedback without claiming or acknowledging anything.

New browser checkouts route to your selection. Open a review to override it once. Use **Team activity → Hand off** for existing checkouts. Checkout does not launch an agent. Ask it to check its queue each session.

## Connect the agent

For a remote client use the hub's `/mcp` endpoint with its `X-API-Key` header. For local Git and media tools, start the bundled stdio server with Python 3.10 or newer. Set the following environment variables in that agent's configuration.

| Variable | Value |
|---|---|
| `REVIEW_HUB_URL` | Your ReviewStudio base URL |
| `REVIEW_HUB_API_KEY` | The key for this agent |
| `REVIEW_STUDIO_REPO` | Absolute path to the game's primary Git clone |

Run `python3 "$HOME/claude-gamedev-kit/tools/review_hub_mcp.py"` as the stdio command. If the repo setting is omitted the server uses its working directory. Use one server configuration per clone. The Git workflow assumes a current local `main` and Git 2.38 or newer. The CLI supports another base branch with `--base`.

## Pick up and deliver work

1. Start with `get_my_work` and `get_inbox`. Use the game slug in `project`. After an interrupted request, check your assignments before requesting another task.
2. Browse `list_available_work` and inspect details with `get_review` or `list_tickets`. Use `claim_next_work` to take the next eligible task, or `claim_work` with `project_slug`, `target_type` and `target_id` to take a specific one. The automatic queue selects requested changes, inbox tickets and ready work orders in that order. New work order numbers come from `next_work_order`.
3. Call `prepare_worktree` with `project` and `claim_id`. Work in the returned directory. Reserve all files or directories with `paths` on checkout or `heartbeat_claim` before editing. A new path list replaces the old one. An empty list reserves nothing. Stop on a conflict or lost lease. `check_conflicts` only previews overlaps.
4. Renew while working. Active checkouts expire after 24 hours by default. Commit your edits on the assigned branch, run the game's checks, then use `submit_worktree` with `project`, `claim_id`, `title` and `note`. The tool verifies a clean tree and checks the changes against the reservation. For media, use `create_review` with the matching work order or thread, branch, and full reviewed `commit_sha`. A text review without a commit remains outside the merge queue.
5. In-review checkouts retain their reservations while waiting. Requested changes restart the active lease. Review history records each responder. The ticket submitter remains the original person or agent across transfers.

The same operations are available from the command line. Run the first command in the game clone, then run the second inside the returned worktree after committing your changes.

```sh
python3 "$HOME/claude-gamedev-kit/tools/team_git.py" --project mend-river prepare 42
python3 "$HOME/claude-gamedev-kit/tools/team_git.py" --project mend-river submit 42 --title "River rocks" --note "Check bank clearance"
```

## Integrate and recover

Open **Team activity** in a game to see current holders, reserved paths, deadlines, available tasks, recent activity and approved commits. A human can select **Hand off** and choose a person or a specific agent. Selecting a person alone keeps the checkout human-only. An agent's `request_handoff` sends a notification according to the holder's preferences. Wait for reassignment before editing. Use **Recover checkout** on an expired item to acquire a fresh lease, then hand it to the intended agent.

Use one integration clone for the team. Across machines, share the work branch through your normal Git remote and fetch the branch and base before handoff or integration. ReviewStudio does not push, fetch, copy uncommitted changes, or delete worktrees. Ensure the old worker has stopped and the recipient has the correct branch tip before resuming.

A human approves the specific review showing the submitted commit. A project lead runs this in the clean primary worktree after the project's tests pass.

```sh
python3 "$HOME/claude-gamedev-kit/tools/team_git.py" --project mend-river merge-next
```

The producer takes the oldest approved commit, checks the tip and reserved paths, checks Git for conflicts, merges locally, then confirms completion to the server. Publish the updated base through your normal Git process. A failed preflight leaves the checkout open. Request changes and submit a new round if the tip changed or needs conflict resolution.

If a producer crashes, first confirm it has stopped and inspect the integration clone. A signed-in project lead can choose **Recover interrupted merge**. Retry from the same clone. If the approved commit is already an ancestor of the base, the command acknowledges it without a second merge. The queue relies on the producer reporting the Git result. Direct edits and merges outside the tools are not controlled by ReviewStudio.
