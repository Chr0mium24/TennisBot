# Frontend Landing Error Check - 2026-06-15

## Goal

Measure frontend landing-point error without ROS/Gazebo and without any local
robot chase fallback.

This check only exercises the browser-side TypeScript simulator logic:

- launch physics
- simulated camera projection
- simulated detector triangulation
- frontend landing prediction state update

## Setup

- Camera baseline: `0.028 m`
- Sample count: `26`
- Cases:
  - default launch parameters
  - grid over `edgePosition = [15, 30, 50, 70, 85]`
  - grid over `direction = [-20, -10, 0, 10, 20]`
- Speed: `45.4`
- Launch height: `4.8 m`
- Frame step: `1 / 60 s`
- Compared `x/z` landing error in meters.

## Metrics

Two metrics were separated:

- `display_error`: what the current frontend prediction state would display.
- `vision_error`: landing error computed only after stereo triangulation
  produces enough 3D estimates to infer observed velocity.

## Result

| Metric | Ideal Noise | Default Noise |
| --- | ---: | ---: |
| sample count | 26 | 26 |
| display error mean | 0.0000 m | 0.0000 m |
| display error median | 0.0000 m | 0.0000 m |
| display error p90 | 0.0000 m | 0.0000 m |
| display error max | 0.0000 m | 0.0000 m |
| cases with any triangulated frame | 1 / 26 | 1 / 26 |
| cases with enough visual estimates for velocity | 0 / 26 | 0 / 26 |
| visual landing error | not measurable | not measurable |

Default launch case:

```text
params: edge=far, edgePosition=18, speed=45.4, direction=18.7, launchHeight=4.8
truth landing: [-2.206, 0.180, -4.804]
display prediction: [-2.206, 0.180, -4.804]
display error: 0.0000 m
stereo visible frames: 0 / 115
triangulated frames: 0 / 115
visual landing error: not measurable
```

## Interpretation

The current frontend displayed landing point is exact in this check because it
falls back to the known launch physics landing when no visual estimate exists.
That is useful for rendering a deterministic simulator target, but it should not
be read as camera/vision prediction accuracy.

With the current 2.8 cm baseline and camera mounting, the simulated stereo
pipeline almost never has both cameras detecting the ball at the same time. As a
result, the frontend cannot derive visual velocity, so visual landing error is
currently undefined rather than small.

## Follow-Up

- Add an explicit UI/readout state distinguishing `physics fallback` from
  `vision-derived prediction`.
- Tune camera pitch/FOV/mounts or use real calibration so both cameras can see
  the ball simultaneously.
- Re-run this check after stereo visibility is restored; then report visual
  landing mean/median/p90/max errors.
