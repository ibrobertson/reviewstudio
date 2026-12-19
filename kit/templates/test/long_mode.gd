# long_mode.gd (from the game dev kit, templates/test/; PIPE-074)
extends RefCounted
## Opt-in long runs. A slow test (a statistical sweep, a long soak) runs a
## short, fixed-seed version by default and in full when the suite is run
## with `--long` after Godot's `--`:
##   remote_godot.sh test res://test/run_tests.gd -- --long
## run_tests.gd names the mode in its verdict ("; long sweeps (--long)").
## In a test:
##   const LongMode := preload("res://test/long_mode.gd")
##   var trials := 20000 if LongMode.on() else 500


## Whether the long runs were asked for (`--long` in the user args).
static func on() -> bool:
	return OS.get_cmdline_user_args().has("--long")
