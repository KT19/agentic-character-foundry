# Reference Samples

This directory stores explicitly approved deliveries as reusable reference baselines, organized by sample ID.

Register a sample using MCP `save_character_sample(delivery_id, sample_id?)` or from `server/` via the CLI:

```bash
uv run python -m app.interfaces.modeling sample DELIVERY_ID --id SAMPLE_ID
```

Each registered sample provides:

- `character.glb` — baseline asset for visual and runtime review
- `character.blend` — full rig, cloth cache, and motion setup for inspection
- `renders/` and `motions/` — reference stills and videos

Always use a new `SAMPLE_ID` when registering a new revision.
