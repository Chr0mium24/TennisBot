# CameraCalibLab Review UI

Static TypeScript/Bun review workbench for CameraCalibLab JSON artifacts.

## Build

```bash
bun test
bun run build
```

The generated files are written to `dist/`.

## Preview Local Images

Build the UI and serve the repository root so capture paths such as `captures/local/.../image.png` are reachable:

```bash
bun run build
bun run serve
```

Open `http://localhost:4173/frontend/review/dist/`.

## Inputs

The app accepts CameraCalibLab JSON artifacts such as:

- experiment `result.json`;
- runtime `package.json` and `verification.json`;
- capture `manifest.json`;
- detector `observations.json`;
- calibration artifacts.
