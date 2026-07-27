# YOLO Annotator Auto-Skip Toggle Plan 20260727

## Goal

Add a UI toggle that controls whether the annotator automatically advances to
the next image after a box is drawn and saved.

## Current Behavior

Drawing a box saves the current label and immediately loads the next image. This
is fast for one-ball-per-frame labeling, but it is inconvenient when the operator
wants to inspect or revise the current frame before advancing.

## Change

- Add an `Auto Next` toolbar toggle.
- Persist the toggle in `localStorage`.
- Default to enabled to preserve the existing workflow.
- When enabled, drawing a valid box saves and advances as before.
- When disabled, drawing a valid box saves but stays on the current image.
- Keep explicit `D` / `Next` behavior as save-and-next regardless of the toggle.

## Validation

- Parse-check the inline annotator script with Node.
- Run the annotator frontend TypeScript check with `bun`.
- Run the existing annotator backend unit test with `uv`.
