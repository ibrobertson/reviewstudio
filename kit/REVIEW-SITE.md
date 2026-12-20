# ReviewStudio: where the human and the studio meet

**ReviewStudio** is the main interface between the human creative director and
the studio's agents. Everything the human needs to see, hear, play, decide, or
redline goes to ReviewStudio — never just a file path in chat. Chat is for
conversation; ReviewStudio is the record.

Every game has its own project on the ReviewStudio server (`REVIEW_STUDIO_URL`,
authenticated with `REVIEW_STUDIO_API_KEY`, stored privately in
`~/.config/claude-gamedev-kit/hosts.env` or the environment).

---

## Who publishes and who collects

There are two ways agents connect to ReviewStudio:

1. **Studio mode (Producer + department subagents — default for a studio session):**
   - **Department subagents prepare review packages** (full-size images, clips,
     audio files, subject-grouped captions, and plain-English `--ask` drafts)
     and link them in their work-order report. Subagents do **not** run
     `send_review.py` or `--collect`.
   - **The Producer is the sole publisher and collector.** It checks plain
     English, publishes the review to ReviewStudio (`send_review.py`), links the
     review ID in the work order, frees the subagent onto independent work,
     watches/collects human replies (`--watch` / `--collect`), and routes each
     reply back to the right subagent.
2. **Team / direct MCP mode (collaborators or standalone agents):**
   - Individual agents pick up checkouts, submit rounds, and coordinate via MCP
     or `review_listener.py`. See [TEAM.md](TEAM.md).

---

## What the human sees in ReviewStudio

- **Needs You**: every open review waiting on a decision, Pow Wow topics, and
  stuck work.
- **Department areas** (`design`, `engineering`, `systems`, `art`, `tech-art`,
  `audio`, `qa`, `pipeline`, `release` from `review-site/departments.json`):
  each department's open work orders, backlog, and reviews, newest first.
- **Review pages**: title, round history, plain-English summary, the
  **Your answers** form (`--ask` options with the proposed option preselected,
  Other, comment box, and **Pow Wow** checkbox), media gallery, attachments,
  and inline replies.
  - **Images**: full-size, grouped into subject galleries (`Subject > view`).
    Clicking opens full-screen markup (Draw, Highlight, Text, Comment); saved
    redlines composite automatically on the server.
  - **Clips**: loop muted; clicking opens controls, speed (`1/4x`, `1/2x`, `1x`),
    frame stepping (`,` `.`), timestamped comments, and **Annotate Current
    Frame** to draw redlines on a paused frame.
  - **Audio**: playable audio cards at the top of the review; optional
    matching spectrograms fold behind a Graph button.
- **Roadmap / Studio Board**: milestone progress, per-department counts,
  active work orders, and filed tickets (published via `send_review.py --board`).
- **+ Ticket**: lets the human file bugs, ideas, art notes, or tasks from any
  page directly into the studio inbox.

---

## Commands (Producer, run inside the game repo)

```bash
KIT="${KIT:-$HOME/reviewstudio/kit}"   # or your installed kit path

# Publish a review (visuals, clips, audio, or text-only decision)
python3 "$KIT/tools/send_review.py" \
  --game "<Game>" \
  --dept <department> \
  --agent <owning-role> \
  --work-order WO-### \
  --thread <short-key> \
  --round "Round 1" \
  --supersede \
  --commit-sha "$(git rev-parse HEAD)" \
  --topic "<short plain-English title>" \
  --note "<what changed and what decision is needed>" \
  --ask "<plain-English question> || <option A> || *<recommended option B>" \
  --attach <supporting scripts or docs> \
  shot_a.png:"Subject > side view" shot_b.png:"Subject > game camera"

# Collect uncollected answers, redlines, decisions, and tickets into docs/studio/inbox/
python3 "$KIT/tools/send_review.py" --game "<Game>" --collect

# Stream live ReviewStudio events (SSE, zero polling) while a session is open
python3 "$KIT/tools/send_review.py" --game "<Game>" --watch

# Publish the studio board, roadmap, department numbers, and Needs You list
python3 "$KIT/tools/send_review.py" --game "<Game>" --board
```

Always share the returned ReviewStudio URL (`<REVIEW_STUDIO_URL>/?project=<slug>&review=<id>`)
with the human in chat.

---

## Rules for a good review

- **Everything the human answers is a review.** Send every decision as a review
  with `--ask` (the recommended option marked `*`); keep options short and
  plain. One decision per review is best.
- **Plain English for a non-programmer** (`STUDIO.md`, "Asking the human"):
  state what changes in the game, each option's player-visible effect and cost,
  and zero code jargon.
- **Full-size images grouped by subject — never contact sheets.** Contact
  sheets are for an agent's own checks; tiny tiles are unreadable for the
  human. Group views of one subject using `Subject > view` captions, e.g.:
  `fin_side.png:"Trout fins > side" fin_top.png:"Trout fins > top"`.
  ReviewStudio shows one card per subject and opens it full-screen with `← →`
  stepping.
- **Motion is a clip, not a row of stills** (skill `video-capture`). If stills
  also help, include a few full-size key frames as a subject gallery — never
  the contact sheet. Ensure frame 0 is the settled intended shot.
- **Audio is for listening.** Send `.wav`/`.ogg` files as review items (never
  under `--attach`), captioned with what to listen for. Optional spectrograms
  must share the sound's stem (`hammer_1.png` beside `hammer_1.wav`) so
  ReviewStudio folds them behind the Graph button.
- **Accurate captions & references.** Captions must match what is visible.
  Label third-party references `"reference (not ours)"` and never commit them
  unless their licence allows.
- **Attach context.** Use `--attach` for scripts, docs, or data behind the
  review (`--attach a.py --attach b.md` or `--attach a.py b.md`).
- **Link to the work order.** Set the work order's `Review` row to the review
  ID and its status to `waiting on user`, then publish `--board`.
- **Art pre-check first.** Every art/VFX review goes through `art-director`
  with `<kit>/docs/ART-CHECKLIST.md` before the Producer publishes it.

---

## Team checkouts, MCP & direct API

- **Remote Streamable HTTP MCP** (`POST <REVIEW_STUDIO_URL>/mcp`, header
  `X-API-Key: $REVIEW_STUDIO_API_KEY`): exposes project listing, checkouts and
  path reservations (`list_claims`, `claim_work`, `claim_next_work`,
  `heartbeat_claim`, `release_claim`, `complete_claim`, `check_conflicts`,
  `request_handoff`, `get_my_work`, `get_team_activity`), work discovery
  (`list_available_work`, `list_reviews`, `list_tickets`, `get_review`),
  key-scoped inbox (`get_inbox`, `ack_inbox`), `post_reply`, `file_ticket`,
  `next_work_order`, text-only `submit_for_review`, and lead merge-queue
  tools (`list_merge_queue`, `begin_merge`, `finish_merge`).
- **Local stdio MCP adapter** (`python3 ~/reviewstudio/kit/tools/reviewstudio_mcp.py`):
  proxies all remote MCP tools and adds `create_review` (for local media
  uploads, `subjects` galleries, `questions`, and `commit_sha`) plus
  `prepare_worktree` / `submit_worktree`.
- **Key & checkout rules:** one key per agent; `get_inbox` and `get_my_work`
  are always scoped to that key; reserve `paths` before editing (`heartbeat_claim`
  with `paths` replaces the full list); only human-approved rounds pinned to
  an exact `commit_sha` + `branch` enter the merge queue; `send_review.py --board`
  and `--watch` handle board publishing and live SSE streaming.
- Full HTTP API reference: `GET <REVIEW_STUDIO_URL>/api/agent-guide`.
- Team workflows, handoffs, `review_listener.py`, and `team_git.py merge-next`:
  see [TEAM.md](TEAM.md).
