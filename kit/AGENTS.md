# Agent Entrypoint (ReviewStudio Game Kit)

This file is the universal entrypoint for **any AI model or harness** (Claude Code, Gemini/Antigravity, OpenCode, Codex, or scripts) working with the ReviewStudio game dev kit.

For connected games use the [generated handoff and studio history](skills/producer/SKILL.md#generated-handoffs-and-studio-history).
Use MCP for migrated backlogs, orders and reports. All file-based board,
report, backlog and handoff steps below apply only to Git-managed records.

## Core Docs (read in order)
1. **`WORKFLOW.md`** — master guide for how games move from brief to release.
2. **`STUDIO.md`** — studio roles (producer, review editor and department agents), gates, worktrees, and the art rule.
3. **`REVIEW-SITE.md`** — how the Producer publishes ReviewStudio reviews and collects feedback.
4. **`SETUP.md`** — machine roles (`ENGINE_HOST`, `REVIEW_STUDIO_URL`) and remote Godot/Blender runners.

## Temporary files for a work order

Use [temporary development storage](docs/DEVELOPMENT-STORAGE.md) for generated caches and frame sequences. For interactive work, set `REVIEW_STUDIO_PROJECT` and `REVIEW_STUDIO_WORK_ORDER` to the current game and order before capture. Place numbered frames in `$REVIEW_STUDIO_SCRATCH/frames/<take>/` and final evidence outside scratch. For custom RGB sequences, keep a verified lossless video and use the storage tool to seal the take.

## Producer queue

Start with [where studio knowledge lives](STUDIO.md#where-studio-knowledge-lives).
Every harness follows the same ownership and migration rules.

Start with [the producer session procedure](skills/producer/SKILL.md#production-sessions-in-reviewstudio) and the [queue procedure](docs/REVIEW-QUEUE.md). For legacy board records, follow these additional steps. Check `tools/board.py --audit` after new evidence and `--parallel N` as slots free up. Publish the current board even when `--handoff` finds work to route. Use ReviewStudio for decisions. Avoid repeating the queue in chat.

Use MCP `list_documents` and `get_document` for the game brief, design and department guides. Check the latest edition and its owner decision. A matching library record takes precedence over an archived Git copy. See [the producer procedure](skills/producer/SKILL.md#document-library).

## Team games

Follow the [delivery and handoff checks](TEAM.md#delivery-and-handoff-checks).
Read `workflow.review` before publishing and `workflow.integration` before merging.

Every producer passes the assignment’s `result_template` to the worker and
records its return through `submit_department_result`. Follow
[Returning department results](TEAM.md#returning-department-results).

Read [TEAM.md](TEAM.md) before dispatching. Use a distinct key per agent. At startup read `get_game_setup` for the selected game and key, check the registered harness and computer, and use its /kit roles and checks. Stop on mismatches. For directly requested work check [direct requests](TEAM.md#direct-requests) first. Complete [supervised startup](TEAM.md#supervised-startup) before requesting a session and use `get_assignment` for every checkout, transfer and resume, and reserve paths before editing. Use `prepare_worktree` and `submit_worktree` in the local MCP adapter. The producer integrates approved commits with `team_git.py --project <slug> merge-next`.

## ReviewStudio (Human ↔ Agent Interface)
- For every linked review, [reuse the exact work order title](REVIEW-SITE.md#work-order-titles-and-review-rounds). Keep the WO number separate. Identify the iteration in `round_label` and explain what changed and what to evaluate in `note`.
- Ask plain questions directly under the work order. Save routine progress there. Use the read-only [review editor](agents/review-editor.md) to clear prepared media and delivery packages, including revisions.
- Live server: **`http://your-studio:8085`** (configured via `REVIEW_STUDIO_URL` and `REVIEW_STUDIO_API_KEY` in `~/.config/claude-gamedev-kit/hosts.env` or the environment; never display the key).
- **MCP access:** connect to `POST <REVIEW_STUDIO_URL>/mcp` (header `X-API-Key`) for remote queue, checkouts, inbox, replies, tickets, and merge-queue tools; run `python3 ~/reviewstudio/kit/tools/reviewstudio_mcp.py` as a local stdio MCP server to add `create_review` (local media uploads), `prepare_worktree`, and `submit_worktree`. Use `get_producer_brief` to verify `agent.key_id` before `get_inbox` / `ack_inbox`.
- Full self-describing HTTP API & workflow cheat sheet for any agent:
  ```bash
  curl -s http://your-hub:8085/api/agent-guide
  ```
- Legacy Git workflow only. For managed work use [the shared assignment](TEAM.md#one-assignment-per-checkout).
  ```bash
  KIT="${KIT:-$HOME/reviewstudio/kit}"  # Set KIT to your installed copy if different
  python3 "$KIT"/tools/send_review.py --game "<Game>" --collect --mine   # pull human answers, redlines, decisions, tickets
  python3 "$KIT"/tools/send_review.py --game "<Game>" --watch     # stream live ReviewStudio events (SSE)
  python3 "$KIT"/tools/send_review.py --game "<Game>" --board     # publish studio board & roadmap
  python3 "$KIT"/tools/board.py --attention                       # list everything waiting on the human
  ```

## Skills & Agent Definitions
- Role instructions live in `agents/*.md` (`designer`, `gameplay-engineer`, `systems-engineer`, `artist`, `tech-artist`, `art-director`, `sound-designer`, `qa`, `code-reviewer`). A game repo may override any role in `.claude/agents/<role>.md`; the game's override wins.
- Procedures live in `skills/<name>/SKILL.md` (especially `skills/producer/SKILL.md` for session orchestration and `skills/pow-wow/SKILL.md` for live discussions).
- Run `bash tools/install.sh` (or `tools/install.ps1` on Windows) after `git pull` to link skills and agents into `~/.claude`, `~/.gemini/config`, `~/.config/opencode`, and `~/.agents`.

## Spawning Department Subagents (Any AI Harness)
When acting as **Producer**, do not implement department work orders yourself — spin up **as many independent registered agents as capacity permits**, each in its own isolated `git worktree` (`git worktree add ../<game>-wo### -b wo-###`), never two touching the same ownership folder, and never nested (subagents report back to the Producer):

Use only [registered studio roles](STUDIO.md#registered-studio-roles) for every subagent, including read-only tasks. Follow the [producer dispatch rules](skills/producer/SKILL.md#dispatch). Put assignments in prompts and report agents by registered role. Creating a new role requires explicit creative director approval.

1. **Resolve the role prompt:** check `<game>/.claude/agents/<role>.md` first; fall back to `<kit>/agents/<role>.md` (or `~/.agents/agents/<role>.md`).
2. **Dispatch using your harness's subagent tool:**
   - **Claude Code:** `Agent` tool with `subagent_type: "<role>"`, `run_in_background: true`.
   - **Gemini / Antigravity (`agy`):** call `define_subagent` once per needed role (`Name: "<role>"`, `Description` from frontmatter, `SystemPrompt` = full role file body, `EnableWriteTools: true` — or `false` for read-only `code-reviewer` and `review-editor`), then `invoke_subagent` (`TypeName: "<role>"`, `Role: "<Role> (WO-###)"`, `Prompt: ...`). Multiple `invoke_subagent` calls run concurrently in the background.
   - **OpenCode:** `task` tool with `subagent_type: "<role>"` (reads `~/.config/opencode/agents/<role>.md`).
   - **Codex / other harnesses:** use the harness's native worker/subagent tool, passing the role file contents as its system/role instructions and the worktree path as its working directory.
3. For ReviewStudio orders pass the current brief revision, WO, checkout, exact feedback, permitted paths and verification gates. For Git orders use the legacy worker prompt below.
   `Work order: <worktree>/docs/studio/work-orders/WO-###-<slug>.md. Worktree: <worktree>. Follow your work-order protocol, run required verification gates, and write your report to docs/studio/work-orders/reports/WO-###-r<N>-<role>.md (linked under ## Reports in the work order).`

## Multi-Model Coordination
- Each producer handles its own checkouts and routed answers. One director-approved session coordinates broader production. Serialize shared integration and legacy board writes.
- **Workers use isolated worktrees** (`git worktree add ../<game>-wo### -b wo-###`), write their report + review package (media, subject captions, plain-English question drafts) to `docs/studio/work-orders/reports/WO-###-r<N>-<role>.md`, and hand it back to the Producer to publish. (In standalone/team MCP mode without a local Producer, follow `TEAM.md`.)
