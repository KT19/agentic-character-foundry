# Production and Review Workflow

The CLI and MCP server expose the full pipeline: base-body generation, hierarchical builds, quantitative inspection, rendering, and delivery. For interactive visual iteration, combine the Visual Candidate Gallery with [Character Studio](studio.md).

## Creating a New Character

For repository layout, character recipes, preset registration, and motion reuse, see [Character Development Overview](character_development.md). This page covers day-to-day build, comparison, inspection, and delivery commands.

## MCP Configuration

The CLI works out of the box after `uv sync` in `server/`. To invoke structured tools from an MCP-compatible host, register the local stdio server using [`mcp_config.example.json`](../mcp_config.example.json) and set `--directory` to the absolute path of your local `server/` folder. The example command (`uv run --extra mcp ...`) installs the optional MCP dependency automatically.

- Any MCP host supporting tool calls—including local models—can connect to the same server.
- Tool responses return local paths for generated images and videos; the host environment needs local file access to display them.
- If Blender is not on the MCP process's `PATH`, set `CHARACTER_FACTORY_BLENDER` to the Blender executable path.

## MCP Tools and CLI Reference

| Task | MCP Tool | CLI (`cd server && uv run python -m app.interfaces.modeling ...`) |
| --- | --- | --- |
| Read saved hierarchical character profile | `get_hierarchical_character_profile(preset)` | `assembly-profile PRESET_ID` |
| Render labeled visual candidate comparison sheet | `render_visual_gallery(request)` | `visual-gallery REQUEST.json` |
| Apply selected gallery candidate to `recipe.json` | `apply_visual_candidate(character_id, gallery_id, candidate_id)` | `apply-candidate CHAR_ID GAL_ID CAND_ID` |
| Build hierarchical character, bake physics & stills | `build_hierarchical_character(spec, build_id, options?)` | `build-assembly --id ID --preset PRESET_ID` |
| Inspect saved `.blend` for contacts, grips & dynamics | `inspect_character_motion(blend_path, options?)` | `inspect-motion BLEND_PATH --motion walk` |
| Measure signed surface clearance (mm) between meshes | `measure_surface_clearance(request)` | `measure-clearance BLEND_PATH --source SOURCE_PREFIX --target TARGET_PREFIX` |
| Measure face E-line, ear ratio, jaw contour & hair symmetry | `measure_face_profile(request)` | `measure-face-profile BLEND_PATH --head HEAD_MESH` |
| Measure cloth/hair stability, displacement & topology | `measure_motion_quality(request)` | `measure-motion-quality BLEND_PATH --prefixes MESH_PREFIX --motion walk` |
| Render motion video from baked cache | `render_assembly_motion(build_id, motion, samples?, render_engine?)` | `render-assembly-motion BUILD_ID walk` |
| Export lightweight real-time GLB variant | `build_runtime_character(glb_path, variant_id, triangle_ratio?)` | `build-runtime GLB_PATH --id VARIANT_ID` |
| List, inspect, register, or derive shared motions | `list_motions` / `get_motion_profile` / `save_motion_profile` | *(MCP or edit [motions/index.json](../motions/index.json) directly)* |
| Studio component preview, media & apply | `get_character_studio_profile` / `preview_character_components` / `render_character_preview_media` / `apply_character_preview` | *(Web Studio UI or HTTP API; see [Character Studio](studio.md))* |
| Package approved build into `deliverables/` | `save_character_delivery(build_id, delivery_id?)` | `deliver BUILD_ID --id DELIVERY_ID` |
| Save approved delivery as a reference sample | `save_character_sample(delivery_id, sample_id?)` | `sample DELIVERY_ID --id SAMPLE_ID` |
| Standalone parametric base body build & rig check | `get_parametric_body_profile` / `build_parametric_body` / `verify_parametric_body_pose` | `body-profile` / `build-body` / `verify-body` ([Parametric Base Body](parametric_body.md)) |

## Core Production Loop

1. **Check saved settings**: Run `assembly-profile` to inspect the character's current parameters and configuration.
2. **Compare visual candidates**: When tuning facial features, colors, or garments, pass `candidates` to `visual-gallery` to generate `sheet.png` (optionally including a cropped reference via `reference.crop_box`). Save the chosen candidate's body, face, and component parameters to `recipe.json` using `apply-candidate` (`expression` is preview-only).
3. **Build and inspect**: Run `build-assembly --no-walk --bake-motions ...` (MCP: `render_walk: false`, `bake_motions: [...]`) to bake target motions without rendering Walk upfront (using fast EEVEE during iteration), then run `inspect-motion` on `idle` and every baked clip to check contacts, cloth self-intersections, grips, secondary motion, and landing.
4. **Render and deliver**: After inspection passes, render MP4 clips with `render-assembly-motion` (switching to Cycles for final material/lighting sign-off), review stills and videos, and package the accepted build into `deliverables/<ID>/` with `deliver`. See [Build, Inspection, and Rendering](hierarchical_assembly.md#build-inspection-and-rendering).

```text
deliverables/DELIVERY_ID/
  character.blend
  character.glb
  motions/
    walk.mp4
    jump.mp4
    ...
  renders/
    bust_front.png
    full_front.png
    ...
```

## Inspecting Saved Actions

```bash
uv run python -m app.interfaces.modeling inspect-motion PATH_TO_CHARACTER.blend --motion walk
```

Each invocation inspects one action (`idle`, `walk`, `jump`, `run`, `attack`, `spin`, etc.) without rendering. To customize `rig_name`, `action_name`, `frame_step`, or extra `contacts` pairs (including `first_material_region`), pass a `MotionInspectionOptions` JSON file via `inspect-motion PATH_TO_CHARACTER.blend --options OPTIONS.json` on the CLI (or pass `options` to MCP `inspect_character_motion`). The JSON report covers:

- `arm_diagnostics` — arm bend angles and wrist twist/deviation metrics
- `contacts` — intersecting mesh pairs and exact frame numbers
- `surface_quality` — cloth panel self-intersections, max displacement, and `moving_cloth_colliders`
- `secondary_motion` — tether slack/length error, pendulum swing, and cloth bend
- `grips` — cylindrical grip clearance and out-of-grip intersection checks
- `jump_trace` / `foot_trace` — foot sole height and takeoff/landing timing

Use a larger `frame_step` for quick smoke checks during early iteration, and always run with the default `frame_step: 1` (every frame) before final sign-off.
