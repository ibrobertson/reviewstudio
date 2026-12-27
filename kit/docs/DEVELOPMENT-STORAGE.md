# Temporary development storage

Each game has an **8 GiB budget per machine and user** by default. The game media quota on the server remains independent. The budget covers the managed work-order directories and registered generated Godot imports. It excludes Git history, source, ordinary checkouts, uploads, final evidence and separate archives. Unrelated tools can still write outside this area.

## Start a take

The producer session and automatic review worker set the game, order and scratch path. For an interactive shell use the current game and order as shown here.

```sh
KIT="$HOME/reviewstudio/kit"
export REVIEW_STUDIO_PROJECT=mend-river
export REVIEW_STUDIO_WORK_ORDER=WO-349
export REVIEW_STUDIO_SCRATCH="$(python3 "$KIT/tools/development_storage.py" --project "$REVIEW_STUDIO_PROJECT" --order "$REVIEW_STUDIO_WORK_ORDER")"
python3 "$KIT/tools/godot_check.py" --project . movie --frames 150 --fps 30
```

The movie command prints a new frame folder under `$REVIEW_STUDIO_SCRATCH/frames/`. Each take needs its own folder. Keep final media, review notes, source and any frames you want to retain outside scratch.

```sh
python3 "$KIT/tools/make_clip.py" "$REVIEW_STUDIO_SCRATCH/frames/TAKE" --fps 30 --no-trim -o evidence/review.mp4
```

Replace TAKE with the printed folder name. A complete, untrimmed 30 fps clip within the normal duration and size limits can record a cleanup receipt. The tool checks decoding and requires one output frame per numbered input. Ordinary review encoding can change pixels. For tests that depend on exact pixels, use numbered .rgb files and a separate lossless RGB movie instead. The following command records a receipt only after matching each decoded RGB frame byte for byte in filename order.

```sh
python3 "$KIT/tools/development_storage.py" --project "$REVIEW_STUDIO_PROJECT" --order "$REVIEW_STUDIO_WORK_ORDER" --seal TAKE /absolute/path/to/lossless.mkv
```

Missing FFmpeg or FFprobe, failed verification, changes to the movie or frames, or a missing deliverable leave the inputs in place. Do not use a take directory for permanent files.

## Budget and cleanup

```sh
python3 "$KIT/tools/development_storage.py" --project mend-river
python3 "$KIT/tools/development_storage.py" --project mend-river --budget-mb 8192
```

The first command measures current usage. The second sets the local budget in MiB. Godot movie preflight estimates 1920 × 1080 × 3 bytes per requested frame. A take that would exceed the remaining budget needs a shorter run or a budget increase. The estimate is not a filesystem quota. Other producer work continues.

On an idle poll, at most once every five minutes, the listener checks the local disk and writes `~/.cache/reviewstudio/development/<game>/status.json`. It logs a warning at 80% usage or below 10 GiB free, and records bytes reclaimed. The check runs in the background without spending agent compute. An unavailable server or ambiguous order state defers cleanup.

On Linux, cleanup requires a fresh production snapshot for the same game, a done order, no checkout, active worker, integration hold or conflict, and at least an hour of quiet for affected files. Active, blocked and pending orders stay intact. A file must be unlinked from any other name and available for an exclusive kernel lease. Other platforms only report usage.

Eligible files are verified numbered frames, generated shader caches, Python bytecode and recognized Godot import products in the managed cache, plus Git-ignored import products of a registered linked checkout on its original branch. The listener never retires a worktree. It leaves source, editor settings, arbitrary files, unverified takes, Git-tracked files, symlinks and final media in place. It does not scan other folders for deletion or change work-order status. An interrupted pass can resume with the remaining matching frames.
