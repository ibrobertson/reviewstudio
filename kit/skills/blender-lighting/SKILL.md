---
name: blender-lighting
description: Set up game-specific Blender lighting and compare diagnostic renders with the approved gameplay shot.
---

# Lighting

Start with this game's `docs/art/STYLE.md`, the relevant locked example and
the approved brief. Use the class and shot recorded there. Follow the
blender-build stage approvals. If the guide conflicts with a technique
below, preserve the guide and flag the conflict.

1. Reproduce the approved shot, projection, time of day, exposure and color treatment. Preserve authored scene lights with render_views.py --style --rig scene. An empty scene needs the game's lights or an explicitly unlit material before this is representative.
2. Use --rig neutral to check broad forms, --rig raking for surface breaks and --rig mask for shape. Give each a separate output prefix. These are diagnostics. Never replace a locked lighting direction simply because the neutral image looks brighter.
3. Hold the shot and material constant while varying one light property. For a flat game check shape separation and palette roles. For a graded or atmospheric game check depth layers, shadow readability and focal contrast.
4. Compare with the actual Godot shot. Resolve camera, exposure and tone mapping discrepancies before editing albedo. Record the chosen settings and any remaining differences.

Record the guide revision, shot and comparison image in the work order.
Art approval stays with the human.
