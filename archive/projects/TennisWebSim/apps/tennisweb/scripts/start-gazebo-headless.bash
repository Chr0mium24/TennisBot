#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
shim_dir="$(mktemp -d)"

cleanup() {
  rm -rf "${shim_dir}"
}
trap cleanup EXIT

set +u
source "${script_dir}/set_ros_env.bash"
set -u

gzserver_bin="$(command -v gzserver)"
ln -s "${gzserver_bin}" "${shim_dir}/gazebo"

export PATH="${shim_dir}:${PATH}"

exec ros2 launch omni3_sim_bringup gazebo_sim.launch.py start_control_stack:=true "$@"
