# Parametric Base Body

The parametric base-body subsystem deforms a single-component, watertight, all-quad template mesh (**15,906 vertices**, **15,904 quads**, **0 non-manifold edges**) via continuous body parameters (`BodyParameters`), regresses joint locations $J(\beta)$, and automatically binds a **53-bone** armature (clavicles, arms, forearm twist, wrists, 5 fingers × 3 joints per hand, legs, and feet).

## Module Responsibilities

| Module | Responsibility |
| --- | --- |
| [server/app/models/body.py](../server/app/models/body.py) | Pydantic v2 data contracts (`BodyParameters`, `BodyPoseSpec`, `BodyBuildOptions`, presets) |
| [server/app/workflows/parametric_body_service.py](../server/app/workflows/parametric_body_service.py) | Staging I/O, Blender job creation/execution, FFmpeg video assembly |
| [server/app/engine/blender/parametric_body/template_mesh.py](../server/app/engine/blender/parametric_body/template_mesh.py) | Watertight all-quad template construction and automated topology validation |
| [server/app/engine/blender/parametric_body/deform.py](../server/app/engine/blender/parametric_body/deform.py) | Region-based smooth displacement fields, joint regression $J(\beta)$, and shape-key baking |
| [server/app/engine/blender/parametric_body/rig.py](../server/app/engine/blender/parametric_body/rig.py) | Automated 53-bone armature creation, Bone Heat + Dual Quaternion skinning, declarative pose application |
| [server/app/engine/blender/parametric_body/studio.py](../server/app/engine/blender/parametric_body/studio.py) | Shared studio lighting, cameras, and continuous motion verification |
| [server/app/workers/build_body.py](../server/app/workers/build_body.py) | Single headless Blender worker entry point (`build` / `verify`) |

## MCP Tools and CLI

| Task | MCP Tool | CLI (`cd server && uv run python -m app.interfaces.modeling ...`) |
| --- | --- | --- |
| Fetch preset parameter JSON | `get_parametric_body_profile(preset)` | `body-profile [anime_standard\|petite_slender\|curvy_tall\|athletic_masc]` |
| Build base body (`.blend`, GLB, multi-view renders) | `build_parametric_body(parameters, build_id, options?)` | `build-body --id ID [--preset PRESET \| --params FILE.json]` |
| Verify rig via static pose or motion clip | `verify_parametric_body_pose(parameters, review_id, pose?, motion_clip?)` | `verify-body --id ID [--pose FILE.json] [--motion upper_body\|hand_closeup\|walk]` |

Outputs are saved under `scratch/exports/modeling/bodies/<build_id>/` and `scratch/exports/modeling/body_reviews/<review_id>/`.

## Rig Range-of-Motion Guidelines

Hard angle clamps are intentionally omitted to allow expressive anime poses. Use the ranges below as guidelines for natural vs. stylized exaggeration in `BodyPoseSpec`:

| Parameter | Natural Range | Stylized Upper Bound | Notes |
| --- | --- | --- | --- |
| `shoulder_raise_deg` | `-8° .. +20°` | `+28°` | Slightly reduce `arm_raise_deg` during a shrug for a natural silhouette |
| `arm_raise_deg` | `-30° .. +80°` | `+110°` | Above `+40°`, pair with `arm_roll_deg` in `-15°..-25°` |
| `elbow_bend_deg` | `0° .. +120°` | `+135°` | Positive bends forward |
| `wrist_twist_deg` | `-65° .. +65°` | `-90° .. +90°` | Automatically split across `forearm_twist` (55%) and `hand` (45%); around `±85°` is stylized |
| `wrist_flex_deg` | `-45° .. +45°` | `-65° .. +65°` | Positive = palmar flexion, negative = dorsiflexion |
| `curl` (5 fingers) | `-0.15 .. +0.95` | `-0.25 .. +1.05` | `0.0` = neutral; `0.9..1.0` = staff/sword grip or closed fist |
| `knee_bend_deg` | `0° .. +125°` | `+140°` | Positive bends backward |
| `ankle_point_deg` | `-20° .. +30°` | `-25° .. +45°` | Negative = dorsiflexion (toe up), positive = plantarflexion (toe down / heels) |
