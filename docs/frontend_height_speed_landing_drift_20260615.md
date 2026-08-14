# Frontend Height/Speed Landing Drift Check - 2026-06-15

## Goal

Check whether changing frontend launch height and speed restores stereo
recognition, then measure whether the vision-derived landing prediction drifts.

No ROS/Gazebo backend and no local robot chase fallback were used.

## Setup

- Camera baseline: `0.028 m`
- Base launch parameters:
  - `edge = far`
  - `edgePosition = 18`
  - `direction = 18.7 deg`
- Height grid: `[1.2, 1.6, 2.0, 2.4, 3.0, 3.6, 4.2, 4.8] m`
- Speed grid: `[12, 18, 24, 30, 36, 42, 45.4, 50]`
- Tested cases: `64`
- Frame step: `1 / 60 s`

Metrics:

- `estimatedFrames`: frames with stereo triangulated ball estimate.
- `predictionFrames`: frames after at least two estimates, where frontend can
  infer velocity and produce a vision-derived landing prediction.
- `finalError`: final visual prediction error vs. physics truth landing.
- `driftFromFirst`: maximum x/z landing prediction movement relative to first
  vision-derived prediction.

## Result

Recognition improved after height/speed changes:

- Recognized cases with default noise: `59 / 64`
- Non-recognized examples:
  - `height=4.2, speed=45.4`
  - `height=4.2, speed=50`
  - `height=4.8, speed=42`
  - `height=4.8, speed=45.4`
  - `height=4.8, speed=50`

## Useful Cases

### Height 3.6 m, Speed 45.4

This is a small change from the current default speed.

Ideal/no-noise:

- stereo estimated frames: `16`
- prediction frames: `22`
- first velocity estimate: `1.283 s`
- final error: `0.0051 m`
- drift from first prediction: `0.0114 m`
- max step drift: `0.0008 m`

Default noise:

- stereo estimated frames: `16`
- prediction frames: `22`
- first velocity estimate: `1.283 s`
- final error: `0.1634 m`
- drift from first prediction: `19.0995 m`
- max step drift: `19.1775 m`

Interpretation: geometry is good enough, but default pixel/noise settings can
create huge transient outliers. The final estimate can recover, but the landing
marker will visibly jump.

### Height 4.8 m, Speed 36

Ideal/no-noise:

- stereo estimated frames: `20`
- prediction frames: `19`
- first velocity estimate: `1.600 s`
- final error: `0.0082 m`
- drift from first prediction: `0.0518 m`
- max step drift: `0.0606 m`

Default noise:

- stereo estimated frames: `20`
- prediction frames: `19`
- final error: `12.4192 m`
- drift from first prediction: `16.8450 m`
- max step drift: `18.5693 m`

Interpretation: recognition works, but noisy prediction is unstable.

### Height 2.0 m, Speed 42

Ideal/no-noise:

- stereo estimated frames: `72`
- prediction frames: `71`
- first velocity estimate: `0.017 s`
- final error: `0.0869 m`
- drift from first prediction: `0.0711 m`

Default noise:

- stereo estimated frames: `72`
- prediction frames: `71`
- final error: `5.1889 m`
- drift from first prediction: `18.8521 m`

Interpretation: the ball is visible almost the whole flight, but default noise
still dominates because the 2.8 cm baseline makes depth very sensitive.

## Answer

Changing height and speed can restore stereo recognition. In ideal/no-noise mode,
landing drift is small, usually centimeters for the useful cases above.

With the current default noise model, the prediction drift is large. It can jump
by roughly `16-20 m` in bad frames, even when the final estimate sometimes lands
closer. This should be treated as instability from pixel noise with a short
2.8 cm stereo baseline, not as a robot-control issue.

## Recommended Next Step

For frontend debugging, use:

```text
launchHeight = 3.6 m
speed = 45.4
```

Then either disable/reduce vision noise or add a prediction stability filter
before trusting the visual landing marker.
