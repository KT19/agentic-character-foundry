# Character Studio

Character Studio is an interactive web workspace for tuning component dimensions and motion parameters side by side against saved baselines, inspecting full-frame collision reports, and persisting accepted values directly back into `characters/<name>/recipe.json`. Candidate `.blend`, `.glb`, comparison frames, inspection reports, and on-demand MP4 videos are stored under `scratch/exports/modeling/assemblies/studio-<ID>/`.

## Interactive Tuning and Comparison

Start the backend and frontend following the [Web Studio setup instructions](../README.md#web-studio), then open the URL printed by Vite.

1. **Select character & motion**: Pick a character and a motion clip (defined in `motion_views` of `recipe.json`) from the header. If a baseline build matches the current saved revision, it loads in `Saved`; otherwise click `Build Saved` to generate it.
2. **Edit & build candidate**: In the right-hand `Inspector`, filter parameters by section tab, search query, or `Modified` toggle, adjust values via sliders or numeric inputs, and click `Build Preview`. Previews default to fast `Fast (EEVEE)` and can be switched to `Cycles` when needed (changing the render engine and clicking `Build Preview` creates a new build, with identical physics baking and collision-check precision; EEVEE and Cycles evaluate the same saved physics cache when re-rendering an existing saved build). The new result appears in `Candidate` on the same frame, with diff badges and a header candidate history selector for switching between previous trials.
3. **Compare 1-frame renders, 3D models & motion frames**:
   - In still and detail views, switch between `Split` (side-by-side), `Wipe` (overlay slider), and `Hold` (press-and-hold toggle), with scroll-wheel zoom and drag pan.
   - In `3D Model`, inspect `Saved` and `Candidate` GLBs with synchronized cameras, camera presets, and wireframe toggle.
   - In motion comparison, step frames with `←` / `→` keys or click warning markers on the timeline to jump straight to flagged frames.
4. **Play videos & inspect reports**: Click `Load Video` to render MP4 playback from the cached simulation (`Play` / `Space` to toggle playback), and open the structured `Report` drawer to inspect flagged intersections and frames.
5. **Apply to recipe**: Click `Apply` to persist the candidate's values to `characters/<name>/recipe.json`. After reloading, the applied version becomes the new `Saved` baseline for that motion.
6. **Reference loupe**: If the character directory contains images under `references/`, click `Reference` in the header to open a zoomable/pannable reference loupe panel on the left (hidden when no references exist).
7. **Deliver**: Once satisfied, click `Deliver` in the header to package `deliverables/<delivery_id>/` (`character.blend`, `character.glb`, `renders/*.png`, and optional `motions/*.mp4`). Existing delivery IDs are guarded by pre-validation and HTTP 409 on the server to prevent overwrites. Note that Studio `Deliver` may reuse an existing saved preview when motion videos are not included, and builds/renders with the default `eevee` engine when motion videos are included; for final **Cycles** lighting/material renders, full-frame inspection, and final delivery, use the CLI/MCP hierarchical delivery workflow in [Build, Inspection, and Rendering](hierarchical_assembly.md#build-inspection-and-rendering).

> **Note on single-frame vs. full-motion validation**: On each preview build, Studio bakes and inspects `idle` plus the selected motion across all frames, while rendering **1 comparison frame** upfront for fast turnaround. Additional frames and MP4s reuse the saved physics cache. Because proportion or pose changes can affect fit and contact across other clips, run [full-motion inspection](hierarchical_assembly.md#build-inspection-and-rendering) before final delivery.

Baseline comparison uses a revision hash derived from `recipe.json` plus the character and shared-engine Python sources involved in building. After editing geometry or motion code, click `Build Saved` to establish a baseline for the new revision. Re-rendering frames from older candidates reuses the camera stored in that candidate's build.

## Tunable Parameters

Available controls are declared per character in `recipe.json`—covering body/face ratios, garment dimensions, accessory placement, and motion speed or swing amplitudes. By convention, `100%` for ratios and `0` for offsets represent the original design baseline.

Every preview build runs the full assembly pipeline (rigging, cloth simulation, contact correction, secondary dynamics) and re-inspects fit and intersections on the deformed meshes. See [Layering, Contact, and Baking](hierarchical_assembly.md#layering-contact-and-baking).

## Adding Tunable Parameters

Declare stable component IDs and parameter IDs under `components` in a registered character's `recipe.json`. `section` groups controls into Inspector tabs, and `review_view` selects the target motion clip or detail render key (matching keys returned by `render_detail_views` in the assembly worker):

```json
{
  "components": {
    "jump": {
      "label": "Jump",
      "section": "Motion",
      "review_view": "jump",
      "parameters": {
        "height_cm": {
          "label": "Jump Height",
          "unit": "cm",
          "minimum": 15,
          "maximum": 24,
          "step": 0.5,
          "value": 20
        }
      }
    }
  }
}
```

- `value` is the currently accepted value, `minimum` / `maximum` define the character's valid range, and `step` controls UI increment precision.
- Both backend validation and UI controls are generated dynamically from `recipe.json`, with the UI always displaying relative deltas against the current saved `value`.
- Prefer model-independent ratios (`100%` baseline), offsets (`0` baseline), or character-scaled bounds. Builds accept any finite value within bounds and pass `component_settings` into geometry and attachment builders before cloth cache generation. If `layer_overrides` specifies absolute garment dimensions for the same layer, `layer_overrides` takes precedence. See [character_components.py](../server/app/models/character_components.py).

## Agent Tools and HTTP API

### MCP Tools

- `get_character_studio_profile(character_id)` — fetch declared components, accepted values, recipe revision, and saved baseline builds.
- `preview_character_components(character_id, request)` — pass `revision`, modified `component_settings`, `motion`, and optional 1-based `frame` (omitted parameters fall back to `recipe.json`).
- `render_character_preview_media(character_id, build_id, frame=...)` — render an additional frame, or omit `frame` to render an MP4 video from the cached build.
- `apply_character_preview(character_id, build_id)` — persist a chosen candidate to `recipe.json` (if the recipe revision changed, reload and rebuild the candidate first).
- Standard MCP and CLI hierarchical builds automatically use Studio-saved values as defaults (inspect with `uv run python -m app.interfaces.modeling assembly-profile PRESET_ID`).

### HTTP Endpoints (`/api/v1/studio`)

- `GET /characters` & `GET /characters/{character_id}` — list characters and fetch Studio profile
- `POST /characters/{character_id}/preview` — build a candidate preview
- `POST /characters/{character_id}/previews/{build_id}/media` — return an image URL when `?frame=23` is supplied, or a video URL when omitted
- `POST /characters/{character_id}/apply` — persist candidate values to `recipe.json`
- `POST /characters/{character_id}/deliver` — package a delivery under `deliverables/`
- `GET /characters/{character_id}/references/{filename}` — serve character reference images

Revision mismatches return **HTTP 409**; out-of-range or unknown parameter keys return **HTTP 422**. Unapplied candidates can be inspected via their `studio.json` and `spec.json` files. See [character_studio.py](../server/app/workflows/character_studio.py).

## Frontend Architecture

The React client ([client/src/modules/assembly-studio/](../client/src/modules/assembly-studio/)) implements a modular workspace in `AssemblyStudio`:

```mermaid
flowchart TB
    Header["StudioHeader — Character · Motion Clip · Candidate History · Reference · Deliver"]
    subgraph Workspace["AssemblyStudio Workspace"]
        direction LR
        Ref["ReferenceLoupePanel (optional)<br/>Zoom & pan concept art"]
        Stage["PreviewStage<br/>Still (Split / Wipe / Hold) · Synced 3D GLB<br/>Motion Scrubber + Warning Markers<br/>InspectionReportDrawer"]
        Insp["InspectorPanel<br/>Section Tabs · Search · Modified Filter<br/>Sliders & Numeric Inputs<br/>EEVEE / Cycles · Build Preview · Apply"]
    end
    Header --> Workspace
```

- `PreviewStage` — still comparison (`Split` / `Wipe` / `Hold`), synchronized 3D GLB viewer, motion scrubber with warning markers, and `InspectionReportDrawer`
- `InspectorPanel` — section tabs, search and modified-only filters, numeric/slider controls, render engine selector (`Fast (EEVEE)` / `Cycles`), and sticky action bar

API contract types are mirrored in [character_studio.py](../server/app/models/character_studio.py).
