# Art pipeline: <Game>

How this game's art is built, rendered and reviewed. The general method is
the kit's SETUP.md (machines, remote runners) and WORKFLOW.md ("Showing
the user things"); this file holds only this game's exact commands. Update it whenever
a command changes. Never leave a working command only in a scratchpad.

## Build and render scripts
| Script | What it builds/renders | Typical command |
|---|---|---|
| `art/src/<x>.py` | | `<kit>/tools/remote_blender.sh <x>.py /tmp/out --res 1280` |

## Inputs
Textures and data the scripts read (in `art/build/`), and how each is made.

## Shots
Cameras every render uses (`docs/art/shots.json` or the script), so rounds compare.

## Review
```
python <kit>/tools/send_review.py --game "<Game>" --dept art --work-order WO-### --topic "<exact work order title>" --round "Round <N>" \
  --note "<what changed and what to evaluate>" a.png:"caption" ... --attach <textures shown>
```
After the user redlines: `python <kit>/tools/send_review.py --game "<Game>" --collect` (inside the repo; the site's repo copy is `reviews/`).

## Godot
Check, run and screenshot commands for this game.
