#!/usr/bin/env bash
# Source this file to prepare the Omni3 ROS 2 environment in the current shell.
#
# Usage:
#   source scripts/set_ros_env.bash
#
# Optional overrides:
#   OMNI3_ROS_DISTRO=humble source scripts/set_ros_env.bash
#   OMNI3_WS=/path/to/omni3_ws source scripts/set_ros_env.bash

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  echo "This script must be sourced so it can update your current shell."
  echo "Run: source ${BASH_SOURCE[0]}"
  exit 1
fi

_set_omni3_ros_env() {
  local script_dir
  local repo_root
  local ros_distro
  local ros_setup
  local workspace
  local workspace_setup
  local conda_levels

  script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"
  repo_root="$(cd -- "${script_dir}/.." >/dev/null 2>&1 && pwd)"
  ros_distro="${OMNI3_ROS_DISTRO:-humble}"
  ros_setup="/opt/ros/${ros_distro}/setup.bash"
  workspace="${OMNI3_WS:-}"
  if [[ -z "${workspace}" ]]; then
    workspace="$(_detect_omni3_ws "${repo_root}")"
    if [[ -n "${workspace}" ]]; then
      echo "[set_ros_env] Auto-detected OMNI3_WS=${workspace}"
    else
      echo "[set_ros_env] OMNI3_WS is required because no built Omni3 ROS workspace was found."
      echo "[set_ros_env] Example: OMNI3_WS=/path/to/omni3_ws source scripts/set_ros_env.bash"
      return 1
    fi
  fi
  workspace_setup="${workspace}/install/setup.bash"

  conda_levels="${CONDA_SHLVL:-0}"
  if declare -F conda >/dev/null 2>&1; then
    while [[ "${CONDA_SHLVL:-0}" -gt 0 ]]; do
      conda deactivate || break
    done
    if [[ "${conda_levels}" -gt 0 ]]; then
      echo "[set_ros_env] Deactivated conda (${conda_levels} level(s))."
    fi
  elif [[ -n "${CONDA_PREFIX:-}" ]]; then
    _strip_conda_environment
    echo "[set_ros_env] Stripped conda environment variables from this shell."
  fi
  unset PYTHONHOME PYTHONPATH

  if [[ ! -f "${ros_setup}" ]]; then
    echo "[set_ros_env] Missing ROS setup: ${ros_setup}"
    return 1
  fi
  source "${ros_setup}"

  if [[ ! -f "${workspace_setup}" ]]; then
    echo "[set_ros_env] Missing workspace setup: ${workspace_setup}"
    echo "[set_ros_env] Build it first:"
    echo "  cd ${workspace}"
    echo "  source ${ros_setup}"
    echo "  colcon build --symlink-install"
    return 1
  fi
  source "${workspace_setup}"
  _strip_broken_gazebo_model_paths "${workspace}"

  export OMNI3_WS="${workspace}"

  echo "[set_ros_env] ROS_DISTRO=${ROS_DISTRO:-${ros_distro}}"
  echo "[set_ros_env] OMNI3_WS=${OMNI3_WS}"

  if command -v ros2 >/dev/null 2>&1 && ros2 pkg prefix omni3_api >/dev/null 2>&1; then
    echo "[set_ros_env] omni3_api is available."
  else
    echo "[set_ros_env] Warning: omni3_api is still not visible to ros2."
    return 1
  fi
}

_strip_conda_environment() {
  local conda_prefix="${CONDA_PREFIX:-}"
  local conda_root=""
  local conda_exe="${CONDA_EXE:-}"
  local entry
  local cleaned_path=""
  local old_ifs

  if [[ -n "${conda_prefix}" ]]; then
    conda_root="${conda_prefix%%/envs/*}"
  elif [[ -n "${conda_exe}" ]]; then
    conda_root="$(cd -- "$(dirname -- "${conda_exe}")/.." >/dev/null 2>&1 && pwd)"
  fi

  old_ifs="${IFS}"
  IFS=':'
  for entry in ${PATH:-}; do
    if [[ -n "${conda_prefix}" && "${entry}" == "${conda_prefix}/bin" ]]; then
      continue
    fi
    if [[ -n "${conda_root}" ]]; then
      if [[ "${entry}" == "${conda_root}/bin" || "${entry}" == "${conda_root}/condabin" ]]; then
        continue
      fi
      if [[ "${entry}" == "${conda_root}/envs/"*"/bin" ]]; then
        continue
      fi
    fi
    if [[ -z "${cleaned_path}" ]]; then
      cleaned_path="${entry}"
    else
      cleaned_path="${cleaned_path}:${entry}"
    fi
  done
  IFS="${old_ifs}"

  export PATH="${cleaned_path}"
  unset CONDA_DEFAULT_ENV CONDA_EXE CONDA_PREFIX CONDA_PREFIX_1 CONDA_PREFIX_2
  unset CONDA_PROMPT_MODIFIER CONDA_PYTHON_EXE CONDA_SHLVL _CE_CONDA _CE_M
}

_detect_omni3_ws() {
  local repo_root="$1"
  local candidate
  local candidates=(
    "${repo_root}/../../Tennis_Robot_Chassis"
    "${repo_root}/../../TennisWeb"
    "${repo_root}/../../TennisWeb/Tennis_Robot_Chassis"
    "${HOME:-}/Codes/TennisBot/TennisWebSim_seed/Tennis_Robot_Chassis"
    "${HOME:-}/Codes/TennisWeb"
    "${HOME:-}/Codes/TennisWeb/Tennis_Robot_Chassis"
  )

  for candidate in "${candidates[@]}"; do
    if [[ -n "${candidate}" && -f "${candidate}/install/setup.bash" ]]; then
      cd -- "${candidate}" >/dev/null 2>&1 && pwd
      return 0
    fi
  done
}

_strip_broken_gazebo_model_paths() {
  local workspace="$1"
  local entry
  local cleaned_path=""
  local old_ifs

  old_ifs="${IFS}"
  IFS=':'
  for entry in ${GAZEBO_MODEL_PATH:-}; do
    case "${entry}" in
      "${workspace}"/install/*/share)
        continue
        ;;
    esac
    if [[ -z "${cleaned_path}" ]]; then
      cleaned_path="${entry}"
    else
      cleaned_path="${cleaned_path}:${entry}"
    fi
  done
  IFS="${old_ifs}"

  export GAZEBO_MODEL_PATH="${cleaned_path}"
}

_set_omni3_ros_env "$@"
_set_omni3_ros_env_status=$?
unset -f _set_omni3_ros_env _strip_conda_environment _detect_omni3_ws _strip_broken_gazebo_model_paths
return "${_set_omni3_ros_env_status}"
