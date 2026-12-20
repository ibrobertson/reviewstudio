---
name: blender-materials
description: Author and check game-specific Blender materials, UVs and baking for Godot delivery.
---

# Materials

Start with this game's `docs/art/STYLE.md`, the relevant locked example and
the approved brief. Use the class and shot recorded there. Follow the
blender-build stage approvals. If the guide conflicts with a technique
below, preserve the guide and flag the conflict.

1. Read Surfaces and textures, Light in textures and the class direction. Choose flat colour, vertex colour, painted maps or a physical material according to those rules. Start with a palette role.
2. Compare an unlit sample with the role. Compare the actual asset under game lighting against the closest approved material. For glossy surfaces inspect a curved test surface under a moving highlight. For graphic treatments inspect band edges and value grouping instead.
3. Check UV stretch with a grid, inspect seams and mip levels, and preserve intentional mirrored UVs. Check the game camera before increasing texture size.
4. Bake only channels the export needs. Keep a source copy. Mark data maps non-colour, preserve intentional alpha and painted light, and check the exported asset in Godot. Record any lost features and the smallest corrective change.

## Isolate the source of a surface problem

Keep base colour, local masks and final adjustments independently switchable.
Compare the same surface unlit, lit and reimported at a fixed exposure.
If the mark moves with the viewer, check reflection and normals. If it stays
on a UV border, check padding and tangent continuity. If a feature vanishes
after export, isolate the unsupported node before changing the texture.

For assets explicitly using painted surfaces, apply
[hand-painted-art](../hand-painted-art/SKILL.md) during texture authoring.
Use the export checks here once for the finished pass.

Record the guide revision, shot and comparison image in the work order.
Art approval stays with the human.
