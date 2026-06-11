# CameraCalibLab Review UI

Static TypeScript/Bun review workbench for CameraCalibLab JSON artifacts.

## Build

```bash
bun test
bun run build
```

The generated files are written to `dist/`.

## Inputs

The app accepts CameraCalibLab JSON artifacts such as:

- experiment `result.json`;
- runtime `package.json` and `verification.json`;
- capture `manifest.json`;
- detector `observations.json`;
- calibration artifacts.
