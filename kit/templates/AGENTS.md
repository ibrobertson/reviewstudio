# Agent Entrypoint

This repo uses the **ReviewStudio** game dev kit (`http://your-hub:8085`). Any AI model or harness (Claude, Gemini/Antigravity, OpenCode, Codex) should start here:

## Start-of-Session Checklist (Producer)
1. Read game rules and the kit producer skill. Read `get_game_setup` and check your registered machine. Follow TEAM.md under Interactive work for direct requests when enabled. Use the compact `get_producer_brief` for these, full startup for supervised runs and `get_inbox` for replies.
2. Check authorization, roadmap dependencies and live workers. Reserve the checkout, branch and paths.
3. Call `get_assignment(project, claim_id, expected_key_id)` at checkout, resume and handoff. Use ReviewStudio briefs, editions and decisions wherever migrated. Local copies are archives.
4. Dispatch using the shared kit protocol in `TEAM.md`.
   - As Producer, delegate department work orders: create one `git worktree` per work order (`git worktree add ../<repo>-wo### -b wo-###`) and spin up **as many independent registered agents as capacity permits** (never two editing the same folder in `CLAUDE.md`'s ownership map; no nesting).
   - **Role prompts:** check `.claude/agents/<role>.md` first (game override), else `<kit>/agents/<role>.md` (roles: `designer`, `gameplay-engineer`, `systems-engineer`, `artist`, `tech-artist`, `art-director`, `sound-designer`, `qa`, `code-reviewer`).
   - **How to spawn per harness:**
     - **Claude Code:** `Agent` tool (`subagent_type: "<role>"`, `run_in_background: true`).
     - **Gemini / Antigravity (`agy`):** `define_subagent` (`Name: "<role>"`, `Description` from frontmatter, `SystemPrompt` = role file body, `EnableWriteTools: true` — `false` for `code-reviewer`) → `invoke_subagent` (`TypeName: "<role>"`, `Role: "<Role> (WO-###)"`, `Prompt: ...`).
     - **OpenCode:** `task` tool (`subagent_type: "<role>"`, linked into `~/.config/opencode/agents/` by `<kit>/tools/install.sh`).
     - **Codex / other harnesses:** native subagent/worker tool with the role file body as instructions and the worktree path as working directory.
   - Pass the verified `reviewstudio.assignment` package with the worktree. Workers fill `result_template` and return evidence. The producer uses `submit_department_result` before review preparation.
5. **Publish reviews to ReviewStudio (Producer):**
   Subagents prepare full-size media (grouped as `Subject > view`), clips, audio files, captions, and plain-English question drafts in their report; the Producer publishes them:
   ```bash
   python3 <kit>/tools/send_review.py --game "<Game>" --dept <dept> --agent <role> --work-order WO-### \
     --topic "<exact work order title>" --round "Round <N>" --note "<what changed and what to evaluate>" \
     --ask "<question> || <option> || *<proposed option>" \
     file1.png:"Subject > view"
   ```
   Always share the returned ReviewStudio URL with the human, then free the subagent onto independent work while awaiting the reply.
