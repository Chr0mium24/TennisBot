# ROS/Gazebo Headless Simulation Run - 2026-06-15

## Goal

Run one real backend simulation with Gazebo headless, ROS control stack, and the
Omni3 API hub. Do not use any local no-ROS robot chase fallback.

## Commands

Started the backend:

```bash
cd /home/cr/Codes/TennisBot/TennisWebSim/apps/tennisweb
bash scripts/start-gazebo-headless.bash
```

Sent a target through the API topic:

```bash
ros2 run omni3_api send_target_pose 1.0 0.5 3.0
```

Used a temporary Python probe node to subscribe to:

- `/omni3_pose`
- `/cmd_vel`
- `/left_joint_velocity_controller/commands`
- `/back_joint_velocity_controller/commands`
- `/right_joint_velocity_controller/commands`

## Result

Status: **partial / blocked at physical Gazebo motion**.

What worked:

- Headless Gazebo/control stack launched.
- `spawn_entity.py` successfully spawned entity `omni3`.
- `joint_state_broadcaster` and three rim velocity controllers loaded and
  activated.
- `cmd_vel_to_rims`, `omni3_hub`, and `holonomic_point_controller` started.
- `/omni3_api/target` was forwarded to `/target_pose`.
- The point controller generated a plan to `(1.0, 0.5)` over `3.0 s`.
- `/cmd_vel` emitted nonzero velocity commands.
- All three rim velocity controller command topics emitted nonzero commands.
- No `gzclient` process was present during the run.

What failed:

- `/omni3_pose` stayed effectively at the origin.
- Pose delta over the target run was about `3.4e-7 m`.
- The controller reported timeout with the robot still about `1.118 m` from the
  target.

Measured command peaks from the probe:

- peak `/cmd_vel.linear.x`: `0.667 m/s`
- peak `/cmd_vel.linear.y`: `0.333 m/s`
- peak left rim command: `4.176`
- peak back rim command: `4.475`
- peak right rim command: `0.300`

Measured pose:

- initial `/omni3_pose`: approximately `(-0.000002, 0.000001, 0.0)`
- final `/omni3_pose`: approximately `(-0.000002, 0.000001, 0.0)`
- pose delta: `0.00000034 m`

## Warnings Observed

Gazebo logged missing visual mesh warnings for:

- `model://omni3_description/meshes/base.stl`
- `model://omni3_description/meshes/rim.stl`
- `model://omni3_description/meshes/roller.stl`

The model still spawned and `gazebo_ros2_control` loaded. These mesh warnings may
be visual-resource path issues, but the no-motion result points next to the
Gazebo/URDF physics or wheel command path.

## Follow-Up

Investigate why nonzero rim velocity commands do not move the `omni3` model in
Gazebo:

- Verify wheel joint command interfaces are connected to Gazebo physics.
- Inspect wheel collision/contact geometry and friction.
- Check whether the robot body is effectively fixed or constrained after spawn.
- Confirm the rim velocity command units expected by the Gazebo plugin.
- Fix `model://omni3_description/...` resource lookup so the Gazebo model loads
  assets cleanly.
