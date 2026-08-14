# ROS/Gazebo Far Target Run - 2026-06-15

## Goal

Repeat the real ROS/Gazebo headless backend motion test with a farther target
point. No local no-ROS robot chase fallback was used.

## Target

Published to `/omni3_api/target`:

```text
x = 3.0 m
y = 2.0 m
T = 6.0 s
```

Target distance from origin: `3.606 m`.

## Result

Status: **failed to move in Gazebo**.

What worked:

- Headless Gazebo/control stack launched.
- `omni3_hub` forwarded the target.
- `holonomic_point_controller` created a plan:
  - `D = 3.606 m`
  - `T = 6.000 s`
  - `v_peak = 1.202 m/s`
- `/cmd_vel` emitted nonzero velocity commands.
- Three rim velocity controller command topics emitted nonzero commands.

Measured command peaks:

- peak `/cmd_vel.linear.x`: `1.000 m/s`
- peak `/cmd_vel.linear.y`: `0.667 m/s`
- peak left rim command: `7.232`
- peak back rim command: `6.713`
- peak right rim command: `0.519`

Measured pose:

- initial `/omni3_pose`: approximately `(0.00000004, -0.00000006, 0.0)`
- final `/omni3_pose`: approximately `(0.00000006, -0.00000008, 0.0)`
- pose delta: `0.000000024 m`

Controller log:

```text
T expired: dist=3.606m v_peak=1.202m/s (0.000, -0.000) t=6.000s
```

## Interpretation

The farther target increased planner output and rim command magnitudes, but the
Gazebo model still did not translate. This reinforces the previous result:
the failure is after command generation, likely in the Gazebo physics / URDF /
wheel-joint response path rather than in WebSim, rosbridge, target forwarding,
or the high-level point controller.

## Next Checks

- Inspect whether `rim_*_joint` velocity commands change joint states.
- Verify the wheel collision/contact geometry and friction parameters.
- Check whether the base or `origin_link` is constrained/fixed in Gazebo.
- Fix the `model://omni3_description/meshes/*.stl` lookup warnings so the model
  loads cleanly.
