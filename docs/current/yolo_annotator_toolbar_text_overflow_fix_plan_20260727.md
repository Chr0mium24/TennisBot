# YOLO Annotator Toolbar Text Overflow Fix Plan 20260727

## Problem

When holding `D`, the annotator status changes to `Saved ...` while the current
image path is also shown in the toolbar. With long 4K recording image paths, the
filename and status text can exceed the available toolbar width and wrap onto a
second line. That makes the toolbar height change repeatedly and appears as a
screen flicker.

## Cause

This is a toolbar layout issue rather than an image rendering or keyboard event
problem. The metadata area is allowed to wrap with long filename/status text.

## Change

- Keep the toolbar metadata area on one line.
- Let the metadata area shrink inside the remaining toolbar width.
- Apply single-line ellipsis to filename and status text.
- Keep the existing button wrapping behavior for narrower viewports.

## Validation

- Parse-check the inline annotator script with Node.
- Run the annotator frontend TypeScript check with `bun`.
- Run the existing annotator backend unit test with `uv`.
