# BoardCameraConsole Migration Inventory

Date: 2026-06-11

## Copied From TennisBotCV

- Board backend: `board/backend`
- Board frontend source and generated static assets: `board/frontend`, `board/static`
- Board deployment and service helpers: `board/deploy`, `board/scripts`
- Hardware helper scripts and references: `board/hardware`
- Standalone recording utility: `scripts/data/record_stereo_video.py`
- Hardware camera check scripts: `scripts/hardware/test_camera_ffmpeg.py`, `scripts/hardware/test_camera_views.py`
- Compatibility import package: `src/boardweb`
- Tests: `tests/test_board_web_preview.py`

## External Inputs

- TennisWeb board embed artifacts are built from `/home/cr/Codes/TennisWebSim_seed`.
- Detector models should come from `/home/cr/Codes/TennisBallDetectorLab_seed`.
- Camera geometry packages should come from `/home/cr/Codes/CameraCalibLab_seed`.

## Verification Targets

```bash
uv run pytest
cd board/frontend && bun run build
```

## Next Cleanup In TennisBotCV

- Replace direct board source ownership with this seed or a submodule.
- Keep only integration documentation and references in the main repository.
