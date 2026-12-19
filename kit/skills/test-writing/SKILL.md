---
name: test-writing
description: Write headless Godot tests and scripted test scenes that log JSON state - unit tests for pure logic, scenario scenes for behaviour, run through remote_godot.sh. Use when adding a feature, fixing a bug (regression test), or checking design outcomes as QA.
---

# Tests

The game's tests live in `res://test/`. No framework required: a runner
script that extends `SceneTree`, plus scenario scenes.

## Layout

```
test/run_tests.gd        runner: loads every test/unit/test_*.gd, calls test_* methods, prints a verdict
test/long_mode.gd        LongMode.on(): true when the suite runs with -- --long
test/unit/test_<area>.gd pure-logic tests (extends RefCounted)
test/scenarios/<name>.tscn + .gd   scripted situations that log JSON lines and quit
```

## The runner (`apply-kit` copies `templates/test/run_tests.gd`)

`extends SceneTree`; run with `godot --headless --path . --script
res://test/run_tests.gd`. It loads every `test/unit/test_*.gd` (extends
RefCounted) and calls each method named `test_*`. Each test returns `""` on
pass or a failure message.

- **Hardened:** any engine or script error logged while a file loads or a
  test runs fails that test (an `OS.add_logger` Logger catches it: a GDScript
  runtime error only aborts the innermost function, so the test could
  otherwise return `""`). A test that returns something other than a String
  fails. **Zero tests found is FAIL**, not PASS.
- **`known_bug_*` methods** run the same way, print `KNOWN-BUG ...: <msg>`
  with their failure message, and don't count as failures: a recorded,
  reproducible bug someone else owns. Each one must call
  `set_meta("measured", true)` once it has taken every measurement its rule
  needs (after setup/precondition checks, before deciding and returning) and
  report all measured failures rather than stopping at the first. A
  `known_bug_*` that returns without that mark — whether it returned a
  message or `""` — is reported as `KNOWN-BUG-INCOMPLETE ...` and counts as
  a failure, so an early setup return can't hide the bug it was written to
  measure. One that reaches its mark and returns `""` prints
  `KNOWN-BUG FIXED ...: rename it test_*`.
- **Live tree:** tests run from `_initialize()`, so `root` is in the tree and
  the autoloads exist. A test may `await` (it becomes a coroutine; the runner
  awaits it, then lets 2 frames settle so errors from what it freed are
  charged to it). A scene test:

```gdscript
func test_overlay_toggles() -> String:
	var tree := Engine.get_main_loop() as SceneTree
	var scene: Node = (load("res://scenes/main.tscn") as PackedScene).instantiate()
	tree.root.add_child(scene)
	for i in 5:
		await tree.process_frame
	var err := _check(scene)          # "" or a message
	tree.root.remove_child(scene)
	scene.free()                       # always clean up what you added
	return err
```

Ends with one line: `TESTS: PASS|FAIL (N passed, M failed[, K known bug(s)][, J incomplete known bug(s) among the failed])`.
Keep tests deterministic: seed RNGs, fixed delta, no wall-clock time. A test
that writes user data (saves, bug notes) deletes it afterwards.

Run: `<kit>/tools/remote_godot.sh test res://test/run_tests.gd`; paste the
`TESTS:` line. It imports first when the engine machine's copy has no class
cache or lacks a `class_name` (a fresh worktree needs no `run` first), and
stops a runner still going after `GODOT_TEST_TIMEOUT` seconds (default 300)
with `TESTS: UNVERIFIED (...)`, exit 2: a test awaiting a signal that never
comes. Exit codes 0 PASS, 1 FAIL, 2 UNVERIFIED. Locally (Godot on this
machine): `python <kit>/tools/godot_check.py --project . test res://test/run_tests.gd`.

## Running part of the suite, timing and long mode

- **One file or one test (`--only`):** after Godot's `--`:
  `remote_godot.sh test res://test/run_tests.gd -- --only=test_flow_sampling.gd`,
  `--only=test_flow_sampling.gd:test_seam_speed`, or a comma list with
  `*`/`?` globs. Only matching files load. A pass is
  `TESTS: PASS-FILTERED (...)`, never the suite's PASS, so run the whole
  suite before handing back.
- **Timing:** after each file a `TIME test_x.gd 0.4s (file, N test(s))`
  line, a line for each test over 1 s, and before the verdict
  `SLOWEST FILES: ...`, `SLOWEST TESTS: ...` and `TIME total ...`.
  Wall-clock, to find what makes the suite slow; a test never reads it.
- **Long mode (`--long`):** a slow test (a statistical sweep, a soak, a
  map audit) runs a short, fixed-seed version by default and the full one
  with `-- --long`. In the test:
  `const LongMode := preload("res://test/long_mode.gd")`, then
  `var trials := 20000 if LongMode.on() else 500`. The short version must
  still check the rule. The verdict ends `; long sweeps (--long)`.
- **Long-only files:** a test file with `const SUITE := "long"` (a map
  audit, a soak, anything over the default suite's time budget) runs only
  with `-- --long` or when `--only` names it. The default run lists the
  skipped files on one `LONG:` line and the verdict counts them.
- **`pending_*` methods** (written before the code they check) never run;
  the verdict counts them so they stay visible.

## Scenario scenes

For behaviour (drift follows flow, strike happens on a matched fly): build
the situation directly in `_ready()` (spawn the fly at a known point, set the
hatch, skip the menus), step a fixed number of physics frames, print state as
one JSON line per sample, then `get_tree().quit()`. Run with
`remote_godot.sh run --scene res://test/scenarios/<name>.tscn --frames N` and
check the logged numbers against the design's rule. Add a screenshot when the
rule is about what the player sees.

## What to test

- Every bug fix: a test that fails before and passes after.
- Every design rule with a number: a scenario or unit test checking it,
  with the tolerance or ordering the rule allows (rule 1 below).
- Assert **why** an event happened, not only that an event occurred: give
  scripted rigs a helper such as `event_where(name, key, value)` (matching
  both event name and reason/class field) so a bare "event happened" check
  can't pass on the wrong reason and hide a bug.
- Not: engine behaviour, exact visuals (use screenshots and review).

## Keep the suite small, fast and green

A suite that takes most of an hour, or always has failures in it, stops
telling anyone anything: new failures hide among old ones, agents spend
tokens re-reading the same failures, and builders stop running it. Every
test has a running cost, paid on every change. So:

1. **Test the rule, not one measured run.** Assert what the design says
   ("drag starts between 1.4 and 1.6 s", "a gentle cast lands", "an old
   fish is warier than a young one"), with a tolerance or an ordering.
   Never paste a value a run happened to produce (`0.7755264`): it breaks
   on every tuning change while the behaviour is still right. A tuning
   change that should move a number changes the design's tuning table and
   the test reads it from there.
2. **Use the smallest setup that shows the behaviour.** In order: a pure
   unit test on the function (milliseconds); a scripted rig or small test
   scene with only the nodes involved (the game's test pool or stub river:
   a short stretch of water, one obstacle, the player); the full game scene
   only for what is about the map itself (placement, routes, landmarks).
   Don't load the main scene to test a formula or a rod.
3. **Stay inside the time budget.** A default-suite test file should take
   under about 10 s (the runner's `TIME` lines show it). Anything slower,
   such as a sweep, a soak or hundreds of walks, runs a short fixed-seed
   version by default and the full one under `--long`, which runs nightly
   and before a milestone. A map audit (every log, every tree, every path
   stone) runs only under `--long` or when its work order changes the map:
   put `const SUITE := "long"` after the file's `extends` line and the
   default run skips the whole file, listing it on a `LONG:` line.
   Check `SLOWEST FILES` before handing back; a new slow file is something
   to fix, not to report.
4. **Retire tests in the same order.** A change that makes a test obsolete
   (a replaced map, a replaced system, a re-tuned rule) rewrites the test
   to the new rule or deletes it in the same work order, and says which in
   the report. Never leave a known-failing test behind as `test_*`; one
   that must wait gets a `known_bug_*` with an owner and a work order.
   A failure on main older than a day with no work order is reported under
   Needs you.
5. **Add tests for rules, not for every measurement.** A diagnosis or
   measurement work order reports its numbers; it adds a test only when it
   found a bug (regression test) or settled a rule. One rule gets one test,
   so look for an existing test of the rule before adding another.
6. **Review the suite each milestone (QA).** Total time and the ten slowest
   files, every failing or known-bug test with its owner, tests that check
   the same rule twice, tests of systems that no longer exist. The result
   is a work order to merge, speed up or delete; the default suite should
   end the milestone green and in minutes.

