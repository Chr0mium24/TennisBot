# Gazebo Headless Backend - 2026-06-15

## Goal

Start the ROS/Gazebo backend without opening the Gazebo GUI, while preserving
the existing spawn, ros2_control, `omni3_hub`, and target controller launch
chain.

## Constraint

WebSim catch-loop tests must not add a local no-ROS robot chase fallback. The
robot must move through the ROS/Gazebo backend feedback and control path.

## Current Launch Behavior

`omni3_sim_bringup gazebo_sim.launch.py` currently starts the executable named
`gazebo`, which runs both Gazebo Classic server and GUI client.

## Headless Wrapper

`apps/tennisweb/scripts/start-gazebo-headless.bash` creates a temporary PATH
shim named `gazebo` that points to `gzserver`, then runs the existing ROS launch
file:

```bash
cd apps/tennisweb
bash scripts/start-gazebo-headless.bash
```

Additional ROS launch arguments can be appended:

```bash
bash scripts/start-gazebo-headless.bash yaw:=0.0 kill_gazebo:=true
```

This keeps the external `Tennis_Robot_Chassis` submodule unchanged.

## Dev TUI

The all-in-one developer TUI can use the same headless Gazebo backend:

```bash
cd apps/tennisweb
bun run dev:all --headless-gazebo
```

The web frontend and rosbridge tabs still start normally.
