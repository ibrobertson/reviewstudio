# Agent Entrypoint

This repo uses the **ReviewStudio** game dev kit (`http://your-hub:8085`). Any AI model or harness (Claude, Gemini/Antigravity, OpenCode, Codex) should start here:

## Start-of-Session Checklist (Producer)
1. **Read project rules:** Read `CLAUDE.md`, `docs/README.md`, `docs/studio/ROADMAP.md`, and `docs/studio/BOARD.md` (and `git pull` first).
2. **Pull human feedback from ReviewStudio:**
   ```bash
   python3 <kit>/tools/send_review.py --game "<Game>" --collect
   ```
   (Or inspect `http://your-hub:8085/api/agent-guide` for direct HTTP/MCP endpoints.)
3. **Check live studio state:**
   ```bash
   python3 <kit>/tools/board.py
   python3 <kit>/tools/board.py --attention
   ```
4. **Spin up department subagents (Producer workflow — any AI harness):**
   - Only one Producer session should publish ReviewStudio reviews, triage `docs/studio/inbox/`, update `BOARD.md`, and merge to `main` at a time.
   - As Producer, delegate department work orders: create one `git worktree` per work order (`git worktree add ../<repo>-wo### -b wo-###`) and spin up **as many independent registered agents as capacity permits** (never two editing the same folder in `CLAUDE.md`'s ownership map; no nesting).
   - **Role prompts:** check `.claude/agents/<role>.md` first (game override), else `<kit>/agents/<role>.md` (roles: `designer`, `gameplay-engineer`, `systems-engineer`, `artist`, `tech-artist`, `art-director`, `sound-designer`, `qa`, `code-reviewer`).
   - **How to spawn per harness:**
     - **Claude Code:** `Agent` tool (`subagent_type: "<role>"`, `run_in_background: true`).
     - **Gemini / Antigravity (`agy`):** `define_subagent` (`Name: "<role>"`, `Description` from frontmatter, `SystemPrompt` = role file body, `EnableWriteTools: true` — `false` for `code-reviewer`) → `invoke_subagent` (`TypeName: "<role>"`, `Role: "<Role> (WO-###)"`, `Prompt: ...`).
     - **OpenCode:** `task` tool (`subagent_type: "<role>"`, linked into `~/.config/opencode/agents/` by `<kit>/tools/install.sh`).
     - **Codex / other harnesses:** native subagent/worker tool with the role file body as instructions and the worktree path as working directory.
   - **Worker prompt:** `Work order: <worktree>/docs/studio/work-orders/WO-###-<slug>.md. Worktree: <worktree>. Follow your work-order protocol, run required verification gates, and write your report to docs/studio/work-orders/reports/WO-###-r<N>-<role>.md (linked under ## Reports in the work order).`
5. **Publish reviews to ReviewStudio (Producer):**
   Subagents prepare full-size media (grouped as `Subject > view`), clips, audio files, captions, and plain-English question drafts in their report; the Producer publishes them:
   ```bash
   python3 <kit>/tools/send_review.py --game "<Game>" --dept <dept> --agent <role> --work-order WO-### \
     --topic "<exact work order title>" --round "Round <N>" --note "<what changed and what to evaluate>" \
     --ask "<question> || <option> || *<proposed option>" \
     file1.png:"Subject > view"
   ```
   Always share the returned ReviewStudio URL with the human, then free the subagent onto independent work while awaiting the reply.
