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
   - **The [review editor](skills/review-editor/SKILL.md) clears prepared
     media and deliveries, including revisions.** Dispatch it independently to check prior answers,
     inspect the evidence and supply final copy. Relay missing evidence requests
     to the owner. Escalate invalid results to the producer.
   - **The Producer is the sole publisher and collector.** It sends plain questions directly and publishes
     READY evidence packages to ReviewStudio (`send_review.py`), links the
     review ID in the work order, frees the subagent onto independent work,
     reads `get_inbox` and routes the refreshed `get_assignment` result to
     the registered department. Reserve `--collect` for legacy records.
2. **Team / direct MCP mode (collaborators or standalone agents):**
   - Individual agents pick up checkouts, submit rounds, and coordinate via MCP
     or `review_listener.py`. See [TEAM.md](TEAM.md).

---

## What the human sees in ReviewStudio

- **Needs You**: open reviews, decisions and Pow Wow topics.
- **Producer follow-ups** collects automatic work-order alerts separately.
  They require no response. Investigate prior answers and current evidence.
  For a remaining creative choice, send a short review with one simple
  question per decision, enough context to compare the options and a
  recommendation. Show the result for visual or gameplay judgments.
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

## Work order titles and review rounds

Use the same three fields across harnesses, departments and handoffs.

| Field | MCP / HTTP | send_review.py | Rule |
|---|---|---|---|
| Work order title | `title` | `--topic` | Copy assignment `order.title` exactly. Use the heading without the WO number only for offline Git. Keep it through acceptance. |
| Review round | `round_label` | `--round` | Start at `Round 1`. Advance for each new iteration. A companion view can share the number, e.g. `Round 2 · Fixed view`. |
| Review description | `note` | `--note` | Say what changed and what needs evaluation. For the first round, describe what is ready to review. |

Keep the WO number in `work_order` and preserve the existing approval thread
(`thread_key`). If past review titles differ, use the current WO title for
future submissions. Standalone reviews can use a short descriptive title.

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
  --topic "<exact work order title>" \
  --note "<what changed and what decision is needed>" \
  --ask "<plain-English question> || <option A> || *<recommended option B>" \
  shot_a.png:"Subject > side view" shot_b.png:"Subject > game camera" \
  --attach <supporting scripts or docs>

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

## Interactive 3D reviews

For original 3D assets and scenes, publish a self-contained `.glb` as soon as
the stage pre-check passes. The director can orbit, zoom and mark a captured
view while renders run. The producer publishes in studio mode. Keep the
existing approval stages and use the same thread and clear round labels.

| Stage | What the director receives |
|---|---|
| Blockout | An interactive model for silhouette, proportions and scale. Send it before waiting for polished renders. |
| Refinement | A fresh GLB for each changed version. Include the materials available so far and explain any simplifications. |
| Final art approval | The matching GLB and finished, full-size renders from fixed cameras. Judge lighting and surface finish from the renders. |
| Integration | After approval, show matched in-game screenshots and a short gameplay clip from the player's camera. |

The viewer turns the model slowly on its own, so a director who just watches
still sees every side. They can untick **Auto-rotate** to stop it, and the site
remembers that choice in their browser.

Animations stored in the GLB play by themselves: export the actions or NLA
tracks in the `.glb` and give each clip a plain name, such as "Swim" or
"Strike". The viewer shows Play/Pause, a restart button and, for several
clips, a list to choose from. Keep using a video clip for motion that exists
only in the engine: shaders, physics, procedural or in-game animation, and
anything that depends on the player's camera.

Use positional media arguments for GLBs. A Blender file or ZIP can accompany
the review as a download. ReviewStudio cannot open a model inside a ZIP in
the viewer. Put `--attach` last because it consumes subsequent filenames.

```bash
# Early shape review, from the game repository
python3 "$KIT/tools/send_review.py" --game "Example" --dept art --agent artist \
  --work-order WO-123 --thread pine --round "Round 1" --topic "A pine tree for the riverbank" \
  --note "The crown is blocked in. Rotate the tree to check the gaps between branches." \
  --ask "How full should the crown be? || *Keep the gaps || Add branches" \
  "art/build/pine.glb:Pine > Orbit the tree"

# At final art approval, after the previous shape decisions
python3 "$KIT/tools/send_review.py" --game "Example" --dept art --agent artist \
  --work-order WO-123 --thread pine --round "Round 3" --topic "A pine tree for the riverbank" \
  --note "Added bark and needle colours. Check how the tree fits the riverbank." \
  --ask "Keep this tree for the riverbank? || *Yes || Revise the colours" \
  "art/build/pine.glb:Pine > Orbit the tree" "art/build/bank.png:Pine > Bank view" \
  --attach art/build/pine.zip
```

Open the published review and check that the model loads, rotates and frames
the subject. If renders arrive while a decision is open, send a clearly
labelled companion in the same thread without `--supersede` or a duplicate
question. Keep the original answer link active. Use `--supersede` only when
a new decision replaces the pending one. If an effect only exists in the
engine, explain the limitation and show it in a clip.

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
  `request_handoff`, `get_producer_brief`, `get_my_work`, `get_team_activity`), work discovery
  (`list_available_work`, `list_reviews`, `list_tickets`, `get_review`),
  key-scoped inbox (`get_inbox`, `ack_inbox`), `post_reply`, `file_ticket`,
  `create_work_order`, `get_work_order`, `edit_work_order`, legacy `next_work_order`, text-only `submit_for_review`, and lead merge-queue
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
