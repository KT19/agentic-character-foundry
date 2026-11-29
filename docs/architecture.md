# Architecture and Maintenance

## Repository Layout

| Path | Responsibility |
| --- | --- |
| [server/app/engine/](../server/app/engine/) | Shared base body, rig, face, cloth, contact, texture atlas generation, motion catalog resolution, and GLB I/O |
| [server/app/engine/blender/](../server/app/engine/blender/) | Blender backend built on Blender's public Python API (`bpy`, `bmesh`, `mathutils`) for body/face/rig/cloth/contact assembly and evaluation |
| [server/config/characters.json](../server/config/characters.json) | Maps preset IDs to character `recipe.json` paths |
| [characters/](../characters/) | Character-specific concept art, recipes (defaults and Studio components), garment patterns and layers, pose curves, and inspection targets |
| [motions/](../motions/) | Reusable, inheritable shared motion catalog ([motions/index.json](../motions/index.json)) |
| [server/app/workflows/](../server/app/workflows/) | Orchestration for character selection, builds, visual galleries, rendering, inspection, Studio, and delivery |
| [server/app/workers/](../server/app/workers/) | Headless Blender worker scripts executing builds, batch gallery renders, motion videos, and inspections |
| [server/app/interfaces/](../server/app/interfaces/) · [server/app/api/](../server/app/api/) | Entry points for MCP (`app.interfaces.mcp`), CLI (`app.interfaces.modeling`), and Web Studio HTTP API, sharing input contracts in [models/](../server/app/models/) |
| [client/](../client/) | Web Studio frontend for visual comparison, parameter tuning, inspection, and delivery |

## Execution Model

- **Unified workflow layer**: MCP (`app.interfaces.mcp`), CLI (`app.interfaces.modeling`), and Web Studio API all invoke the same workflow services. Hierarchical builds resolve presets from the catalog, bake the character's texture atlas, and launch the Blender assembly worker. The shared engine receives geometry, poses, collision targets, and measurement targets as explicit arguments.
- **Headless Blender execution**: The server spawns the locally installed Blender binary as a subprocess (`blender -b -P ...`). Blender's embedded Python provides `bpy`, `bmesh`, and `mathutils`, and handles all `.blend` I/O. See [blender_runner.py](../server/app/workflows/blender_runner.py) and the [Blender Python API documentation](https://docs.blender.org/api/current/).
- **Pure-Python timing & spring integration**: Motion phase interpolation and spring integration run in pure Python, while Blender applies the evaluated values to bones and shape keys and inspects the deformed scene geometry. See [motion_timing.py](../server/app/engine/motion_timing.py), [secondary_motion.py](../server/app/engine/secondary_motion.py), and [motion_catalog.py](../server/app/engine/motion_catalog.py).
- **Visual Candidate Gallery**: Interactive look-dev uses [visual_gallery.py](../server/app/workflows/visual_gallery.py) and [render_gallery.py](../server/app/workers/render_gallery.py) to crop optional reference art, batch-render parameter candidates into a labeled contact sheet, and apply the selected candidate to `recipe.json`.
- **Studio preview & cache reuse**: Studio Web API and MCP read component definitions, build candidates with baked physics caches plus a single comparison frame and full-frame inspection results, and reuse stored camera settings and caches for additional frames or videos. See [Character Studio](studio.md).

## Where to Make Changes

- **Character-specific choices**: Put body/face defaults, palette, part composition, garment patterns, attachment pivots, motion bindings, and inspection targets in `characters/<name>/`. Expose Studio-tunable values under `components` in `recipe.json` and consume them via `component_settings`. See [Adding Tunable Parameters](studio.md#adding-tunable-parameters).
- **Shared motions**: Put reusable timing/gait/spin/attack profiles in `motions/index.json`. Character assemblies resolve the profile ID from `recipe.json` and pass it to shared samplers, supplying character-specific foot soles, prop-to-hand grips, and custom accents. See [Authoring Hierarchical Motions](motion_authoring.md).
- **Shared engine logic**: Put reusable mesh generation, rigging, curve/cross-section utilities, cloth/hair solvers, contact correction, and quantitative measurements in `server/app/engine/`. When a character build reveals a missing calculation or metric, add it to the shared engine with generic inputs. See [Character Development Overview](character_development.md).
- **Assembly contract**: `assemblies` in [characters.json](../server/config/characters.json) maps each preset ID to a `recipe.json` path relative to `characters/`. The server invokes `atlas.bake_atlas(atlas_dir, skin_hex, settings)` in the same directory, and the Blender worker calls `assembly.assemble(job, out_dir)`. The assembly returns an `AssemblyScene` containing cloth layers, review frames, action names, renders, and audit reports; the worker saves the `.blend` and optional `.glb`. See [assemble_character.py](../server/app/workers/assemble_character.py) and [assembly_export.py](../server/app/engine/blender/assembly_export.py).
- **Recipe fields & preset removal**: Builds read `profile`, `atlas`, `layer_names`, and `fitted_layer_fields` from `recipe.json`, and `motion_views` defines cameras for video clips. To remove a preset, delete its directory and catalog entry (and update `default_assembly` if needed). See [character_assembly.py](../server/app/models/character_assembly.py) and [character_assembly_service.py](../server/app/workflows/character_assembly_service.py).

## Shared Engine Entry Points

| Domain | Shared Entry Points |
| --- | --- |
| Head & Hair | [anime_face/](../server/app/engine/blender/anime_face/) (face, ears, neck) · [anime_hair/](../server/app/engine/blender/anime_hair/) (strand generation, scalp projection, hair physics & collisions) |
| Cloth & Accessories | [hierarchical_cloth.py](../server/app/engine/blender/layered_outfit/hierarchical_cloth.py) (layered panels & baking) · [layer_contact.py](../server/app/engine/blender/layer_contact.py) (contact correction) · [secondary_attachments.py](../server/app/engine/blender/secondary_attachments.py) (hanging ornament dynamics) |
| Body & Prop Motion | [assembly_motion.py](../server/app/engine/blender/assembly_motion.py) (interpolation & timeline) · [handheld_prop.py](../server/app/engine/blender/handheld_prop.py) (prop holding) · [grip_inspection.py](../server/app/engine/blender/grip_inspection.py) (grip verification) |
| Geometry & Motion Metrics | [surface_clearance.py](../server/app/engine/blender/surface_clearance.py) (signed clearance) · [surface_profile.py](../server/app/engine/blender/surface_profile.py) (face profile & symmetry) · [motion_quality.py](../server/app/engine/blender/motion_quality.py) (cloth/hair/topology stability) |

## Workspace and Storage

| Directory | Contents |
| --- | --- |
| `characters/<name>/` | Git-tracked design, concept art, recipes, and assembly code |
| `motions/` | Git-tracked reusable motion catalog |
| `scratch/exports/` | Disposable in-progress builds, candidates, and comparison galleries organized by build ID |
| `deliverables/<ID>/` | Accepted final `.blend`, `.glb`, stills (`renders/`), and videos (`motions/`) |
| `samples/<ID>/` | Copies of explicitly approved deliverables kept as reference baselines |
| [docs/media/](media/) | Stills and GIFs embedded in documentation |

Before cleaning `scratch/` or handing off work, verify that accepted values are saved under `characters/`. After clearing `scratch/`, click `Build Saved` in Web Studio to regenerate baseline comparison builds from saved recipes. See [Production and Review Workflow](workflow.md).

## Physics Verification

Cloth layers reference deformed inner surfaces and resolve contacts strictly from the inside out. Hierarchical builds rely on saved cloth point caches: the inspection worker evaluates the saved `.blend` frame by frame to measure garment/prop intersections, cloth self-intersections, and jump takeoff/landing contact. Inspection pairs and left/right ground-contact surfaces are registered by each character's assembly. See [Hierarchical Character Modeling](hierarchical_assembly.md).
