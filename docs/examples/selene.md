# Example · Selene

Selene is a complete reference character demonstrating the full hierarchical assembly, physics layering, motion baking, and quantitative verification pipeline. **This demo was created purely through dialogue with a coding agent, without directly editing the `.blend` file in Blender.** All garment patterns, hair settings, and motion choreography below are specific to Selene's design. For the general process of building your own character, see [Character Development Overview](../character_development.md).

- **Preset ID**: `selene_mage`
- **Concept art**: [mage.png](../../characters/selene/references/mage.png)
- **Recipe & modules**: [recipe.json](../../characters/selene/recipe.json) defines body/face defaults, camera views, Studio parameters, and motion bindings. [assembly.py](../../characters/selene/assembly.py) orchestrates [outfit.py](../../characters/selene/outfit.py), [hair.py](../../characters/selene/hair.py), [portrait.py](../../characters/selene/portrait.py), [motions.py](../../characters/selene/motions.py), and [inspection.py](../../characters/selene/inspection.py).

## Building the Sample

Ensure your [CLI environment](../../README.md#trying-the-cli) is ready, then run from `server/` (outputs are written to `scratch/`):

```bash
uv run python -m app.interfaces.modeling build-assembly \
  --id selene-demo --preset selene_mage --no-walk --bake-motions breathe
uv run python -m app.interfaces.modeling inspect-motion \
  ../scratch/exports/modeling/assemblies/selene-demo/character.blend --motion breathe
uv run python -m app.interfaces.modeling render-assembly-motion selene-demo breathe
```

## Garment Layering and Contact Architecture

| Layer | Construction & Deformation |
| --- | --- |
| 0 | Watertight parametric base body + 53-bone base rig (with dynamic `HairChain_*` physics bone chains added). Adds semantic anime head parts (`Eye_L/R`, `Eyelid_L/R`, `Eyebrow_L/R` + `blink`/`smile`/`surprised`/`serious` shape keys), bodice, stockings, sleeves, and boots. |
| 1 | White base skirt: smooth $C^2$ radial-envelope all-quad mesh pinned at the pelvis, colliding against the arm-excluded lower-body collider and boot shells. |
| 2–3 | Purple side panels and back tail: collide against the baked white base skirt (the back tail also references the side panels), purple on both sides. Supports optional post-bake bone-local zero-phase smoothing (`stabilize_baked_cloth_panels`). |
| 4 | Folded cravat: pinned to the chest bone at the collar; lower section sways with chest acceleration and tilt. |
| 5 | Short shoulder cape with purple lining: locally offset along the bodice and sleeves. |
| Accessories & Hair | Belt, brooches, and pivot-hung ear/waist ornaments. Front skirt star-ring motif follows cloth UVs as embroidery. Hair uses hierarchical target-cascade multi-spring bone chains (`HairChain_*`) from [physics.py](../../server/app/engine/blender/anime_hair/physics.py) with bone-local BVH torso collision, one-sided torso backstop (`outward_dir`), and explicit `HairBoneColliderSpec` capsule colliders. The staff stands in display pose at rest and is gripped in the right hand during `attack`. |

### Modifier Order, Contact Correction, and Lighting

- **Skirt modifier stack**: `Armature → Cloth → LayerContactGN → Collision → Solidify`. Point caches are baked strictly from the inside out so each outer layer responds to the deformed single-surface inner mesh plus pre-solved moving colliders. Display lining/thickness is added last with `Solidify.use_even_offset` disabled.
- **Head & face integration**: Eye loops flow into brow, temple, and cheek; mouth loops flow into cheek and chin; the underside jaw border stitches directly into the body neck cross-section with quads while blending neck-to-head bone weights smoothly. Ears, eyes, hair roots, and face light direction reference the head rigid frame. Ear projection is tunable in Studio via `ears.projection_mm`. Facial shape keys are evaluated on the assembled mesh and exported directly to GLB.
- **Collision clearance & GN clamp**: Initial geometry and pin rows maintain explicit collision clearance with cloth self-collision enabled. Geometry Nodes contact correction searches nearby outward faces relative to a pelvis-following axis and clamps skirt displacement to **< 10 mm**; the shoulder cape uses upward local correction over the bodice and sleeves. If pin-row intersections or deep penetrations appear at rest, adjust garment patterns or collider assignments rather than forcing post-correction.
- **Showroom lighting & render engines**: All renders share `setup_showroom_studio()` with `AgX` color management. Iterative shape/motion/physics checks default to fast **`eevee`**, while final look-dev and `deliverables/` output use **`cycles`**—when re-rendering the same saved build, both engines evaluate the exact same baked physics cache (building anew with a different engine re-bakes physics).

### Secondary Dynamics, Tethers, and Moving Colliders

- **Cravat**: Preserves its folded silhouette via a spring model bending fore/aft and laterally from the pinned top edge to the hem based on mass, stiffness, and damping, clamped within the chest clearance budget. Displacements are baked to Blender shape keys and inspected frame by frame against chest, collar, cape, and staff. See [hanging_panel.py](../../server/app/engine/blender/layered_outfit/hanging_panel.py).
- **Hanging ornaments & tethers**: Swing is driven by anchor acceleration, tilt, and center-of-mass offset relative to the pivot. Waist ornaments are pulled toward the anchor only when slack, then constant-length tethers are bent between finalized endpoints. Ornaments with registered contact surfaces are tested against deformed meshes each frame and rotated outward as needed before baking tethers. White sleeves (both ends pinned), lace (seam pinned), and the shoulder cape (collar pinned) bake free-region deformation into shape keys with optional support-surface displacement limits. See [secondary_attachments.py](../../server/app/engine/blender/secondary_attachments.py) and [flexible_tether.py](../../server/app/engine/blender/flexible_tether.py).
- **Waist ornaments pushing cloth**: When waist ornaments contact the skirt, an envelope collider pushes the cloth simulation. A short static bake establishes anchor placement, then replicated moving colliders drive all motion cloth bakes from the inside out. If residual cloth/ornament intersection remains, the ornament is rotated outward within angular bounds against the baked cloth before baking its tether. Registered moving colliders appear in `surface_quality.moving_cloth_colliders`. See [hierarchical_cloth.py](../../server/app/engine/blender/layered_outfit/hierarchical_cloth.py).
- **Arm-excluded skirt collider**: Skirt Cloth collides against an arm-excluded lower-body collider so hands do not snag the fabric. Hand-vs-cloth intersections are caught during full-body inspection; high Jump landings widen arm clearance to keep hands clear of the skirt.

## Motion and Geometry Verification

- **Hair vs. cape & Breathe stability gate**: Hair collision evaluates the deformed cape surface every frame, fading contact push-out smoothly near open cloth edges and excluding collision push-out from velocity integration. Selene's `breathe` clip applies Gaussian smoothing over per-frame rotations. During build, all front/side/back hair vertices are checked in the head reference frame: the build aborts if displacement exceeds **2 mm/frame**, acceleration exceeds **0.8 mm/frame²**, or any cape intersection occurs (24 fps Breathe thresholds, logged under `breathe_hair_motion` in `assembly_report.json`). Re-measure any saved `.blend` with:
  ```bash
  uv run python -m app.interfaces.modeling measure-motion-quality FILE \
    --motion breathe --prefixes Back Bang_ SideLock_ SideBraid_ TempleBridge_ SeleneHair_Crown \
    --reference-bone head
  ```
  (In MCP `measure_motion_quality`, pass the bone name via `reference_bone`.)
- **Jaw underside contour**: Measure head-local midline underside Z at specified forward Y stations (`-Y` is forward) using `underside_depths_mm` in MCP `measure_face_profile` or via CLI:
  ```bash
  uv run python -m app.interfaces.modeling measure-face-profile FILE \
    --head SeleneHead --frame 12 --underside-depths-mm -60 -46 -34
  ```
  On Selene's sagittal midline, Z rises from the chin tip toward the throat before descending into the neck; `jaw_recess` controls indentation depth and `jaw_throat_rise_deg` controls the upward angle behind the chin.
- **Edit-ready wrist IK**: Selene's editable `.blend` includes `IK_Wrist.L/R` handles. In Pose Mode, align a handle to the wrist and raise the `Influence` of the corresponding `forearm_twist.L/R` IK constraint (default `0`).
- **Clip specifications**: `breathe`, `walk`, and `run` are **5 seconds** each (120 frames at 24 fps). `attack` steps forward with the left foot and swings the staff with the right hand across a crisp 6-frame strike followed by damped braking. `spin` includes a post-stop settle tail for cloth and ornaments. Because Blender and GLB differ in which layers replay dynamically, verify inner skirt, cravat, and shoulder cape dynamics in Blender and rendered videos.

## Studio Tunable Parameters

| Group | Tunable Controls |
| --- | --- |
| Motion | Idle arm spread; Walk/Run cadence, speed, and arm swing; Run forward lean; Jump height and airborne arms; Attack step distance, wrist trajectory, elbow, and torso yaw |
| Outfit | Base skirt and purple panel hems/flare, cape and cravat, sleeve puff/position/lace, boots, bodice, collar, gloves, stockings |
| Accessories | Belt, waist ornament and grimoire drop/size/anchor placement, earrings, staff length and finial |
| Body & Hair | Height, shoulder width, arm spacing, head/jaw/eye/nose ratios, ear size and position, long hair length and strand width |

`100%` ratios and `0` offsets reference the base recipe. Body proportions are applied before fitting garments, garment dimensions update cloth patterns, and accessory size/position is finalized before constructing pendulums, tethers, and colliders. Staff length scales longitudinally around the grip center so grip-zone thickness stays constant.
