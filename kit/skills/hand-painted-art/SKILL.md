---
name: hand-painted-art
description: Plan, create or critique hand-painted game textures and brushwork when the user or approved asset style calls for painted surfaces. Applies to Blender texture paint and scripted equivalents. Low polygon counts, stylization or a watercolor post effect alone do not qualify.
---

For connected games use the producer's `get_assignment` editions. Treat a
migrated Markdown path as a document ID. Ask the producer for missing text
and return proposed edits for `save_document`. Only structured decisions
establish approval. File edits below apply only to Git-owned content.

# Hand-painted game art

Check the requested asset class in the game's style guide, brief and nearest
approved example. In a mixed scene, apply this workflow only to the painted
parts. Respect the current approval stage. For an early blockout, describe
where paint will carry detail and leave the geometry unpainted.

## Decide what the paint must communicate

Choose a cue the player should see from the gameplay camera and one detail
worth discovering up close. Identify the area that should stay quiet. Check
the grey silhouette first. If the shape fails there, return the finding to
modeling before spending time on paint.

Separate local colour from illumination according to the project. For dynamic
lighting, let pigment suggest grain, wear and growth. Rotate the light to
catch fixed shadows or glints. When painted lighting is intentional, follow
the approved light direction and check for doubled shading in the engine.

## Build an editable paint pass

1. **Wash.** Block broad colour regions from the approved palette. Follow a
   material change such as damp wood near soil. Check the reduced image
   before adding smaller marks. If the material reads only when enlarged,
   strengthen the big colour shapes first.
2. **Structure.** Draw a tapered dark mark along a vein, split or grain.
   On a separate mask, pull a lighter pigment alongside part of it. Offset
   the ends, skip sections and vary the separation. Let some marks stand
   alone. If the result resembles piping, shorten one side or drop it.
3. **Accents.** Group dry strokes where the form changes direction. Leave
   adjacent faces quiet. For example, break a few fibres at a torn stump
   rim and let the broad trunk carry the wash. Reserve isolated dots for
   places the player can inspect.
4. **Continuity.** Paint across UV boundaries in a projected view. Check
   padding at lower mip levels. Pose bending parts through the intended
   range and look for a stripe turning into a seam or a stretched stencil.

### Blender Texture Paint starting points

Use original tips and masks. Try these independently on the same swatch.
Adjust for texel density and tablet response. They are experiments from a
brush library study, with no dependency on an add-on.

| Intent | Starting settings | What to inspect |
|---|---|---|
| Soft wash | Space, 4% spacing, pressure on strength, random tip mapping, tiled mask | Overlap two passes and look for obvious repeats. |
| Broken grain | Space, 1% spacing, strength 0.53, random tip, view-plane mask | Taper a line along the form and interrupt it. |
| Chalk wear | Space, 1% spacing, strength 0.39, view-plane mapping | Zoom out after touching two corners. Remove distracting flecks. |

For scripted paint, save the seed and stroke paths. Sample a shared curve
for related marks, vary width along its length and offset the companion
along the local normal in texture space. Give each mark its own start, end
and opacity envelope. Avoid uniform noise across the whole asset.

## Deliver and evaluate

Keep the editable wash, masks and colour adjustments in the source. Use
curvature or occlusion as selection aids where useful. Choose which marks
survive by eye. Bake the approved channels using the
[materials workflow](../blender-materials/SKILL.md). Preserve the project's
atlas, lighting and texture budgets.

Compare wash alone and finished paint on the same mesh with the same camera,
exposure and lighting. Orbit the exported model, then check the game camera
in motion. If fine marks shimmer, simplify them before increasing resolution.
Report which cue survived, what changed at distance and any export mismatch.
For review packages supply the model and matched views to the producer.
