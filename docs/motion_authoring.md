# Authoring Hierarchical Motions

Pass a frame count and a pose callback into `MotionClip`, then call `keyframe_assembly` to bake all clips onto one continuous timeline. Because a short rest/idle lead-in precedes each clip, cloth caches, frame-by-frame inspection, and video renders all operate on the same `.blend` file. See [assembly_motion.py](../server/app/engine/blender/assembly_motion.py).

## Reusable Motion Samplers

| Motion | Shared Engine Helpers | Character-Side Parameters |
| --- | --- | --- |
| Breathe (breathing + blinking) | `BreatheProfile` / `sample_breathe` (chest/clavicle rise plus subtle neck/head micro-sway) and `keyframe_blink_cycle` (`blink` shape key) | Breath cycle length, chest/shoulder/head amplitudes, blink frame indices and durations |
| Walk & Run | `sample_gait` generates out-of-phase limb cycles, acceleration/deceleration, torso sway/yaw (`pelvis_yaw_deg` / `chest_yaw_deg`), and optional flight phase | `GaitProfile` cadence, travel speed, forward lean, twist, and arm swing amplitude |
| Jump | `hop_phases` computes takeoff, airborne, and landing weights; timeline aligns shoe soles to target heights | Takeoff and landing frames, hop height, limb poses |
| Spin | `SpinProfile` / `sample_spin` generates single-foot push-off, in-place turn, damped stop, and ~1 s cloth settle tail | Turn count, pivot foot, arm height, post-stop settle frames |
| Attack (swing & lunge) | `SwingAttackProfile` / `sample_swing_attack` drives 4 phases (ready, windup, strike, follow-through) with coupled torso/neck/head/off-hand motion; `FootStep` / `place_footsteps` preserves ground contact | 4 wrist targets and shaft directions, elbow pole, head tracking, step distance, torso yaw, and `CylindricalGrip` |
| Cylindrical prop grip | `reach_hand` solves elbow and wrist, distributing forearm twist across `forearm_twist` and `hand` (default 60% / 40%); `CylindricalGrip` aligns fingers and shaft | Grip center, finger bend angles, shaft orientation, garment clearance |

## Coordinate System, Timing, and Diagnostics

- **Anatomical coordinate convention**: Both rig and meshes follow Blender's standard anatomical orientation (facing `-Y`, up `+Z` → **`-X` = right `.R` / `_R`**, **`+X` = left `.L` / `_L`**). Passing left/right ground-contact surfaces to `keyframe_assembly` ensures baking and landing inspection evaluate the exact same surfaces. Use `place_feet` to lock a planted foot to the floor. See [locomotion.py](../server/app/engine/blender/locomotion.py), [combat_motion.py](../server/app/engine/blender/combat_motion.py), [motion_timing.py](../server/app/engine/motion_timing.py), and [assembly_motion.py](../server/app/engine/blender/assembly_motion.py).
- **Normalized swing-attack wrist offsets**: `SwingAttackProfile` is directly reusable across characters. Its four targets (such as `ready_wrist_offset`) are expressed relative to the rest shoulder in normalized arm-length units (`+` = outward, backward, upward). The shared engine reconstructs world wrist targets from each rig's dimensions and solves elbow bend, forearm twist, and shaft orientation. Setting `max_wrist_bend_deg` clamps the target shaft direction to what the wrist can reach while preserving the palm-to-shaft grip.
- **Timing & visual review**: Swing feel depends heavily on phase timing (ready, acceleration, braking, recovery). Inspect lateral torso lean from the front, forward lean and foot contact from three-quarter and side views, and in pivot moves like Spin pass pivot foot, opposite-foot lift, and stop timing into foot IK.
- **Full-frame inspection thresholds**: After applying a motion to a new body or outfit, run `inspect_character_motion` (default `frame_step=1` for all frames) and verify foot contact, body/cloth/prop intersections, and `arm_diagnostics` limits:
  - `wrist_local_twist_deg`: within **±55°**
  - `wrist_joint_deg` (combined bend): within **75°**
  - `wrist_deviation_deg` (lateral deviation): within **±35°**
  Compare planted-foot coordinates across frames during grounded phases, and review reports alongside videos rendered from the exact same cache. See [Build, Inspection, and Rendering](hierarchical_assembly.md#build-inspection-and-rendering).
- **Studio integration**: Expose tunable motion values (such as lunge distance or wrist offsets) under `components` in `recipe.json` so you can compare key frames and full-clip videos interactively in [Character Studio](studio.md).

## Motion Index (Reuse, Inheritance, and Registration)

Reusable motion profiles live declaratively in [motions/index.json](../motions/index.json). Create a new profile by specifying `generator` and `params`, or inherit from an existing ID via `base` and override only changed fields. Edit the JSON directly or use the MCP tools:

- **List & filter**: `list_motions(tag?, generator?)`
- **Inspect resolved parameters**: `get_motion_profile(motion_id, resolved=true)`
- **Register or derive**: `save_motion_profile(request)` (defaults to `overwrite=false` to prevent accidentally clobbering existing IDs)
- **Bind to a character**: Map clip names to Motion Index IDs under `motions` in `characters/<name>/recipe.json`

Example—deriving a slower walk from `walk_graceful_5s` (which uses `0.04` m/frame) in `motions/index.json`:

```json
{
  "walk_gentle_5s": {
    "generator": "gait",
    "base": "walk_graceful_5s",
    "params": { "speed": 0.03 }
  }
}
```

Then update `"motions": { "walk": "walk_gentle_5s" }` in the character's `recipe.json` (leaving other clips unchanged).

In the assembly, resolve each ID via [`resolve_motion_params`](../server/app/engine/motion_catalog.py) and pass the result to its sampler. For unique character-only motions that do not fit an existing sampler, implement custom pose logic inside the character assembly; to promote a new motion family to the shared library, extend both the shared samplers and [motion_index.py](../server/app/models/motion_index.py). Configure `motion_views` in `recipe.json` for every clip you want rendered to video.

## Authoring Cylindrical Grips

1. **Define the grip frame**: Orient the prop shaft along `+Z` in its display pose and measure the grip zone center, radius, and half-length. In hand-local coordinates (origin at wrist, `+Y` toward fingertips, `+Z` toward back of hand), inspect the inner palm and finger bases to choose `center_m` and `shaft_axis` for `CylindricalGrip`.
2. **Pose the fingers**: Curl all three joints of each finger so the thumb opposes the four fingers wrapping around the shaft. Store `finger_rotations_deg` on the character side and call `pose_fingers` during held frames. Re-tune finger angles and grip placement whenever body proportions, glove thickness, or shaft diameter change.
3. **Solve the arm and bake the prop**: Interpolate wrist trajectory and shaft aim, passing `hand_shaft_axis` to `reach_hand`. Use `min_elbow_bend_deg` and `soft_reach_m` to avoid straight-arm locking; if wrist bend becomes excessive, co-adjust wrist and shaft keys. `animate_handheld_prop` bakes the prop transform from the hand and registers body-vs-prop inspection targets.
4. **Inspect every held frame**: Check `grips` in `inspect_character_motion`. `signed_gaps_m` reports signed distances from deformed palm and per-finger vertices to the cylindrical shaft surface (positive = gap, negative = penetration). A frame passes as `held` when:
   - The palm, thumb, and at least 3 of the 4 remaining fingers are within **2.5 mm** of the shaft,
   - Cylinder penetration does not exceed **2 mm**,
   - `largest_open_arc_deg` (largest uncontacted angular gap around the shaft) is **≤ 200°**, and
   - `outside_grip_intersections` (body intersections with hardware or non-grip shaft regions) is empty.
   Always verify fingertip/thumb placement with close-up renders alongside `arm_angles` and garment `contacts`.

During a hold, finger poses and the hand-to-prop transform stay locked. Because contact inspection runs post-bake, re-grips or releases should be authored as distinct hold intervals with their own poses. See [handheld_prop.py](../server/app/engine/blender/handheld_prop.py) and [grip_inspection.py](../server/app/engine/blender/grip_inspection.py).

### Extending a solver for another character

Keep mesh selections, grip coordinates, and intended contact regions in the character assembly. Expose reusable solver behavior through a profile option with a default that reproduces existing clips. For example, the overhead hammer profile enables `stabilize_grip` when its shaft approaches the forearm axis.

For a shared solver change, compare the same existing character, recipe, Blender version, clip and frames before and after rebuilding. Inspect both saved builds for peak angles and their frame numbers, contact pairs, grip error and foot clearance. A saved delivery measures its own bake. Rebuild to verify changes to a solver. Record intentional attachment contact separately from free-moving surfaces before using intersection counts as acceptance thresholds.


For visible jitter on a quiet clip, measure frame-to-frame motion and acceleration relative to the attachment bone using `measure-motion-quality --reference-bone`. Inspect neighboring free strands as separate contact groups, including their fittings. Adjust the rest shapes where they overlap, then use `smooth_baked_rotations` on the affected chains and clip when needed. Check the filtered bake again for both contact and motion.
