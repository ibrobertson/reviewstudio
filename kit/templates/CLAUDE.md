# <Game name>

<One paragraph: what the game is, the core loop, the feel it's going for.>

Follow the kit producer skill and TEAM.md. Check your key and registered machine with `get_game_setup`. For direct requests follow Interactive work in TEAM.md when enabled. Use the compact `get_producer_brief` for these and full startup for supervised runs. Read `get_inbox` for replies. Call `get_assignment` on checkout, transfer and resume.
Use the current ReviewStudio game brief and linked editions. File instructions
apply only to Git-owned documents. Obtain human approval for brief changes (game-brief skill), logging each change. Before every
feature or asset, say what you'll build, which pillar it serves and any
assumption; if the brief doesn't cover it or conflicts, stop and ask. Read
the existing code before asking the human a design question.

## The studio

This game is built by the kit's virtual studio (`<kit>/STUDIO.md`): the main
session is the **producer** (`producer` skill) and dispatches department
agents with work orders in `docs/studio/work-orders/`. Agents work in their
own worktree and write reports to `docs/studio/work-orders/reports/`. Board:
`python3 <kit>/tools/board.py`.

### Ownership map

| Folder | Owner |
|---|---|
| `docs/design/` | designer |
| `scripts/<gameplay areas>/` | gameplay-engineer |
| `scripts/world/`, save code, `test/` harness | systems-engineer |
| `art/src/`, `art/reference/`, `assets/models/` | artist |
| `shaders/`, VFX, import/material setup | tech-artist |
| `docs/art/` | art-director |
| `assets/audio/`, `docs/audio/` | sound-designer |
| `test/scenarios/` (QA's) | qa |
| `docs/studio/`, `docs/PLAN.md`, `docs/GAME_BRIEF.md`, `CLAUDE.md` | producer |

## Engine

- **Godot <exact version>**, GDScript. Godot 4 code only: `@onready`,
  `@export`, `signal.connect(callable)`, `super()`, `instantiate()`, `Node3D`,
  `CharacterBody3D` + `move_and_slide()` with no args. Never Godot 3 names
  (`onready var`, `connect("sig", self, "m")`, `instance()`, `Spatial`,
  `KinematicBody`, `yield`).
- Static typing everywhere. Main scene: `<res://...>`.
- Never edit `.godot/`. Move `.gd.uid` files with their scripts and update
  every `res://` path.

## Verification (every change)

1. `<kit>/tools/remote_godot.sh run` (or `python <kit>/tools/godot_check.py
   run` where Godot is local) → must end `GODOT-RUN: PASS`. Paste it verbatim.
2. Tests: `<kit>/tools/remote_godot.sh test res://test/run_tests.gd` → `TESTS: PASS`.
3. Visual change → a screenshot, looked at, and the kit's
   `docs/ART-CHECKLIST.md` for art.
4. Non-trivial diff → `code-reviewer` agent.

## Art

**The art rule** (STUDIO.md): elements not in `docs/art/STYLE.md`'s Locked
elements go to the human through the review tool at every stage. References
first (`reference-study`; study only), build scripts in `art/src/`, exact
commands in `docs/art/PIPELINE.md`. Third-party assets and licences in
`docs/ASSETS.md`. Never leave a working command only in a scratchpad.

## ReviewStudio

Everything the human must look at, listen to, or decide goes through
**ReviewStudio** (kit `REVIEW-SITE.md`). Department agents prepare full-size
media, clips, audio, captions, and plain-English question drafts in their
report; the **producer** publishes them via `send_review.py --game "<Game>" ...`,
reads `get_inbox` and routes the refreshed assignment to the owning role.
Record the worker’s `result_template` through `submit_department_result`.
Record feedback dispositions through `advance_work_order`.

## Machines

Control, engine and review machines: kit `SETUP.md`. <This game's: e.g.
repo on the control machine at ~/projects/<game>; Godot and Blender on the
engine machine through remote_godot.sh / remote_blender.sh.>

## Target

<Hardware, resolution, fps budget (STYLE.md "Technical budgets").>

## Bug notes

F9 in game makes a note (bug-notes skill). A note id in a message means: read
it, reproduce, fix, mark fixed.

## Surprises

Record them the same session: game-specific in `docs/LEARNINGS.md`, general
ones in the kit's `docs/LEARNINGS.md` (and fix the kit).

## Codebase notes and known pitfalls

<Key systems and where they live. Bug classes that have hit this project more
than once, and how to check for them.>
