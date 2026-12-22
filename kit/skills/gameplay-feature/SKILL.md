---
name: gameplay-feature
description: Implement a gameplay or systems feature in Godot 4 from a work order and its design file - plan, build in the owning scripts folder, test, verify on the engine machine, log values for QA. Use for any engineering work order or gameplay bug fix.
---

For connected games use the producer's `get_assignment` editions. Treat a
migrated Markdown path as a document ID. Ask the producer for missing text
and return proposed edits for `save_document`. Only structured decisions
establish approval. File edits below apply only to Git-owned content.

# Building a feature

1. **Read**: the work order, the design file's rules and tuning, the scripts
   it touches (all of them, not just the function), the game's CLAUDE.md
   pitfalls. Find every caller of anything you'll change (`grep -rn`).
2. **Plan in the report draft**: which rules you implement, files, new
   signals or public functions, what you'll test, what QA will log. If a
   number is missing from the design, use the design's default; if there is
   none, stop and report.
3. **Build** in the owning `scripts/<area>/` (CLAUDE.md ownership map).
   Static typing. Keep tuning values as `@export` with the design's default and
   a comment naming the design rule (`# R3 water-flow.md`). New scripts get
   their `.gd.uid` from Godot's import; don't hand-write uids.
4. **Test** (`test-writing`): pure logic gets a unit test; behaviour gets a
   scripted scene that logs JSON lines.
5. **Verify** on the engine machine:
   ```bash
   <kit>/tools/remote_godot.sh run          # must end GODOT-RUN: PASS
   <kit>/tools/remote_godot.sh test res://test/run_tests.gd
   ```
   Paste verdict lines verbatim. UNVERIFIED is not a pass.
6. **Look** when it's visible: a screenshot (`godot-run`), opened and read.
7. **Report** each acceptance criterion with its evidence.
8. **Show the director**: a short clip (`video-capture`) of anything that
   plays differently, stills of anything that looks different, or a
   plain-English before/after for invisible work, listed under `Show the
   director:` in the report. The director only sees the game through reviews.

## Rules

- Don't change feel (timings, forces, camera) beyond the work order. The crux
  mechanic's feel changes are flagged for the human.
- Data flows from the simulation outward: read the flow field, time of day,
  hatch state through their public functions; don't copy their maths.
- Moving or renaming scripts: `git mv` the `.gd` with its `.gd.uid`, update
  every `res://` path (scenes, scripts, project.godot), rerun the check.
- Debug-only code goes behind the game's debug menu or `OS.is_debug_build()`.
