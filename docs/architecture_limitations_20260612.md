# Architecture Limitations

Date: 2026-06-12

## Purpose

This document records the current architecture limitations in the rebuilt CameraCalibLab project.
It focuses on structural issues that will make future high-precision phase calibration harder if left unchanged.

## Short Version

The current architecture is a good MVP foundation, but it is not yet a complete architecture for high-precision phase calibration.

The main issue is that the project has low-level plugin registries and artifact contracts, but not a first-class concept for a complete calibration route.

The missing architectural layer is the route:

```text
capture -> decode -> refine -> calibrate -> validate -> sweep -> scorecard -> handoff
```

Without that layer, high-order phase calibration logic will keep accumulating in experiment runners, command modules, or one-off helpers.

## Limitations

### 1. Plugins Are Still Thin

The current plugin system is registry-based. That is useful, but most plugins are still thin function wrappers.

A mature method plugin should own:

- default parameters;
- input and output artifact contracts;
- applicability checks;
- gates and thresholds;
- diagnostics;
- metrics;
- failure explanations;
- report fragments;
- reproducible experiment defaults.

Current state: algorithms can be registered and called, but each algorithm does not yet carry its full validation and reporting contract.

### 2. Method Layer Is Not Thick Enough

The method layer should compose detector, solver, gates, metrics, diagnostics, and artifact writing.

Today, some method-specific behavior still lives in broader orchestration code such as experiment runners.
That is acceptable for smoke tests, but risky for high-order phase workflows.

Preferred direction:

```text
methods/
  phase/
    mono/
      photometric_candidate.py
      grid_reprojection.py
    stereo/
      reprojection.py
      pair_validation.py
```

Experiment runners should schedule methods, not encode the details of phase-specific algorithms.

### 3. No First-Class Route Layer

The old high-precision project was route-oriented, even if it was implemented as scripts.
It had preflight checks, route fixtures, validation sweeps, scorecards, readiness reports, and handoff reports.

The rebuilt project has pieces of this, but not a first-class route module.

Recommended direction:

```text
routes/
  phase_reprojection/
    preflight.py
    capture_plan.py
    run.py
    validation.py
    sweep.py
    scorecard.py
    handoff.py
```

This route layer should consume the lower-level plugin contracts and produce standard artifacts.

### 4. Phase Observation Data Model Is Too Thin

The generic `ObservationSet` is suitable for passive targets where the main output is `object_points` and `image_points`.

High-precision phase calibration needs richer intermediate data:

- per-view phase sequence metadata;
- wrapped and unwrapped phase state;
- decode confidence and masks;
- decode residuals;
- projected ROI definitions;
- photometric candidate model and selected candidate;
- PSF/ISP assumptions;
- grid-consistency validation;
- rejected control-point reasons.

These should be represented as first-class phase observation artifacts rather than buried in ad hoc diagnostics.

### 5. Mono and Stereo Are Separated at Solver Level, Not Route Level

The project separates mono and stereo method/solver files, which is good.
However, phase mono and phase stereo differ beyond the final solver.

Stereo phase calibration needs:

- left/right sequence pairing;
- per-camera decode summaries;
- common control-point matching;
- fixed-intrinsic stereo validation;
- stereo held-out and cross-validation reports;
- rectification and epipolar diagnostics;
- pair rejection reasons.

These responsibilities should live in stereo phase route code, not only in generic stereo solvers.

### 6. Simulation and Real Data Do Not Yet Share One Route Contract

The project can run synthetic experiments and real capture workflows, but the architecture does not yet force them through one shared route contract.

The desired shape is:

```text
same route config
  -> synthetic run
  -> rendered run
  -> real captured run
  -> validation sweep
  -> same metrics and reports
```

This matters because the project needs to compare real performance against simulated expectations without changing definitions between environments.

### 7. Diagnostics Are Present, But Not Yet Decision-Making Artifacts

The rebuilt project has diagnostics modules and hardware validation reports.
However, the route-level decision artifacts are still incomplete.

Missing architectural outputs:

- route scorecard;
- readiness blocker list;
- acceptance matrix;
- degradation gate summary;
- validation sweep acceptance;
- final handoff report;
- aggregate RMS summary.

These should become stable artifact contracts, not just Markdown summaries.

## Architectural Recommendation

Do not keep adding high-order algorithms directly into `experiments/runner.py` or command modules.

Before porting more advanced phase logic, add a route layer and make high-order workflows plug into it:

```text
routes/phase_reprojection
  owns the end-to-end calibration route

methods/phase/*
  own individual algorithms and metrics

detection/phase/*
  owns raw phase decoding and local refinement

solvers/*
  own numerical calibration/refinement only

experiments/*
  owns scheduling, sweeps, and artifact collection
```

This keeps the project pluginized while preventing the new codebase from becoming another collection of large workflow scripts.
