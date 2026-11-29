# Character Development Overview

Coding agents can automate the full pipeline from parametric base-body generation to facial modeling, rigging, motion authoring, cloth and hair physics baking, rendering, and frame-by-frame inspection. Humans guide silhouette, facial aesthetics, material look-dev, and motion direction, and perform final adjustments or touch-ups in Blender. Combining visual candidate renders with quantitative inspection reports lets you verify both artistic intent and measurable issues such as intersections or foot contact.

## Where to Make Changes

| Goal | Target Location |
| --- | --- |
| Create a new character or adjust face, hair, garments, palette, sizing, or placement | Place recipe, assembly, geometry, and material modules under `characters/<name>/`. Register new presets in [server/config/characters.json](../server/config/characters.json). |
| Tune a character's poses, grips, cloth pin groups, colliders, or inspection pairs | Configure in that character's recipe and assembly modules. |
| Reuse a locomotion/spin/attack style across characters or add variants | Reference, inherit from, or add profiles in [motions/index.json](../motions/index.json), then select the ID in each character's recipe. |
| Add missing shared generation, deformation, physics, or measurement capabilities, or fix shared engine bugs | Edit [server/app/engine/](../server/app/engine/). Keep engine functions character-agnostic by accepting geometry and collision targets as arguments. |
| Change build/delivery orchestration or external APIs | Check workflows in `server/app/workflows/` and entry points in `server/app/interfaces/` or `server/app/api/`. |

Normal character work stays inside `characters/<name>/` using the existing engine. For example, if a sleeve intersects an arm, inspect the sleeve pattern, attachment anchor, and registered colliders first; only investigate the shared contact solver if registered collision pairs fail to resolve under valid inputs. See [Architecture and Maintenance](architecture.md).

## End-to-End Workflow

```mermaid
flowchart TD
    Design["Human defines visual & motion direction"] --> Character["Author recipe & assembly in characters/"]
    Catalog["Select motions from motions/index.json"] --> Character
    Character --> Build["Agent builds & bakes via shared engine"]
    Build --> Review["Review renders, videos & full-frame inspection reports"]
    Review --> Human["Human picks candidates & refines details"]
    Human -->|Persist tuned parameters & geometry| Character
    Human -->|Approve| Delivery["Render final Cycles build & save to deliverables/"]
```

## New Character Checklist

1. **Establish the base body**: Describe the target proportions and motions (attach concept art if available). Export initial parameters with `body-profile`, then run `build-body` and `verify-body` to confirm silhouette and rig range of motion. See [Parametric Base Body](parametric_body.md).
2. **Create character definitions**: Add the files below under `characters/<name>/` (use a valid Python module name) and register the preset ID and recipe path under `assemblies` in `server/config/characters.json`. See [Assembly Contract](architecture.md#where-to-make-changes).
3. **Assemble inside-out**: Attach the head, hair, and fitted inner garments to the rigged base body, then layer outer cloth, accessories, and handheld props. Register pin groups and colliders and verify static-pose fit first. Review geometry visually, apply any manual Blender refinements needed, and store reusable parameters or assets inside the character directory so builds remain reproducible. See [Hierarchical Character Modeling](hierarchical_assembly.md).
4. **Bind motions**: Select shared profiles in `motions/index.json` and map clip names to motion IDs under `motions` in `recipe.json`. In the assembly, resolve those profiles and bake them with the shared samplers plus character-specific ground-contact meshes and handheld props. Keep character-specific tweaks in the recipe and promote reusable variants to the catalog. See [Motion Index](motion_authoring.md#motion-index-reuse-inheritance-and-registration).
5. **Compare, inspect, and deliver**: Review stills and videos for silhouette, materials, and motion flow, and run full-frame inspection on the saved `.blend` file. Diagnose contact or instability issues using the reported mesh pairs and frame numbers. Render the final build in Cycles and package approved outputs into `deliverables/`. See [Production and Review Workflow](workflow.md).

| File in `characters/<name>/` | Purpose |
| --- | --- |
| `recipe.json` | Initial body/face parameters, cloth layers, Studio tunable components, shared motion IDs, and camera views |
| `assembly.py` | Calls the shared engine to assemble parts, bake poses and physics, and configure renders and inspection targets |
| `atlas.py` | Generates character textures from palette and textile patterns |
| `references/` (optional) | Concept art and visual reference images |

For a complete reference implementation, see [Example · Selene](examples/selene.md).
