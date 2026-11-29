# Working in Agentic Character Foundry

## Workflow and Architecture Principles

- **Production workflow**: For a new character, place its recipe and assembly code under `characters/<name>/` and register it in `server/config/characters.json`. Use the shared engine to build and inspect, and rely on human judgment for visual design, styling, performance direction, and final touch-ups. Share reusable motions via `motions/index.json`. Only modify the shared engine when common generation, physics, or inspection capabilities need to be added or fixed. See [Character Development Overview](docs/character_development.md).
- **Separation of shared engine and character definitions**: Keep character-specific reference art, recipes, garments, colors, pose curves, and inspection targets in `characters/<name>/`. Keep shared engine code under `server/app/engine/` (base body `parametric_body/`, head/face `anime_face/`, ribbon hair and BVH scalp projection `anime_hair/`, clearance measurement `surface_clearance.py`, hierarchical cloth `layered_outfit/`, etc.) completely character-agnostic, passing shapes and collision targets from the character assembly.
- **Implementation basis and attribution**: Use standard CG/mathematical techniques and Blender's public Python API. Record citations for any references informing design or implementation. Before incorporating external code or assets, verify modification/redistribution terms and record required copyright notices and licenses.

## Hierarchical Character Modeling (Primary Pipeline)

- **Core sequence**: Start with `get_hierarchical_character_profile` → `build_hierarchical_character` (CLI: `assembly-profile` / `build-assembly`).
- **Coordinate convention**: Standardize rig and mesh left/right sides to Blender's anatomical coordinate system (facing `-Y`, up `+Z` → **`+X = .L / _L`**, **`-X = .R / _R`**).
- **Full-frame inspection before video**: Because `build_hierarchical_character` / `build-assembly` renders the Walk video by default (`render_walk=true`), pass `render_walk: false` with `bake_motions: [...]` (CLI: `--no-walk --bake-motions ...`) during builds. Then inspect `idle` and every baked motion clip (`walk`, `jump`, `run`, `attack`, `spin`, etc.) across all frames on the saved `.blend` using `inspect_character_motion` (CLI: `inspect-motion`), verifying `contacts`, `surface_quality`, `grips`, and `arm_diagnostics` before rendering videos with `render_assembly_motion`.
- **Rendering efficiency policy**: Unless the user explicitly requests otherwise, default to fast **`eevee`** (`render_engine="eevee"` / CLI `--engine eevee`) during iterative verification of geometry, motion, and physics. Use **`cycles`** only for final lighting/material/shader verification and `deliverables/` output.
- See [Hierarchical Character Modeling](docs/hierarchical_assembly.md) for full details.

## Quantitative Measurement First

Do not rely on visual guesswork alone when fixing floating parts, interpenetration, gaps, bulging, intersections, cloth rippling, chattering, frame-to-frame teleportation, side-profile imbalance, or bangs asymmetry. Always **measure in millimeters, degrees, and frames** before editing:

- **Static / single-frame surface clearance**: `measure_surface_clearance` (CLI: `measure-clearance`) for signed mesh-to-mesh distance (mm).
- **Face profile & symmetry**: `measure_face_profile` (CLI: `measure-face-profile`) for side-profile E-line (nose–lips–chin), ear fore/aft ratio, underside jaw contour, and frontal hair band left/right symmetry.
- **Full-frame motion inspection**: `inspect_character_motion` (CLI: `inspect-motion`) for intersections, grips, foot contact, and secondary motion across all frames.
- **Topology, cloth/hair stability, and motion quality**: `measure_motion_quality` (CLI: `measure-motion-quality`) for topology regularity, cloth rippling (dihedral angle `p95_dihedral_deg`, hem ripple `hem_radial_ripple_mm`), hair kinks (`max_centerline_turn_deg`), tip chattering (`chatter_vertices`), 1-frame jumps (`max_step_mm`), and left/right symmetry.
- If a needed measurement does not yet exist, add a reusable measurement tool under `server/app/engine/blender/` rather than writing a one-off workaround.

## Interactive Visual Comparison & Studio

- **Visual Candidate Gallery**: When iterating on look-dev choices that are hard to specify in words (facial features, palette, expressions, silhouette), use MCP `render_visual_gallery` (CLI: `visual-gallery`) to lay out an optional cropped reference (`reference.crop_box`) alongside multiple parameter candidates (`face_parameters`, `body_parameters`, `component_settings`, `expression`) in a contact sheet. Apply the user's chosen candidate to `characters/<name>/recipe.json` with `apply_visual_candidate` (CLI: `apply-candidate`), which persists `face_parameters`, `body_parameters`, and `component_settings` (`expression` is preview-only).
- **Character Studio (component tuning)**: Declare human-tunable parameters under `components` in `recipe.json` and consume them via `component_settings`. Generate candidates with `preview_character_components`, render additional frames or videos with `render_character_preview_media`, and persist accepted values with `apply_character_preview`. See [Character Studio](docs/studio.md).

## Motions, Grips, Accessories, and Cloth Collisions

- **Motion Index**: Store reusable motion definitions in `motions/index.json` and query/derive/register them via MCP `list_motions` / `get_motion_profile` / `save_motion_profile`. Standardize hierarchical Walk and Run videos to 5 seconds each (120 frames at 24 fps).
- **Cylindrical grips**: Define palm-local grip position, shaft axis, and finger angles with `CylindricalGrip`, solve the arm with `reach_hand`, and inspect all held frames via `grips` in `inspect_character_motion`. See [Authoring Cylindrical Grips](docs/motion_authoring.md#authoring-cylindrical-grips).
- **Hanging accessories & moving cloth colliders**: Separate hanging ornaments from their tethers, and check tether slack/length error, ornament swing, and cloth bend in `secondary_motion`. When an accessory pushes against cloth, solve the accessory motion first, register its moving collider with Cloth before baking, and verify `surface_quality.moving_cloth_colliders`.

## Workspace Management, Delivery, and Base Body Verification

- **Scratch vs. persisted configuration**: `scratch/` is a disposable, regenerable workspace for candidates, galleries, and intermediate renders. Always persist accepted settings in `characters/<name>/recipe.json` (and related character files).
- **Deliverables & samples**:
  - Package accepted final builds into `deliverables/<ID>/` (`character.blend`, `character.glb`, `motions/*.mp4`, `renders/*.png`) using `save_character_delivery(build_id, delivery_id?)` (CLI: `cd server && uv run python -m app.interfaces.modeling deliver BUILD_ID --id DELIVERY_ID`).
  - Exclude `deliverables/` and `samples/` when cleaning temporary workspace files.
  - Save explicitly approved reference builds with `save_character_sample` (CLI: `sample DELIVERY_ID --id SAMPLE_ID`). Always use a new ID for a new revision.
- **Standalone parametric base body verification**: Use `get_parametric_body_profile` → `build_parametric_body` → `verify_parametric_body_pose` (CLI: `body-profile` / `build-body` / `verify-body`). See [Parametric Base Body](docs/parametric_body.md).
