# Phase Method GitHub Survey

Date: 2026-06-11

## Goal

Survey existing GitHub/open-source projects related to phase shifting, structured light, and projector-camera calibration, then decide whether the standalone generic mono/stereo calibration project should reuse one directly or keep its own implementation.

## Short Answer

There are useful open-source references, but I did not find a ready-made generic mono/stereo camera calibration app that matches our planned scope:

- passive mono/stereo calibration with checkerboard, ChArUco, circle grid;
- active phase target capture;
- phase validation gates;
- simulation prediction;
- method comparison;
- runtime package export.

Most existing phase-shifting projects target structured-light 3D scanning or projector-camera calibration, not a general-purpose mono/stereo camera calibration workbench.

## Local Hardware Clarification

Our current hardware is camera + ordinary monitor/display, not a projector. Projector-camera projects below are reference material only.

For the standalone MVP, phase patterns are rendered on a screen and captured by the camera. We should not add projector intrinsics, projector extrinsics, or projector-camera calibration as first-class modules until there is a real projector workflow.

## Useful References

| Project / Source | Link | What It Covers | Fit For Our Project |
|---|---|---|---|
| OpenCV `structured_light::SinusoidalPattern` | https://docs.opencv.org/4.x/d5/de0/sinusoidalpattern_8hpp.html | FTP, PSP, and FAPS sinusoidal structured-light pattern generation/phase processing | Good API/reference baseline; OpenCV contrib dependency may be useful, but not enough for the full app |
| `jakobwilm/slstudio` | https://github.com/jakobwilm/slstudio | Real-time structured light scanning, hardware calibration, projector-camera setup | Strong reference for structured-light system design; larger C++ app, not a simple generic mono/stereo tool |
| `bytedeco/procamcalib` | https://github.com/bytedeco/procamcalib | Geometric/color calibration for projector-camera systems, multiple cameras/projectors | Good reference for projector-camera calibration workflow; Java/Bytedeco ecosystem |
| `kamino410/phase-shifting` | https://github.com/kamino410/phase-shifting | Robust 3-step phase-shifting, camera-display correspondences | Useful algorithm reference for phase correspondences |
| `elerac/structuredlight` | https://github.com/elerac/structuredlight | Generate/decode binary, gray, XOR, ramp, phase-shifting, stripe structured light | Useful Python-style structured-light pattern reference |
| `phreax/structured_light` | https://github.com/phreax/structured_light | 3-step phase-shift 3D scanner implementation | Useful conceptual reference; not a full calibration workbench |
| `jhacsonmeza/SLutils` | https://github.com/jhacsonmeza/SLutils | C++/CUDA structured-light utilities, phase unwrapping focus | Useful for advanced phase unwrapping ideas; heavier dependency profile |
| `SHU-FLYMAN/Visual-Guidence-Calibration` | https://github.com/SHU-FLYMAN/Visual-Guidence-Calibration | Out-of-focus camera calibration with iterative phase target | Very relevant research direction for phase target calibration; small research codebase |
| `alvarohub/Example_CameraProjectorCalibration` | https://github.com/alvarohub/Example_CameraProjectorCalibration | Camera-projector calibration example | Useful workflow reference for camera-projector extrinsics |
| `feiran-l/Structured-light-stereo` | https://github.com/feiran-l/Structured-light-stereo | Stereo camera + gray-code structured light dense reconstruction | Good reference for structured-light stereo pipeline, not direct phase calibration |

## Design Implications

1. Do not build the new project around a single GitHub dependency.
2. Use OpenCV primitives for checkerboard, ChArUco, circle grid, mono, stereo, and rectification.
3. Keep our own phase validation/session/package contracts because they are specific to the calibration workflow.
4. Borrow ideas from existing phase/structured-light projects for:
   - sinusoidal pattern generation;
   - phase-shifting decode;
   - phase unwrapping;
   - display-camera structured-light terminology, while excluding projector intrinsics/extrinsics from the MVP;
   - visualization and capture ergonomics.
5. Keep OpenCV contrib structured-light support as an optional comparison backend, not the only implementation.

## Recommended External Comparison Backends

The standalone project should support internal methods first, then add optional comparison adapters:

```text
comparison/backends/
  opencv_structured_light.py
  external_slstudio_notes.md
  external_procamcalib_notes.md
```

This lets us compare against known implementations without making the main calibration app depend on them.

## Updated Naming

The standalone project should not use a TennisBot-specific name.

Current generic working name:

```text
CameraCalibLab
```

Python package:

```text
camera_calib_lab
```

CLI command:

```text
camera-calib-lab
```

The name is still easy to change before the standalone repository is created.
