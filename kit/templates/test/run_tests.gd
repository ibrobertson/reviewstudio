# run_tests.gd (from the game dev kit, skills/test-writing)
extends SceneTree
# godot --headless --path . --script res://test/run_tests.gd
# or, from the machine where Claude runs:
#   <kit>/tools/remote_godot.sh test res://test/run_tests.gd
#
# Loads every res://test/unit/test_*.gd (extends RefCounted), calls each
# method named test_* and expects a String back: "" = pass, else the
# failure message. Methods named known_bug_* are run the same way but
# reported as KNOWN-BUG lines, with their failure message, and not counted
# as failures (a recorded, reproducible bug that someone else owns the fix
# for); one that starts passing is reported so it gets renamed to test_*.
#
# A known_bug_* test must show it got as far as the measurement it was
# written for: it calls set_meta("measured", true) once it has measured
# everything its rule needs (after its setup checks, before it decides
# and returns). One that returns without that mark, failing or passing,
# is KNOWN-BUG-INCOMPLETE and counts as a failure: it returned early (a
# setup problem, a precondition) and its message is not the bug's
# measurement, so the recorded bug could be hiding something else.
#
# Tests run from _initialize(), so the tree is live: root is in it, the
# project's autoloads are there, and a test may `await` frames (making it
# a coroutine; the runner awaits it). A test that needs the scene gets the
# tree with `Engine.get_main_loop() as SceneTree`, adds its scene under
# `root`, awaits `process_frame` / `physics_frame` as needed, and frees
# what it added before it returns.
#
# One file or one test (PIPE-054): pass --only after Godot's `--`:
#   remote_godot.sh test res://test/run_tests.gd -- --only=test_flow_sampling.gd
#   ... -- --only=test_flow_sampling.gd:test_seam_speed
#   ... -- --only=test_a.gd,test_b.gd:test_x*   (comma list; * and ? globs)
# The file part is the name in test/unit/ (".gd" and "test/unit/" optional).
# Only matching files are loaded. The run prints an ONLY line naming every
# test it ran, and the verdict says "only ..." so a filtered PASS is never
# read as the whole suite: its verdict is TESTS: PASS-FILTERED (exit 0).
# An --only entry that matches no test, or an empty --only=, is a FAIL.
#
# Long mode (PIPE-074): a slow test (a statistical sweep, a long soak) can
# run a short fixed-seed version by default and in full with --long after
# Godot's `--`:  remote_godot.sh test res://test/run_tests.gd -- --long
# The test asks res://test/long_mode.gd (LongMode.on()); the verdict then
# ends "; long sweeps (--long)" so a long run is never read as a short one.
# Timing (PIPE-074): a TIME line per file, one per test over SLOW_TEST_MS,
# and SLOWEST FILES / SLOWEST TESTS / TIME total lines before the verdict
# (wall-clock, for finding slow tests; never part of a test's result).
#
# Methods named pending_* (a test written ahead of the code it checks) are
# never run; one PENDING line lists them all so they stay visible.
#
# Long-only files (WO-375): a test file with `const SUITE := "long"` (map
# audits, soaks, anything over the default suite's time budget) runs only
# with --long, or when --only names it; otherwise one LONG line lists the
# skipped files so they stay visible, and the verdict counts them.
#
# Ends with exactly one verdict line: TESTS: PASS|FAIL (...).
# Zero tests found is a FAIL, not a PASS: an empty run proves nothing.
# A test that doesn't return a String (a runtime error inside it returns
# null) or a file that doesn't load counts as a failure instead of
# hanging or killing the run without a verdict. Any engine or script
# error logged while a file loads or a test runs (caught with a Logger)
# also fails it: a GDScript runtime error only aborts the innermost
# function, so the test itself could otherwise carry on and return "".
# A runner that never quits (a test awaiting a signal that never comes)
# is stopped by remote_godot.sh / godot_check.py test after a timeout.

const UNIT_DIR := "res://test/unit/"
## Frames to let pass after a coroutine test, so errors from what it freed
## or deferred are charged to it and not to the next test.
const SETTLE_FRAMES := 2
## A test taking longer than this (ms) gets its own TIME line (PIPE-074).
const SLOW_TEST_MS := 1000
## How many of the slowest files and tests the SLOWEST lines name.
const SLOWEST_SHOWN := 10
## Meta a known_bug_* test sets on itself (set_meta("measured", true)) once
## it has taken its measurement; reset before each test.
const MEASURED := &"measured"


class ErrorCounter extends Logger:
	var count := 0
	var first := ""

	func _log_error(_function: String, file: String, line: int, code: String, rationale: String, _editor_notify: bool, _error_type: int, _script_backtraces: Array[ScriptBacktrace]) -> void:
		count += 1
		if first == "":
			first = "%s (%s:%d)" % [rationale if rationale != "" else code, file, line]

	func take() -> String:
		var msg := "" if count == 0 else "%d engine error(s), first: %s" % [count, first]
		count = 0
		first = ""
		return msg


func _initialize() -> void:
	var errors := ErrorCounter.new()
	OS.add_logger(errors)
	# One frame first: from _initialize() the tree has not processed yet, so a
	# first test's nodes (and what they register in _ready, e.g. SaveGame
	# providers) were not in place; it showed when one file ran alone (--only).
	await process_frame
	var code: int = await _run_all(errors)
	OS.remove_logger(errors)
	quit(code)


func _run_all(errors: ErrorCounter) -> int:
	var failed := 0
	var passed := 0
	var known := 0
	var incomplete := 0
	var only: Array = parse_only(OS.get_cmdline_user_args())
	var only_text := only_label(only)
	for e: Array in only:
		if e[0] == ".gd" or e[0] == "":
			print("TESTS: FAIL (empty --only entry: name a file, e.g. --only=test_x.gd[:test_y]; nothing was run)")
			return 1
	var entry_hits: Array[int] = []
	entry_hits.resize(only.size())
	var ran: Array[String] = []
	var file_times: Array = []  # [msec, file] per file run (PIPE-074)
	var test_times: Array = []  # [msec, file.method] per test run
	var suite_start := Time.get_ticks_msec()
	var pending: Array[String] = []
	var long_skipped: Array[String] = []
	var long_mode := OS.get_cmdline_user_args().has("--long")
	var dir := DirAccess.open(UNIT_DIR)
	if dir == null:
		print("TESTS: FAIL (0 passed, 0 failed; no test/unit folder)")
		return 1
	var files: Array = Array(dir.get_files())
	files.sort()
	for f: String in files:
		if not (f.begins_with("test_") and f.ends_with(".gd")):
			continue
		if not only.is_empty() and not selects_file(only, f):
			continue
		errors.take()
		var file_start := Time.get_ticks_msec()
		var script: Script = load(UNIT_DIR + f) as Script
		var load_err := errors.take()
		if script == null or not script.can_instantiate() or load_err != "":
			failed += 1
			print("FAIL %s: script did not load: %s" % [f, load_err if load_err != "" else "parse error?"])
			continue
		if not long_mode and only.is_empty() and script.get_script_constant_map().get("SUITE", "") == "long":
			long_skipped.append(f)
			continue
		var t: Object = script.new()
		var names: Array[String] = []
		for m in t.get_method_list():
			var n := String(m.name)
			if n.begins_with("pending_") and not pending.has(f + "." + n):
				if only.is_empty() or selects(only, f, n):
					pending.append(f + "." + n)
			if (n.begins_with("test_") or n.begins_with("known_bug_")) and not names.has(n):
				if only.is_empty() or selects(only, f, n):
					names.append(n)
		names.sort()
		for n in names:
			ran.append(f + "." + n)
			for k in only.size():
				if selects([only[k]], f, n):
					entry_hits[k] += 1
			errors.take()
			t.set_meta(MEASURED, false)
			var test_start := Time.get_ticks_msec()
			var result: Variant = await _call_test(t, n)
			var test_ms := Time.get_ticks_msec() - test_start
			test_times.append([test_ms, f + "." + n])
			if test_ms >= SLOW_TEST_MS:
				print("TIME %s.%s %.1fs" % [f, n, test_ms / 1000.0])
			var j: Array = judge(n, result, errors.take(), bool(t.get_meta(MEASURED, false)))
			match j[0]:
				"pass":
					passed += 1
				"fail":
					failed += 1
					print("FAIL %s.%s: %s" % [f, n, j[1]])
				"known":
					known += 1
					print("KNOWN-BUG %s.%s: %s" % [f, n, j[1]])
				"known_fixed":
					known += 1
					print("KNOWN-BUG FIXED %s.%s: passes now; rename it test_*" % [f, n])
				"known_incomplete":
					failed += 1
					incomplete += 1
					print("KNOWN-BUG-INCOMPLETE %s.%s: returned before its measurement (no set_meta(\"measured\", true)): %s" % [f, n, j[1]])
			if t is Object and is_instance_valid(t) and t.has_meta(MEASURED):
				t.remove_meta(MEASURED)
		if t is Node:
			t.free()
		var file_ms := Time.get_ticks_msec() - file_start
		file_times.append([file_ms, f])
		print("TIME %s %.1fs (file, %d test(s))" % [f, file_ms / 1000.0, names.size()])
	if not file_times.is_empty():
		file_times.sort_custom(func(a: Array, b: Array) -> bool: return a[0] > b[0])
		var top: Array[String] = []
		for k in mini(SLOWEST_SHOWN, file_times.size()):
			top.append("%s %.1fs" % [file_times[k][1], file_times[k][0] / 1000.0])
		print("SLOWEST FILES: %s" % ", ".join(top))
		test_times.sort_custom(func(a: Array, b: Array) -> bool: return a[0] > b[0])
		top.clear()
		for k in mini(SLOWEST_SHOWN, test_times.size()):
			top.append("%s %.1fs" % [test_times[k][1], test_times[k][0] / 1000.0])
		print("SLOWEST TESTS: %s" % ", ".join(top))
		print("TIME total %.1fs (%d file(s))" % [(Time.get_ticks_msec() - suite_start) / 1000.0, file_times.size()])
	if not pending.is_empty():
		pending.sort()
		print("PENDING: %d not run (pending_*): %s" % [pending.size(), ", ".join(pending)])
	if not long_skipped.is_empty():
		print("LONG: %d file(s) not run (SUITE long; run with -- --long): %s" % [long_skipped.size(), ", ".join(long_skipped)])
	for k in only.size():
		if entry_hits[k] == 0:
			failed += 1
			print("FAIL --only entry %s matched no test" % only_label([only[k]]).trim_prefix("--only="))
	if not only.is_empty():
		print("ONLY: %s ran %d test(s): %s" % [only_text, ran.size(), ", ".join(ran) if not ran.is_empty() else "none"])
	var verdict := "PASS" if failed == 0 and passed > 0 else "FAIL"
	if verdict == "PASS" and not only.is_empty():
		verdict = "PASS-FILTERED"  # never read as the whole suite's PASS
	var extra := "" if known == 0 else ", %d known bug(s)" % known
	if incomplete > 0:
		extra += ", %d incomplete known bug(s) among the failed" % incomplete
	if not pending.is_empty():
		extra += ", %d pending" % pending.size()
	if not long_skipped.is_empty():
		extra += ", %d long-only file(s) not run" % long_skipped.size()
	if passed == 0 and failed == 0:
		extra += "; no tests matched" if not only.is_empty() else "; no tests found"
	if not only.is_empty():
		extra += "; filtered by %s" % only_text
	if long_mode:
		extra += "; long sweeps (--long)"
	print("TESTS: %s (%d passed, %d failed%s)" % [verdict, passed, failed, extra])
	return 1 if verdict == "FAIL" else 0


## The --only filter from the user args (after Godot's `--`): a list of
## [file, method] pairs, method "" for every test in the file. Accepts
## `--only=a.gd:test_x,b` and `--only a.gd`; several --only add up. The
## file is normalised to its name in test/unit/ with ".gd".
static func parse_only(args: PackedStringArray) -> Array:
	var out: Array = []
	var i := 0
	while i < args.size():
		var a := String(args[i])
		var value := ""
		if a.begins_with("--only="):
			value = a.substr(7)
		elif a == "--only" and i + 1 < args.size():
			i += 1
			value = String(args[i])
		i += 1
		if (a.begins_with("--only=") or a == "--only") and value.strip_edges() == "":
			out.append(["", ""])
			continue
		for part: String in value.split(",", false):
			part = part.strip_edges().trim_prefix("res://")
			var file := part
			var method := ""
			var colon := part.rfind(":")
			if colon > 0:
				file = part.substr(0, colon)
				method = part.substr(colon + 1)
			file = file.get_file()
			if not file.ends_with(".gd"):
				file += ".gd"
			out.append([file, method])
	return out


## Whether any --only entry names this file (globs allowed).
static func selects_file(only: Array, file: String) -> bool:
	for e: Array in only:
		if file == e[0] or file.match(e[0]):
			return true
	return false


## Whether the --only filter selects this test method of this file.
static func selects(only: Array, file: String, method: String) -> bool:
	for e: Array in only:
		if not (file == e[0] or file.match(e[0])):
			continue
		if e[1] == "" or method == e[1] or method.match(e[1]):
			return true
	return false


## "--only=a.gd:test_x,b.gd" for the ONLY and verdict lines.
static func only_label(only: Array) -> String:
	var parts: Array[String] = []
	for e: Array in only:
		parts.append(e[0] if e[1] == "" else "%s:%s" % [e[0], e[1]])
	return "--only=" + ",".join(parts)


## Sorts one test's outcome: [kind, message], kind one of "pass", "fail",
## "known", "known_fixed", "known_incomplete". `result` is what the test
## returned, `err_msg` the engine errors logged while it ran ("" if none),
## `measured` whether a known_bug_* test set its "measured" mark. Static so
## test/unit can check the rules without a second runner.
static func judge(n: String, result: Variant, err_msg: String, measured: bool) -> Array:
	var ok: bool = typeof(result) == TYPE_STRING and String(result) == "" and err_msg == ""
	var msg: String = String(result) if typeof(result) == TYPE_STRING else "returned %s, not a String" % type_string(typeof(result))
	if err_msg != "":
		msg = err_msg if msg == "" else msg + "; " + err_msg
	if not n.begins_with("known_bug_"):
		return ["pass", ""] if ok else ["fail", msg]
	if not measured:
		return ["known_incomplete", msg if msg != "" else "returned \"\" (would read as fixed)"]
	return ["known_fixed", ""] if ok else ["known", msg]


## Calls one test; a test that awaits (a coroutine) hands back its function
## state, which is awaited here, then a few frames settle.
func _call_test(t: Object, n: String) -> Variant:
	var result: Variant = t.call(n)
	if result is Object and is_instance_valid(result) and (result as Object).get_class() == "GDScriptFunctionState":
		result = await result
		for i in SETTLE_FRAMES:
			await process_frame
	return result
