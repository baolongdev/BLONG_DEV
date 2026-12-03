#!/usr/bin/env bash
# Launch the guarded G1 Nav2 controller as a long-lived process under systemd.
#
# systemd cannot source bash, so this wrapper replicates what `source
# scripts/env.sh` does for interactive shells, then execs the fixed launch
# profile. The launch command and its arguments live ONLY here (operator
# controlled) - the dashboard never passes launch arguments.
#
# Expected DDS interface: eth2 carrying 192.168.123.164 (see scripts/env.sh).
# NOTE: no `set -u` here - /opt/ros/humble/setup.bash reads variables that may
# be unset (e.g. AMENT_TRACE_SETUP_FILES) and would abort under -u.
set -eo pipefail

G1_NAV_WS=/home/unitree/ACLAB_DEV/BLONG_DEV/unitreeg1_ws

# Fail closed until the robot LAN is up - the preflight below would reject the
# launch anyway, but failing here gives a clean journal message.
G1_NAV_DDS_INTERFACE="$(ip -o -4 addr show 2>/dev/null | awk '$4 ~ /^192\.168\.123\.164\// {print $2; exit}')"
if [[ -z "${G1_NAV_DDS_INTERFACE}" ]]; then
  echo "g1-nav-controller: interface carrying 192.168.123.164 not found - waiting for robot LAN" >&2
  exit 1
fi
export G1_NAV_DDS_INTERFACE

# Use the same environment resolution as scripts/env.sh (validated workspace,
# CycloneDDS config, middleware selection), without printing the banner.
G1_NAV_ENV_QUIET=1
# shellcheck disable=SC1091
source "${G1_NAV_WS}/scripts/env.sh"

# use_composition:=false: the composed container has a known shutdown fault
# after activated operation (docs/UNIFIED_NAV2_DASHBOARD_ARCHITECTURE.md); a
# long-lived service that must stop/restart cleanly uses standalone processes.
# Override via /etc/default/g1-nav-controller, e.g.:
#   G1_NAV_COMPOSITION=true
G1_NAV_COMPOSITION="${G1_NAV_COMPOSITION:-false}"

# launch_collision_monitor:=false matches the commissioning profile the
# operator runs manually. Nav2 lifecycle autostart is software-only: it starts
# lifecycle nodes/costmap publishers, but does not arm locomotion, start SLAM,
# or send a goal. SLAM mapping remains explicitly started by the dashboard goal
# preparation flow.
G1_NAV_AUTOSTART="${G1_NAV_AUTOSTART:-true}"
exec ros2 launch g1_nav_bringup robot_nav.launch.py \
  launch_collision_monitor:=false \
  allow_state_changes:=true \
  enable_velocity_commands:=true \
  autostart:="${G1_NAV_AUTOSTART}" \
  use_composition:="${G1_NAV_COMPOSITION}"
