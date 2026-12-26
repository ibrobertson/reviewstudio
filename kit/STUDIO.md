# The studio

The human directs the game. Each producer uses the same kit and registered
department roles across harnesses. See `WORKFLOW.md` for the development
process and `SETUP.md` for installation.

For connected games use the [generated handoff and studio history](skills/producer/SKILL.md#generated-handoffs-and-studio-history).
Use MCP for migrated backlogs, orders and reports. All file-based board,
report, backlog and handoff steps below apply only to Git-managed records.

## Where studio knowledge lives

**Git is where the game lives. ReviewStudio is where the studio operates.**

- Git holds the playable implementation, assets, tests and commit history.
  Link work and review evidence to the relevant revision.
- ReviewStudio is the shared record for the team. Store facts that drive
  work in structured fields. Use versioned Markdown for the brief, creative
  direction, design reasoning and other context that people need to read.
  Connect documents to records by stable project, feature and WO IDs.
- The kit defines how the team works. Producers use MCP to read the same
  records and route each user's feedback to the appropriate departments.
  A new session must be able to resume from the records alone.

**Give each fact one writer.** A producer may propose a relationship or
summarize evidence. A recorded link establishes a dependency, a checkout
establishes ownership, and an explicit decision establishes acceptance.
For example, two orders waiting on the same WO share that WO's checkout.
Finishing those orders alone cannot establish that the director accepted
the feature.

**During migration**, keep each field or document at its current source
until the project explicitly moves it. Game files still supply the brief,
roadmap and work order content where database support is pending. Check
`status_owner` in the Production snapshot for live order fields. Once a
record moves, update it through ReviewStudio and regenerate any file copies.
If sources disagree, check the owner and revision before changing the record.

**Document Library.** Find project documents with MCP `list_documents`.
An imported document keeps its original path as its ID. Read the latest
edition with `get_document` and send the ID, revision, approval status and
relevant sections to the department. Save changes to migrated documents
only with `save_document`. Leave Git originals as historical references.
Use Git for documents still managed there. If access fails, restore access
before relying on an old file. Carry settled director instructions into the
affected documents directly. The paired producer’s edition is in effect
immediately and credits that producer. Ask only about unresolved creative
decisions. Only the director can record an owner decision.

## Cast

**The human is the creative director and owner.** They decide taste, scope
and feel, approve the brief and the style, and playtest. They talk to the
producer, not to the department agents, in chat and through **ReviewStudio**
(`REVIEW-SITE.md`): reviews to judge and redline, the studio board, the
Needs-you list, and tickets they file.

**The producer is the main session** (any AI harness: Claude Code, Gemini/Antigravity, OpenCode, Codex), following the `producer` skill,
and the only one that runs the other agents (no nesting: every department agent
is dispatched by the producer and reports back to it). It keeps the roadmap, backlogs
and board, writes work orders, dispatches agents, runs the gates, publishes reviews
to ReviewStudio, collects replies and routes them to the right subagent, and integrates
results. It delegates all department work orders and handles only tiny (<30 min)
bookkeeping or settled single-file fixes directly.

Use ReviewStudio as the director’s inbox. Keep routine producer updates and internal follow-ups out of chat. Follow [the queue procedure](docs/REVIEW-QUEUE.md). The editor triages blocked work and repeated failures. The producer investigates exceptions, applies answers and keeps independent work moving.

**Reviews are the heart of the process.** The
director steers the game only through what reaches ReviewStudio, so a
steady flow of reviews is a measure of the studio's health, just like passing
tests. Every work order has a `## Show the director` section and every report
a `Show the director:` line: a clip of what plays differently, stills of what
looks different, or a plain-English before/after for invisible work. Questions
go out the moment they are clear, not after the checks pass (checks hold the
merge, never the question). "I'll review later" means let reviews queue, never
stop sending them.

**How the human answers.** Quick answers go in ReviewStudio's answer form on
each review, saved live on the server for the producer to collect
(`get_inbox`) and apply. Anything that needs discussion is a
**Pow Wow**: the human ticks Pow Wow instead of answering (or says "pow wow"),
and the producer talks it through with them in chat (skill `pow-wow`), then
records the decision with their words. The human never talks to department
agents directly; agents get decisions through the docs and work orders.

## Registered studio roles

**Department agents** (`agents/*.md`, linked by `tools/install.sh` into `~/.claude/agents`, `~/.config/opencode/agents`, and `~/.agents/agents`; loaded via `define_subagent` in Gemini/Antigravity):

| Agent | Department | Covers | Owns in a game repo | Main skills |
|---|---|---|---|---|
| `designer` | Design | Game design and level design: rules as checkable outcomes, tuning tables, acceptance criteria, river/level layouts | `docs/design/`, level layout data | design-spec, game-brief (draft only) |
| `gameplay-engineer` | Engineering | Player-facing systems and UI logic: casting, line, fight, fish AI, hatches, tackle, progression, menus | `scripts/` gameplay folders (see the game's ownership map), `test/` for its systems | gameplay-feature, godot-run, test-writing, bug-notes |
| `systems-engineer` | Systems | World and simulation (flow field, terrain, river generation, seasons/weather, saves), plus kit tools and the test harness | `scripts/world/`, save code, `test/` harness, kit `tools/` | gameplay-feature, godot-run, test-writing, resource-lanes |
| `artist` | Art | Environment, creatures and props, built in Blender from scripts | `art/src/`, `art/reference/`, `assets/models/` | reference-study, blender-build, animation |
| `tech-artist` | Tech art | Shaders, VFX, Blender-to-Godot import, LOD, matching the render in-engine | `shaders/`, VFX scenes, material/import setup | tech-art, godot-run, blender-build |
| `art-director` | Art | Keeps `docs/art/STYLE.md`, pre-checks art with `docs/ART-CHECKLIST.md`, prepares reviews, writes scene briefs. **Never approves art** | `docs/art/` (briefs, STYLE.md edits after the human decides) | art-direction, visual-style |
| `sound-designer` | Audio | Ambience, SFX, mix, music later; finds CC0 sounds or builds them | `assets/audio/`, `docs/audio/SOUND.md`, audio buses | sound-design |
| `qa` | QA | Playtests features against design, performance against budget, bug-note triage | `test/` scenes it writes, QA reports | test-writing, perf-check, godot-run, bug-notes |
| `review-editor` | Studio | Investigates prior answers and evidence, clears review copy and flags unreliable results | read-only | review-editor |
| `code-reviewer` | QA | Read-only bug hunt in code diffs; kept separate so a reviewer never fixes its own findings | nothing (read-only) | (built in) |

Every studio subagent must use a role in this table and follow its matching
agent file. This includes short audits, read-only investigations and tests.
Put the assignment in the prompt. For example, dispatch `qa` to verify cabin
placement and report it as "QA — cabin placement check". Never invent a
temporary role. A new role requires explicit creative director approval
before creation, registration or dispatch. Standing toolkit approvals do
not cover new roles.

A game may override any registered agent with its own `.claude/agents/<name>.md` (e.g. a
code-reviewer that knows that codebase's bug history); the project one wins.

## Limits that shape everything

- **No nesting**: only the producer dispatches; agents report back to it.
- **Scale to available independent work.** Use the live session limit, resource lanes and project ownership rules. One engine
  machine is shared, plus the control machine as a second Blender machine
  (`remote_blender.sh`, `RENDER_HOST=auto`): Blender jobs queue through `tools/lanes.py`,
  Godot runs through `godot_check`'s per-project lock.
- **One worktree per running work order** (`git worktree add
  ../<game>-wo014 -b wo-014`), so parallel agents never edit the same
  checkout. Don't run two orders that touch the same folder at once.
- **Every agent verifies its own work** through its channel (a Godot check,
  a test, a render, a spectrogram) and attaches the evidence. Nothing is
  "done" on an agent's word.
- **Checkpoints survive a dead session**: agents commit `WIP WO-###:`
  checkpoints on their branch after each step that works (at least every
  20 minutes) and keep a `## Progress (<agent>)` section in the work order.
  A usage limit or crash then costs minutes, not the order. The producer
  resumes an interrupted order in the same worktree from that section;
  WIP commits merge as they are.

## The producer loop

For connected games use [one assignment per checkout](TEAM.md#one-assignment-per-checkout).
The producer verifies the key, reads the inbox and fetches `get_assignment`
on checkout, resume and transfer. Supply the assignment and worktree to the
registered role. Reports and progress return to the producer. ReviewStudio
owns native briefs, linked editions, decisions, dependencies and feedback.
The file workflow below applies only to Git-owned records.

1. **Roadmap** (`docs/studio/ROADMAP.md`): milestones from the brief. Usually
   M1 the smallest playable slice, M2 the MVP, M3 stretch. Each milestone
   lists what "done" means in play.
2. **Backlogs** (`docs/studio/backlog/<department>.md`): every item has an
   id, the pillar it serves, size (S/M/L), dependencies and milestone. The
   producer adds items from **the human's tickets** (below), user decisions,
   design gaps, bug notes, reviews, QA findings.
3. **Work orders** (`docs/studio/work-orders/WO-###.md`, template in the
   kit): goal, pillar, files to read, acceptance criteria that can be checked,
   owner agent, worktree, required evidence, gate. Small: one agent, one
   idea, about one session of work.
4. **Dispatch**: start the owner agent with the work-order path and the
   worktree using your harness's subagent tool (Claude Code: `Agent` tool with
   `subagent_type: <agent>`; Gemini/Antigravity: `define_subagent` from
   `.claude/agents/<agent>.md` or `<kit>/agents/<agent>.md`, then
   `invoke_subagent`; OpenCode: `task` with `subagent_type: <agent>`; see
   `AGENTS.md`). Refill free slots from independent ready work after each completion.
5. **Report**: the agent writes its report to
   `docs/studio/work-orders/reports/WO-###-r<round>-<agent>.md`, adds a
   one-line link under `## Reports` in the work order (including any prepared
   review media, captions, and plain-English question drafts), and returns a
   short summary.
6. **Gates & ReviewStudio publishing** (below). Failed gate → the order goes
   back to its owner with the findings. Ask plain questions directly. For prepared evidence or delivery, dispatch
   an independent `review-editor` using the review-editor skill. Follow the
   [producer routing rules](skills/producer/SKILL.md#publishing-reviews-and-keeping-agents-moving).
   Once the editor returns READY, the producer publishes it to ReviewStudio (`send_review.py`), links the review ID in the
   work order, and immediately frees the subagent slot for independent work.
   When replies arrive, the producer collects them and routes them back to the
   owning role.
7. **Integrate**: merge the worktree, rerun the game check, update
   `docs/studio/BOARD.md`, the backlog, `docs/PLAN.md`, LEARNINGS,
   ART-CHECKLIST, and any locked rule in STYLE.md or design docs.
8. **Reconcile** work orders and publish the board. Run `board.py --handoff`. Keep review decisions in ReviewStudio and follow the director’s communication preferences.

## Tickets from the human

The human is the main source of new work. They file tickets three ways:
- **ReviewStudio**: a **+ Ticket** button on every page (title, type,
  area, priority, milestone, details; auto-linked to the current review).
  The lead or owner assigns it to a person or a specific producer.
- **In chat**: "ticket: ..." or any request that isn't for right now.
- **Redlines** on a review image (those belong to that review's work order).

Producers report concrete issues outside their departments with `file_ticket`.
A denied checkout alone never calls for a ticket. Handle issues within your own
departments through the work order process.

Use `get_inbox` and confirm the human assignment with `get_assignment`.
For legacy Git boards, file each assigned ticket in the same session as a new backlog row (source `ticket T-...`), a change to an
existing row, a roadmap change (scope: confirm with the human first), or an
answer if it was a question. Then it moves the ticket to `inbox/filed/` with
a `Filed as: ENG-015 (M1)` line, and reports each ticket's id back.
`board.py --check` fails while the inbox has unfiled tickets. The human sees
where everything stands on the **Roadmap** page in ReviewStudio
(`send_review.py --board`): backlog summary, work orders, their filed tickets.

## Asking the human: plain English

The human is the creative director, not a programmer: technical wording makes it hard to judge what a decision does to the game. Every question, option and "Needs the human" line that reaches them, from any agent and above all from the teams that touch code, is written for a non-programmer:

- **Say what is being decided** in one everyday sentence: what they would see, hear or feel in the game.
- **Give each option's effect, not its mechanism**: "the game may stutter on slower PCs", "casts would feel heavier", "this takes about a day more to build", "this makes fish harder to see, because the water gets darker".
- **Name knock-on effects plainly**: "this may make <other system> worse, because <reason in everyday words>".
- **Recommend one**, with the reason in one line.
- **No code words**: no file, function, variable or shader names, no unexplained numbers or jargon (sentinel, LOD, NaN, IK, phase, epsilon). A term that can't be avoided gets a short explanation in brackets, e.g. "level of detail (a simpler model used far away)". Numbers only with their meaning ("0.15 m, about a hand's width").
- **Don't ask internal code/tooling questions — do keep showing the game**:
  decide internal engineering and tooling choices yourself, and summarize them
  in one plain line if worth noting. Still send regular visual, audio, and
  gameplay-clip reviews so the human can steer what players see, hear, and
  feel.

Technical detail still goes in the work order and the report for the producer and the code-reviewer; only what reaches the human is translated. The review editor checks and rewrites every question before publication.

Example. Not: "Keep start_hour sentinel at 17.4 or revert to 8.0?" But: "The sky is always evening, but the game clock still moves, so after about 2 minutes the fish stop feeding while it still looks like evening. Should time stand still at evening until we add a changing sky? (Recommended: yes, so fishing always works.)"

## Growing the toolkit

Each agent starts with the skills, tools and connectors in its definition.
When an agent finds or builds something better (a new skill, a tool, a change
to a skill, an MCP connector, a library), it doesn't quietly start relying on
it. It writes a **Toolkit proposal** in its report:

```
Toolkit proposal: <name> (skill | tool | skill change | MCP connector | library)
What it does / why: <the problem it solved in this work order, with evidence>
Source and licence: <URL, licence, maintenance state>
Risk: <runs arbitrary code? network? telemetry? cost? secrets?>
Who gets it: <agents>, docs to change: <agent file, skill, SETUP.md, README>
```

**The producer decides toolkit proposals itself**: technical toolkit
questions are approved unless they directly contradict existing
documentation. It checks the claim and the risk, approves it, and records
`Toolkit decision: approved (producer, <date>, standing rule)`. It brings a
proposal to the human only when it **directly contradicts something already
documented**: the game brief, STYLE.md, a recorded decision, these studio
rules, or a preference the human has stated (for example a budget limit). It tells the human what it approved in its report. On approval the producer (or the proposing agent, on a work order)
makes the change: the skill under `skills/`, the agent's `tools:` and skills
list, the README tables, SETUP.md for installs and MCP servers, and logs it in
the kit's `docs/TOOLKIT-LOG.md` with the human's words. An agent whose
`tools:` line is explicit only gets an MCP server's tools if they are listed
there (`mcp__<server>__<tool>`). Tools built for one game but useful to all
move from the game repo to the kit.

## Gates

| Work | Gate before merge |
|---|---|
| Code (any) | `godot_check` PASS on the engine machine (`tools/remote_godot.sh`), tests pass, `code-reviewer` on non-trivial diffs |
| Gameplay, UI, or player-visible feature | plus `qa` against the design doc's checkable outcomes, plus a **ReviewStudio clip/stills review** so the human sees what changed |
| Core feel (cast, line, fight, camera, controls) | plus **the human** in ReviewStudio (clip + key frames; feel first) |
| Art / VFX, element style **not yet approved** | `art-director` pre-check, then **the human in ReviewStudio at every stage** (art rule below) |
| Art / VFX within an approved style | `art-director` pre-check, then **the human sees it in ReviewStudio before merge** |
| Audio | `audio_check.py`, then **the human listens in ReviewStudio** (sound files as review items) |
| Design rule changes | **the human** if it changes the brief, a pillar, or player feel; otherwise the producer |
| Brief, style, scope | **the human** (game-brief and visual-style skills) |
| Milestone | **the human playtests** |
| Long unattended run (3–4 h of agent work) | **Progress check-in review** in ReviewStudio (clip or stills + plain-English summary) so work never drifts out of sight |

## The art rule

Claude is strong at code and weak at judging textures and models: on Mend
River the human caught see-through fins, palm-frond pines, cubic rocks and
painted-in light that Claude's own checks missed. So:

- **Until the human approves the style of an element** (grass, logs,
  insects, a new fish...), it goes to the human through the review tool
  (`tools/send_review.py`) **at every stage**: references → blockout (shape
  only) → forms → materials → in-engine. Small, cheap steps; no polishing an
  unapproved direction.
- For 3D work, [publish the interactive model first](REVIEW-SITE.md#interactive-3d-reviews).
  Pre-check the model as soon as it is ready. Finished renders can run in
  parallel. Approval of a shape covers that stage alone.
- The `art-director` agent pre-checks every image with
  `docs/ART-CHECKLIST.md` and STYLE.md before it goes to the human, and fixes
  or flags what it finds. It **never approves**; its scores are advice.
- When the human approves an element, the art-director records it in
  STYLE.md's **Locked elements** table (rules, numbers, budget, approved
  images). After that, more of the same can be made within those rules,
  pre-checked by the art-director; the human still sees it before it ships.
- Every miss the human catches becomes a new line in the kit's
  `docs/ART-CHECKLIST.md`, so it's checked from then on.

## Where things live in a game repo

These paths describe the file-based workflow and any exported copies.
Apply the [ownership rule](#where-studio-knowledge-lives) before editing.

| Path | What | Written by |
|---|---|---|
| `CLAUDE.md` | Entry point: engine, rules, verification, pointers | producer |
| `docs/README.md` | Index of every doc | producer |
| `docs/GAME_BRIEF.md` | Source of truth; changes only with the human's approval | producer (game-brief) |
| `docs/design/<system>.md` | Design per system, rules as checkable outcomes | designer, human decides |
| `docs/art/` | STYLE.md (art bible, locked elements), PIPELINE.md, palette.json, shots.json, scene briefs | art-director |
| `docs/audio/SOUND.md` | Audio bible | sound-designer |
| `docs/studio/ROADMAP.md`, `BOARD.md`, `backlog/`, `work-orders/`, `inbox/` (tickets) | Planning and work | producer |
| `docs/PLAN.md` | The current phase, next steps | producer |
| `docs/LEARNINGS.md`, `docs/ASSETS.md` | Gotchas; third-party assets and licences | everyone |
| `scripts/<area>/` | Code, one folder per area; the ownership map in CLAUDE.md says which agent owns which | engineers |
| `test/` | Test scenes and runners | engineers, qa |
| `assets/` | Exported models, textures, audio for the engine | artist, tech-artist, sound-designer |
| `art/` | Sources, references, style tests, renders | artist, art-director |
| `reviews/` | Optional local mirror of collected redlines/review notes | producer (`send_review.py`) |

## Starting the studio on a game

`apply-kit` creates the folders and templates. Then the producer: reads the
brief and code, drafts ROADMAP and backlogs, shows the human the M1 plan, and
starts issuing work orders. Existing games get the same treatment: backlog
items come from the design doc's gaps ("not yet", "still missing") and the
code.

## Team mode (multiple people's agents on one game)

When several people run their own producers and agents on the same game, Git
syncs only on push/merge while ReviewStudio is live for everyone. Follow six
rules so teammates' agents never collide:

1. **Check active checkouts before starting:** Run `send_review.py --game "<Game>" --claims`
   (or MCP `list_claims`). Do not pick a review, ticket, or work order someone else holds,
   and avoid overlapping a live checkout that touches the same `.tscn`/`.tres`/`.glb`/`.blend` file.
2. **Create work orders in ReviewStudio.** Project leads, owners and their producers use
   MCP `create_work_order` for implementation orders. Choose a confirmed `milestone_id` and
   `feature_id` pair from `get_roadmap`. The server assigns the number and saves the link.
   Link shared work to additional targets with `update_roadmap` using the same WO.
   For `source=reviewstudio`, use `get_work_order` and `edit_work_order` even if older
   orders still use Git. Skip WO files and board writes for these records.
   Use `next_work_order` only to reserve a number for a legacy Git order.
3. **Check out atomically before dispatching:** Claim the review or work order with
   `send_review.py --game "<Game>" --claim WO-### --branch wo-### --paths <folders/scenes>`
   (or MCP `claim_work`). Leases last 24h, renew automatically on heartbeat or new review rounds,
   and pause expiring once in review. Use a distinct API key per agent. Reserve all files
   or folders before editing. A heartbeat that includes paths replaces the entire list.
   If checkout or renewal fails, stop editing and resolve the conflict with the holder.
4. Read your own `get_inbox` and refresh `get_assignment`. Apply WO replies
   through `advance_work_order` with the current claim ID and version, one review ID,
   feedback IDs, disposition and next step. Omit `to_stage` to preserve the stage.
5. **Deliver on a branch (+ optional PR); leave `BOARD.md` for `main`:** Push your work-order
   branch (`git push -u origin wo-###`), optionally open a PR with `gh pr create --fill`, and
   upload the review round (branch and PR URL attach automatically). Keep changes within reserved paths.
   For Git-managed boards regenerate and publish the board on main after merging.
6. **Scene & asset hygiene:** Prefer modular sub-scenes (`.tscn` per prop/system) over one
   monolithic scene, keep orders to one session so branches merge promptly, and mark checkouts
   completed (`--complete <id>`) after merge.

For coordinated checkouts, handoffs, branch delivery, and merge recovery, follow [TEAM.md](TEAM.md).
