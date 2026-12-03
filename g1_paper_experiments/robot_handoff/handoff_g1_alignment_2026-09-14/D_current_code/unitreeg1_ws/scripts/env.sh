#!/usr/bin/env bash

# Load a clean ROS 2 environment for the G1 navigation workspace.
#
# Source this file when the environment should remain in the current shell:
#
#   source scripts/env.sh
#
# When executed, the environment is applied to either a child interactive shell
# or to one command:
#
#   scripts/env.sh
#   scripts/env.sh ros2 topic list --no-daemon

_g1_nav_env_sourced=0
if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then
  _g1_nav_env_sourced=1
fi

_g1_nav_env_error() {
  printf 'g1_nav environment: %s\n' "$1" >&2
  if (( _g1_nav_env_sourced )); then
    return 1
  fi
  exit 1
}

_g1_nav_env_script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
_g1_nav_workspace="$(cd -- "${_g1_nav_env_script_dir}/.." && pwd -P)"
_g1_nav_ros_setup=/opt/ros/humble/setup.bash
_g1_nav_workspace_setup="${_g1_nav_workspace}/install/setup.bash"
_g1_nav_dds_config="${_g1_nav_workspace}/src/g1_nav_bringup/config/cyclonedds_robot.xml"
_g1_nav_expected_dds_address=192.168.123.164

if [[ ! -r "${_g1_nav_ros_setup}" ]]; then
  _g1_nav_env_error "missing ROS setup: ${_g1_nav_ros_setup}" || return 1
fi
if [[ ! -r "${_g1_nav_workspace_setup}" ]]; then
  _g1_nav_env_error "missing workspace setup: ${_g1_nav_workspace_setup}; build the workspace first" || return 1
fi
if [[ ! -r "${_g1_nav_dds_config}" ]]; then
  _g1_nav_env_error "missing CycloneDDS configuration: ${_g1_nav_dds_config}" || return 1
fi
if ! command -v ip >/dev/null 2>&1; then
  _g1_nav_env_error "the ip command is required to validate the robot DDS network" || return 1
fi
_g1_nav_detected_dds_interface="$({
  ip -o -4 addr show up 2>/dev/null || true
} | awk -v expected="${_g1_nav_expected_dds_address}" '
  {
    split($4, address, "/")
    if (address[1] == expected) {
      print $2
      exit
    }
  }
')"
if [[ -z "${_g1_nav_detected_dds_interface}" ]]; then
  _g1_nav_env_error \
    "robot DDS address ${_g1_nav_expected_dds_address} is not assigned to an active interface" || return 1
fi

# Remove overlay and discovery settings that commonly leak in from another
# ROS workspace or a different middleware setup before sourcing the underlay.
unset AMENT_PREFIX_PATH
unset CMAKE_PREFIX_PATH
unset COLCON_PREFIX_PATH
unset PYTHONPATH
unset ROS_NAMESPACE
unset ROS_LOCALHOST_ONLY
unset ROS_AUTOMATIC_DISCOVERY_RANGE
unset ROS_STATIC_PEERS
unset FASTRTPS_DEFAULT_PROFILES_FILE

source "${_g1_nav_ros_setup}"
source "${_g1_nav_workspace_setup}"

export G1_NAV_WORKSPACE="${_g1_nav_workspace}"
export G1_NAV_EXPECTED_DDS_ADDRESS="${_g1_nav_expected_dds_address}"
export G1_NAV_DDS_INTERFACE="${_g1_nav_detected_dds_interface}"
export PYTHONNOUSERSITE=1
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
export ROS_DOMAIN_ID=0
export CYCLONEDDS_URI="file://${_g1_nav_dds_config}"

if [[ "${G1_NAV_ENV_QUIET:-0}" != 1 ]]; then
  printf 'g1_nav environment loaded\n'
  printf '  workspace: %s\n' "${G1_NAV_WORKSPACE}"
  printf '  middleware: %s, domain: %s\n' "${RMW_IMPLEMENTATION}" "${ROS_DOMAIN_ID}"
  printf '  robot DDS: %s on %s\n' "${G1_NAV_EXPECTED_DDS_ADDRESS}" "${G1_NAV_DDS_INTERFACE}"
  printf '  CycloneDDS: %s\n' "${CYCLONEDDS_URI}"
fi

if (( ! _g1_nav_env_sourced )); then
  if (( $# == 0 )); then
    exec /bin/bash --noprofile --norc
  fi
  exec "$@"
fi

unset _g1_nav_env_sourced
unset _g1_nav_env_script_dir
unset _g1_nav_workspace
unset _g1_nav_ros_setup
unset _g1_nav_workspace_setup
unset _g1_nav_dds_config
unset _g1_nav_expected_dds_address
unset _g1_nav_detected_dds_interface
unset -f _g1_nav_env_error
