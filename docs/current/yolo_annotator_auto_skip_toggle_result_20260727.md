# YOLO Annotator Auto-Skip Toggle Result 20260727

## Summary

Added a toolbar toggle that controls whether manual box drawing automatically
loads the next image after saving.

## Changes

- Added `Auto Next` / `Next On` / `Next Off` control to the annotator toolbar.
- Persisted the setting with `localStorage` key `tennis-yolo-auto-next`.
- Default behavior remains enabled, preserving the previous workflow.
- When `Next On`, drawing a valid box saves and advances to the next image.
- When `Next Off`, drawing a valid box saves and stays on the current image.
- Explicit `D` / `Next` remains save-and-next.

## Validation

```bash
node --check /tmp/tennisbot_yolo_annotator_inline.js
bun run check
uv run --project tools/yolo pytest tools/yolo/tests/test_annotator.py
```

All checks passed.
