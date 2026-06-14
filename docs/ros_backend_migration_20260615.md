# ROS backend migration plan

Date: 2026-06-15

## Goal

Move the Omni3 ROS2/Gazebo workspace from `../TennisWeb/Tennis_Robot_Chassis`
into this TennisWebSim workspace so `bun run dev:tennisweb` and the
`apps/tennisweb` `dev:all` helper can use a local ROS backend without depending
on the legacy TennisWeb repository.

## Plan

1. Move the existing `Tennis_Robot_Chassis` submodule working tree and its git
   metadata from `TennisWeb` to `TennisWebSim_seed`.
2. Register `Tennis_Robot_Chassis` as a submodule in this repository, pinned to
   the same commit currently used by `TennisWeb`.
3. Update `apps/tennisweb/scripts/set_ros_env.bash` so auto-detection checks the
   vendored workspace at the TennisWebSim repository root.
4. Update README documentation for the new ROS/Gazebo location and startup flow.
5. Remove the old submodule reference from `TennisWeb` and document that ROS
   backend ownership moved to `TennisWebSim_seed`.
6. Verify git status, submodule registration, type checking, and ROS workspace
   auto-detection behavior where possible.

## Result

Completed.

- `Tennis_Robot_Chassis` was moved from `../TennisWeb` into the
  TennisWebSim repository root and registered as a submodule at commit
  `2bfcbfd412425d4b1dac5126401547b9d87f729f`.
- `apps/tennisweb/scripts/set_ros_env.bash` now auto-detects
  `../../Tennis_Robot_Chassis` before falling back to older external paths.
- The moved ROS workspace was rebuilt after clearing stale CMake cache paths:

  ```bash
  cd Tennis_Robot_Chassis
  source /opt/ros/humble/setup.bash
  colcon build --symlink-install
  ```

- Verification passed:

  ```bash
  bun run typecheck
  cd apps/tennisweb && source scripts/set_ros_env.bash
  ```

- `TennisWeb` was updated to remove the old submodule and to point its
  compatibility ROS script at `../TennisWebSim_seed/Tennis_Robot_Chassis`.
