# YOLO Annotator Toolbar Text Overflow Fix Result 20260727

## Summary

Fixed the apparent flicker seen while holding `D` in the YOLO annotator. The
root cause was the toolbar metadata row wrapping when long recording image paths
and the `Saved ...` status text were displayed together.

## Changes

- Constrained the toolbar metadata area to a single line with overflow hidden.
- Let filename and status text shrink and ellipsize inside the available space.
- Kept the frame counter fixed width so it remains readable.
- Shortened successful save status text from the full label path to `Saved`.
- Left keyboard navigation behavior unchanged.

## Validation

```bash
node --check /tmp/tennisbot_yolo_annotator_inline.js
bun run check
uv run --project tools/yolo pytest tools/yolo/tests/test_annotator.py
```

All checks passed.
