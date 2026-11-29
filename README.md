# Agentic Character Foundry

English | [日本語](README.ja.md)

**A 3D character production platform built for coding agents**

Using Blender as a headless backend, Agentic Character Foundry takes a character from a rigged parametric base body through face, hair, layered garments, accessories, cloth/hair physics baking, quantitative frame-by-frame inspection, and animation rendering. Each character defines its own shapes, attachment anchors, and physics parameters while a shared engine handles generation, baking, and inspection.

**Agents can build everything from the base body to baked motions, while human judgment and touch-ups remain essential for final quality.** Delegate candidate generation, physics baking, and numerical verification to the agent, then review silhouette, facial aesthetics, materials, and motion direction—and apply any final refinements in Blender.

## Example · Selene

| Front | Back |
| :---: | :---: |
| <img src="docs/media/selene/full_front.png" width="320" alt="Full-body front render of Selene in purple and white attire with a golden staff beside her"> | <img src="docs/media/selene/full_back.png" width="320" alt="Full-body back render of Selene showing long hair and layered outer skirt"> |

| Attack · 2 s | Breathe · 5 s | Spin · ~4 s |
| :---: | :---: | :---: |
| ![Selene stepping forward and swinging her staff](docs/media/selene/attack.gif) | ![Selene breathing and blinking with gentle hair and ornament sway](docs/media/selene/breathe.gif) | ![Selene spinning with flaring skirt and ornaments settling after stopping](docs/media/selene/spin.gif) |

Selene's concept art was generated from a text prompt with ChatGPT; all stills and animations above are Blender renders of the 3D model built by this repository. **This Selene demo was created purely through dialogue with a coding agent, without directly editing the `.blend` file in Blender.** See [Example · Selene](docs/examples/selene.md) for reproduction commands and architecture details.

## Key Capabilities

- **Hierarchical Inside-Out Assembly**: Builds a watertight all-quad parametric base body (53-bone rig), stitches on an anime head and scalp-projected hair, layers inner garments and multi-layer cloth baked strictly inside-out, and attaches hanging ornaments and handheld props.
- **Quantitative Verification First**: Evaluates saved `.blend` files in millimeters, degrees, and exact frames—checking surface clearance, facial E-line/symmetry, full-frame mesh intersections, cloth self-intersections, cylindrical grips, foot contact, cloth rippling, hair kinks, and chattering.
- **Fast EEVEE Iteration & Cycles Delivery**: Defaults to fast `eevee` for iterative geometry, motion, and physics checks, switching to `cycles` for final lighting/material sign-off and `deliverables/` packaging (when re-rendering the same saved build, both engines evaluate the exact same baked physics cache; starting a new build with a different render engine re-bakes physics).
- **Interactive Comparison**: Supports labeled Visual Candidate Galleries (optional cropped concept art + multiple parameter variants) and a React/Three.js **Web Studio** for 1-frame Split/Wipe/Hold comparison, synchronized 3D GLB inspection, motion scrubbing, and recipe persistence.

## Getting Started with a Coding Agent

1. Clone this repository and open the folder in VS Code (or your preferred IDE/agent host).
2. Describe the character you want to build in plain text. Concept art or reference images are optional—attach them alongside your prompt if you have them.
3. To refine facial features, hairstyles, or proportions, ask the agent to render a Visual Candidate Gallery so you can compare labeled options side by side and feed back your choices.

Coding agents with workspace and terminal access can author new characters and drive the full pipeline via the CLI (see below). For registered characters, builds, visual galleries, inspections, and deliveries can also be invoked through the optional MCP server (creating and registering a brand-new character's assembly code requires editing repository files).

## Building Your Own Character

1. Add a recipe (`recipe.json`) and assembly code under `characters/<name>/`, and register the preset in [server/config/characters.json](server/config/characters.json).
2. Select reusable motions from [motions/index.json](motions/index.json), or derive/add shared motion profiles.
3. Build, bake, and inspect with the shared engine, then review renders, videos, and inspection reports to tune and finalize.

Day-to-day character iteration stays inside `characters/<name>/`. Extend `server/app/engine/` only when a new shared generation, physics, or measurement capability is needed. See [Character Development Overview](docs/character_development.md) · [Architecture and Maintenance](docs/architecture.md).

## Trying the CLI

Prerequisites: **Python 3.12+**, [`uv`](https://docs.astral.sh/uv/), and **Blender** (plus **`ffmpeg`** for rendering MP4 videos). Add Blender to your `PATH` or set `CHARACTER_FACTORY_BLENDER` to the Blender executable path.

### Build Your First Base Body

Run from the repository root:

```bash
cd server
uv sync
uv run python -m app.interfaces.modeling build-body --id first-body --preset anime_standard
```

This writes a rigged `.blend`, `.glb`, and multi-view renders to `scratch/exports/modeling/bodies/first-body/`. To customize proportions, export defaults with `body-profile anime_standard`, edit the JSON, and pass it to `build-body --params`. See [Parametric Base Body](docs/parametric_body.md).

## MCP Integration (Optional)

MCP-compatible hosts can invoke builds, visual galleries, inspections, motion catalog queries, and delivery as structured tools. Copy [mcp_config.example.json](mcp_config.example.json) into your host configuration and set `--directory` to the absolute path of your local `server/` folder (`uv run --extra mcp` installs the optional MCP dependency automatically). See [MCP Configuration & Tool Reference](docs/workflow.md#mcp-configuration).

## Web Studio

Web Studio lets you tune recipe-declared component parameters in the browser, compare `Saved` vs. `Candidate` renders (`Split` / `Wipe` / `Hold`) and synchronized 3D GLBs, inspect full-frame collision reports, and save accepted values back to `recipe.json`. See [Character Studio](docs/studio.md).

Start the backend server from the repository root:

```bash
cd server
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal (Node.js 22 recommended), start the Vite frontend and open the printed URL:

```bash
cd client
npm ci --legacy-peer-deps
npm run dev
```

## Documentation

- [Character Development Overview](docs/character_development.md) — workflow, change boundaries, and new character checklist
- [Architecture and Maintenance](docs/architecture.md) — repository layout, execution model, and shared engine entry points
- [Hierarchical Character Modeling](docs/hierarchical_assembly.md) — assembly inputs, inside-out cloth baking, inspection metrics, and real-time GLB export
- [Authoring Hierarchical Motions](docs/motion_authoring.md) — motion samplers, Motion Index inheritance, and cylindrical prop grips
- [Production and Review Workflow](docs/workflow.md) — MCP setup, full MCP/CLI reference, and delivery structure
- [Character Studio](docs/studio.md) — Web Studio UI, tunable component schema, and HTTP/MCP APIs
- [Parametric Base Body](docs/parametric_body.md) — watertight template mesh, 53-bone rig, and range-of-motion guidelines
- [Example · Selene](docs/examples/selene.md) — full reference character walkthrough
- [AGENTS.md](AGENTS.md) — operational rules for coding agents working in this repository

## Development

From `server/`, run the test suite (including the MCP layer) and static type checks:

```bash
uv run --extra mcp pytest
uvx pyrefly check
```

See [Development Checks](docs/hierarchical_assembly.md#development-checks) for Blender integration tests.
